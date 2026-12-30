#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
"""Install or reverse the 0cxdgw0e split candidate on one N32R32.
No flags = local checks only. Requires the verified original backup.
"""
import argparse
import os
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import re
from struct import unpack_from
import subprocess
import sys
import tempfile

IMAGES = os.environ.get("S31_IMAGES") or None
BACKUP = os.environ.get("S31_BACKUP") or None
OLD = os.environ.get("S31_BACKUP_SHA256", "").lower()
BOOT = "8619a753e3096de20e3b72ce3d9097c92c3d2841a029a38683794610062752d7"
LINUX = "bdeb2324638969b7d195952f4be48af5cfab44760c80890a9d3621923ba370ce"

def checked(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Checksum mismatch for " + path.name + ". Check the folder.")
    return data


MAC = os.environ.get("S31_BOARD_MAC", "").lower()
ROOT = 0x960000
END = 0x1000000
START = 0x290000
COUNT = END - ROOT

def need(test, message):
    if not test:
        raise RuntimeError(message)

def identify(text):
    text = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", text)
    for pattern in [r"ESP32-?S31(?:NRV32)?\b", r"Manufacturer:\s*(?:0x)?c8\b",
                    r"Device:\s*(?:0x)?4019\b",r"Detected flash size:\s*32\s*MB\b"]:
        need(re.search(pattern, text, re.I), "Expected an ESP32-S31 with GD25Q256 (c8:4019), 32 MB. Check flash-id.")
    need(not re.search(r"secure download mode (?:is )?enabled|stub (?:is )?disabled|using (?:the )?rom bootloader", text, re.I),
         "Cannot rely on upper flash access in this mode.")
    m = re.search(r"\bMAC(?:\s*\(BASE\))?:\s*([\da-f]{2}(?::[\da-f]{2}){5})\b", text, re.I)
    need(m, "Could not read the board MAC from esptool output.")
    return m.group(1).lower()



SPLIT = os.environ.get("S31_CANDIDATE") or None
PRIVATE = Path.home() / "S31-private-backups"
CACHE = PRIVATE / "split-0cxdgw0e-inputs"
FLASH = 0x2000000
DT, APPS, STORAGE = 0x5e000, 0x1000000, 0x1560000
PERSIST = slice(0x20e000,0x290000)
PINS = {
    'split.dtb':'f9d2b5ecbf3b6282dedbd5df70830545024aefeabcb3f4d8ad6311ddcfeb36d8',
    'core.squashfs':'9281958c35efa44c1a8ee4977eb9341490e1ea0316e465b1db97687050255375',
    'python.squashfs':'8601af2ef607d7cc6db43f7fd0ee4d70b27582df403a33c7f2a22dfee2b7a9cf'
}
FIRST='s31-waveshare-zero-n32r32-at-0x002000.bin'
SECOND='s31-waveshare-zero-n32r32-at-0x290000.bin'
# Sector-aligned writes only. Leave the unused tail of the old lower filesystem alone.
RANGES = ((APPS,0x33e000),(ROOT,0x663000),(DT,0x10000))

def digest(data):
    return sha256(data).hexdigest()

def save(path,data):
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    need(path.read_bytes()==data,'Failed to save '+str(path))

def disk_inputs(images,split):
    return {FIRST:checked(images/FIRST,BOOT),SECOND:checked(images/SECOND,LINUX),
            **{name:checked(split/name,h) for name,h in PINS.items()}}

def prepare(backup,files):
    boot,linux = files[FIRST],files[SECOND]
    dt,core,py = [files[k] for k in ('split.dtb','core.squashfs','python.squashfs')]
    need(len(backup)==FLASH and len(boot)==0x1fa000-0x2000 and len(linux)==0x1302000-START,
         'Unexpected original file sizes.')
    need(dt[:4]==bytes.fromhex('d00dfeed') and 40<=len(dt)<=65536 and
         unpack_from('>I',dt,4)[0]==len(dt),'Unexpected DTB.')
    for blob,size in [(core,6696960),(py,3399680)]:
        need(len(blob)==size and blob[:4]==b'hsqs' and 96<=unpack_from('<Q',blob,40)[0]<=size,
             'Unexpected candidate filesystem.')
    need(backup[ROOT:ROOT+4]==b'hsqs' and unpack_from('<Q',backup,ROOT+40)[0]==6867698,
         'Original saved root filesystem differs.')
    # Reproduce the physical root-test state. Retain the original upper tail.
    old=bytearray(backup)
    old[0x2000:0x2000+len(boot)]=boot
    old[START:START+len(linux)]=linux
    old[ROOT:END]=backup[ROOT:END]
    need(old[0x1302000:0x133e000]==b'\xff'*0x3c000,'The extra upper flash was not erased originally.')
    new=bytearray(old)
    for (start,size),part,limit in zip(RANGES,(py,core,dt.ljust(65536,b'\xff')),(STORAGE,APPS,0x6e000)):
        need(len(part)==size and (start|size)%4096==0 and start+size<=limit,'Bad sector bounds.')
        new[start:start+size]=part
        print(f'  0x{start:07x} through 0x{start+size-1:07x}  {size:,} bytes')
    need(len(old)==len(new)==FLASH and old[PERSIST]==new[PERSIST] and old[STORAGE:]==new[STORAGE:],
         'Unexpected layout change.')
    return bytes(old),bytes(new)

def overlay(live,source):
    expected=bytearray(live)
    for off,size in RANGES:
        expected[off:off+size]=source[off:off+size]
    return bytes(expected)

def match(actual,expected,what):
    need(len(actual)==len(expected)==FLASH,what+' length mismatch.')
    if actual!=expected:
        i=next(i for i,(a,b) in enumerate(zip(actual,expected)) if a!=b)
        raise RuntimeError(f'{what} mismatch at 0x{i:07x}.')

def known(live,image):
    # The current JFFS2 and user storage may have legitimately changed.
    expected=bytearray(image)
    expected[PERSIST]=live[PERSIST]
    expected[STORAGE:]=live[STORAGE:]
    match(live,expected,'Live firmware')

def identity(call):
    out=call('flash-id')
    need(identify(out)==MAC,'Wrong board. Expected '+MAC)
    need(re.search(r'stub flasher running|running stub|stub running',out,re.I),
         'Could not confirm that the flasher stub is running.')

def snapshot(call,path):
    call('read-flash','0x0',hex(FLASH),str(path))
    data=path.read_bytes()
    need(len(data)==FLASH,'Incomplete read of flash.')
    with path.open('r+b') as f:
        os.fsync(f.fileno())
    need(data==path.read_bytes(),'Saved readback changed.')
    return data

def cache_inputs(files):
    CACHE.mkdir(exist_ok=True,parents=True)
    for name,data in files.items():
        p=CACHE/name
        if not p.exists():
            save(p,data)
        need(p.read_bytes()==data,'Unexpected cached file '+str(p))
    need(disk_inputs(CACHE,CACHE)==files,'Local rollback input verification failed.')

def run(args,call,ask=input):
    action='INSTALL' if args.install else 'ROLLBACK' if args.rollback else 'RECOVER' if args.recover else None
    original=checked(args.backup,OLD)
    files=(disk_inputs(CACHE,CACHE) if action in ('ROLLBACK','RECOVER')
           else disk_inputs(args.images,args.candidate))
    print('Verified original backup, two daily binaries and all three split files.')
    old,new=prepare(original,files)
    if not action:
        print('Local checks passed. No device access or writes.')
        return
    target=new if args.install else old
    source=old if args.install else new
    if args.recover:
        # Recovery only for an interrupted write marked by this helper.
        prior=args.recover.resolve()
        need(prior.parent==PRIVATE.resolve() and prior.name.startswith('split-run-') and
             not (prior/'verified.txt').exists(),'Use a specific unverified split-run folder.')
        op,checksum=(prior/'writing.txt').read_text().strip().split()
        need(op in ('INSTALL','ROLLBACK','RECOVER'),'Invalid run marker.')
        previous=checked(prior/'before.bin',checksum)
        need(len(previous)==FLASH,'Incomplete prior snapshot.')
        if op=='RECOVER':
            known(overlay(previous,old),old)
        else:
            known(previous,old if op=='INSTALL' else new)
    PRIVATE.mkdir(exist_ok=True,parents=True)
    cache_inputs(files)
    identity(call)
    print('Target board',MAC,'on',args.port)
    print('Install split core and Python.' if args.install else 'Restore the previous bootable root-test layout.')
    print('Only the three ranges above will be written. Keep USB and power connected.')
    if ask('Type '+action+' to proceed, or Enter to cancel > ').strip()!=action:
        print('Cancelled before write. Tap RESET with BOOT released.')
        return
    job=Path(tempfile.mkdtemp(prefix='split-run-',dir=PRIVATE))
    print('Private snapshot folder:',job,flush=True)
    identity(call)
    live=snapshot(call,job/'before.bin')
    save(job/'before.sha256',(digest(live)+'  before.bin\n').encode())
    if args.recover:
        match(overlay(live,previous),previous,'Unexpected changes outside interrupted write')
        known(overlay(live,old),old)
    else:
        known(live,source)
    expected=overlay(live,target)
    need(expected[PERSIST]==live[PERSIST] and expected[STORAGE:]==live[STORAGE:],'Bad update plan.')
    print('Live image verified. Current /persist and storage will be preserved.',flush=True)
    if expected==live:
        print('Already restored. No write. Release BOOT and tap RESET.')
        return
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        todo=[]
        for start,size in RANGES:
            part=expected[start:start+size]
            if part==live[start:start+size]:
                continue
            p=Path(tmp)/f'at-{start:07x}.bin'
            save(p,part)
            todo.append((hex(start),str(p)))
        identity(call)
        save(job/'writing.txt',(action+' '+digest(live)+'\n').encode())
        try:
            # The device tree is the final write. Separate calls avoid gap erasure.
            for addr,p in todo:
                print('Writing',addr,flush=True)
                call('write-flash',addr,p)
            identity(call)
            actual=snapshot(call,Path(tmp)/'after.bin')
            match(actual,expected,'Post-write readback')
            save(job/'verified.txt',(action+' '+digest(actual)+'\n').encode())
        except BaseException:
            print('Unverified write. Stay in download mode. Keep this private folder:',job,flush=True)
            raise
    print(action+' VERIFIED all 32 MiB. /persist and storage unchanged.')
    print('Open the serial console at 115200. With BOOT released, tap RESET once.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('port',nargs='?',default='COM4')
    p.add_argument('--images',type=Path,default=IMAGES)
    p.add_argument('--candidate',type=Path,default=SPLIT)
    p.add_argument('--backup',type=Path,default=BACKUP)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--install',action='store_true',help='Install this specific split build.')
    mode.add_argument('--rollback',action='store_true',help='Return from the verified split to the working mixed layout.')
    mode.add_argument('--recover',type=Path,metavar='RUN_FOLDER',help='Restore the mixed layout after an interrupted write.')
    args=p.parse_args()
    if not args.backup or not args.backup.is_absolute():
        p.error("Set S31_BACKUP or --backup to the absolute path of the original private before.bin.")
    if not re.fullmatch(r"[0-9a-f]{64}", OLD):
        p.error("Set S31_BACKUP_SHA256 to the trusted original backup checksum.")
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", MAC):
        p.error("Set S31_BOARD_MAC to the independently recorded address of the original board.")
    if not (args.rollback or args.recover) and not args.images:
        p.error("Supply --images or set S31_IMAGES to the pinned image directory.")
    if not (args.rollback or args.recover) and not args.candidate:
        p.error("Supply --candidate or set S31_CANDIDATE to the split build folder.")
    if args.install or args.rollback or args.recover:
        need(version('esptool')=='5.7.0','Use the existing s31-tools esptool 5.7.0 environment.')
    def call(*cmd):
        print('Running',cmd[0],flush=True)
        base=[sys.executable,'-m','esptool','--chip','esp32s31','--port',args.port,
              '--baud','460800','--after','no-reset']
        if cmd[0]=='flash-id':
            result=subprocess.run(base+list(cmd),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                  text=True,errors='replace')
            if result.returncode:
                print(result.stdout)
                raise RuntimeError('flash-id failed.')
            return result.stdout
        subprocess.run(base+list(cmd),check=True)
    run(args,call)

if __name__=='__main__':
    try:
        main()
    except PackageNotFoundError:
        sys.exit('Use the existing s31-tools Python environment.')
    except (ValueError,OSError,RuntimeError,subprocess.CalledProcessError,EOFError) as exc:
        sys.exit('STOP: '+str(exc))

