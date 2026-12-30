#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
"""Build a split N32R32 candidate from the pinned December 28 daily images in Debian WSL.
Run without sudo. No serial access, flashing, changes to inputs or recompilation.
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import tempfile
import types

WORK = Path.home()/'dev/esp32/s31/s31-daily-20261228-182859'
PIN = {
    0x2000: '8619a753e3096de20e3b72ce3d9097c92c3d2841a029a38683794610062752d7',
    0x290000: 'bdeb2324638969b7d195952f4be48af5cfab44760c80890a9d3621923ba370ce'
}
MOD = '3a4029bc41ec6ec37a4ce2b6e6d32d641ab58c9b4dcecb54e8d09dc0189dd63e'
ROOT, APPS, STORAGE = 0x960000, 0x1000000, 0x1560000
WRAPPER = r'''#!/bin/sh
# Python mounts on demand. No early boot dependency.
set -eu
base=/opt/s31-python
dev=$(awk '$2=="00560000" && $4=="\"python\"" {sub(/^mtd/,"",$1); sub(/:$/,"",$1); print $1}' /proc/mtd)
case "$dev" in ''|*[!0-9]*) echo 'Missing or ambiguous python partition' >&2; exit 1;; esac
block="/dev/mtdblock$dev"
mounted() {
    awk -v b="$block" -v m="$base" '$1==b && $2==m && $3=="squashfs" && $4 ~ /(^|,)ro(,|$)/ {ok=1} END {exit !ok}' /proc/mounts
}
if ! mounted; then
    [ -b "$block" ] || { echo "Missing $block" >&2; exit 1; }
    if ! mountpoint -q "$base"; then
        mount -t squashfs -o ro,nodev,nosuid "$block" "$base" || mounted || exit 1
    fi
fi
mounted || { echo 'Could not verify Python mount' >&2; exit 1; }
export PYTHONHOME="$base/usr"
export LD_LIBRARY_PATH="$base/usr/lib"
export PYTHONDONTWRITEBYTECODE=1
exec "$base/usr/bin/@EXE@" "$@"
'''

def need(ok,why):
    if not ok:
        raise ValueError(why)

def digest(data):
    return sha256(data).hexdigest()

def run(*args,**kwargs):
    r=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,**kwargs)
    if r.returncode:
        raise ValueError(f'{args[0]} exited {r.returncode}\n'+r.stdout.decode(errors='replace')[-1600:])
    return r.stdout

def checkfs(b,limit,name):
    need(96<=len(b)<=limit and len(b)%4096==0,
         f'{name} size {len(b):,} exceeds {limit:,} bytes or is not sector aligned')
    need(b[:4]==b'hsqs' and struct.unpack_from('<H',b,28)[0]==4 and
         struct.unpack_from('<H',b,20)[0]==1 and struct.unpack_from('<I',b,12)[0]==262144 and
         96<=struct.unpack_from('<Q',b,40)[0]<=len(b),name+' needs gzip SquashFS v4 with 256 KiB blocks')

def inputs(work):
    out=work/'out-buildroot-esp32s31'
    seg={}
    for addr,pin in PIN.items():
        f=out/'images'/f's31-waveshare-zero-n32r32-at-0x{addr:06x}.bin'
        seg[addr]=f.read_bytes()
        need(digest(seg[addr])==pin,'Input differs from verified daily deployment: '+str(f))
    fs=seg[0x290000][ROOT-0x290000:]
    checkfs(fs,STORAGE-ROOT,'daily')
    dt=seg[0x2000][0x5e000-0x2000:0x6e000-0x2000]
    length=struct.unpack_from('>I',dt,4)[0]
    need(40<=length<=65536 and dt[length:]==b'\xff'*(65536-length),'Unexpected DTB padding')
    mod=work/'buildroot-external/board/esp32-s31/scripts/s31_n32.py'
    code=mod.read_bytes()
    need(digest(code)==MOD,'Expected the packaging module from s31-n32.patch')
    n=types.ModuleType('s31_n32')
    exec(compile(code,str(mod),'exec'),n.__dict__)
    return out,fs,dt[:length],n

def split_tree(blob,n):
    # Insert in address order and keep the existing phandles and string offsets.
    data=bytearray(blob)
    hdr=list(struct.unpack_from('>10I',data))
    _,props=n.index_fdt(data)
    ext=struct.unpack('>12I',data[props['/soc/radio','espressif,cramfs-xip-extents']])
    nodes,props=n.inspect(data,n.SLOTS,ext)
    need(hdr[2]+hdr[9]<=hdr[3] and hdr[4]<hdr[2],'Unexpected DT block order')
    before={k:bytes(data[s]) for k,s in props.items()}
    root=n.PARTS+'/partition@960000'
    app=n.PARTS+'/partition@1000000'
    pos=nodes[n.PARTS+'/partition@1560000'].start-4
    data[props[root,'reg']]=n.cells(ROOT,APPS-ROOT)
    def pad(b):
        return b+b'\0'*(-len(b)%4)
    def prop(key,val):
        off=struct.unpack_from('>I',data,props[root,key].start-4)[0]
        return n.cells(3,len(val),off)+pad(val)
    node=(n.cells(1)+pad(b'partition@1000000\0')+prop('label',b'python\0')+
          prop('reg',n.cells(APPS,STORAGE-APPS))+prop('read-only',b'')+n.cells(2))
    data[pos:pos]=node
    for index in (1,3,9):
        hdr[index]+=len(node)
    struct.pack_into('>10I',data,0,*hdr)
    slots=n.ORIGINAL[:7]+(('python',APPS,STORAGE-APPS,None),)+n.SLOTS[7:]
    _,props2=n.inspect(data,slots,ext)
    before[root,'reg']=n.cells(ROOT,APPS-ROOT)
    before.update({(app,'label'):b'python\0',(app,'reg'):n.cells(APPS,STORAGE-APPS),(app,'read-only'):b''})
    need(len(data)<=65536 and before=={k:bytes(data[s]) for k,s in props2.items()},'Unexpected DTB change')
    return bytes(data)

def inventory(tree):
    result={}
    for folder,dirs,files in os.walk(tree,followlinks=False):
        for name in dirs+files:
            p=Path(folder)/name
            s=p.lstat()
            payload=(os.readlink(p) if stat.S_ISLNK(s.st_mode) else
                     digest(p.read_bytes()) if stat.S_ISREG(s.st_mode) else s.st_rdev)
            result[p.relative_to(tree).as_posix()]=(s.st_mode,s.st_uid,s.st_gid,payload)
    return result

def compare(a,b):
    bad=sorted(k for k in set(a)|set(b) if a.get(k)!=b.get(k))
    need(not bad,'File, ownership or mode mismatch: '+', '.join(bad[:8]))

def directory(p):
    if not p.is_symlink() and not p.exists():
        p.mkdir(mode=0o755)
    need(not p.is_symlink() and p.is_dir(),'Expected plain directory '+str(p))

def separate(core,app,reader):
    original=inventory(core)
    required={'busybox','wpa_supplicant','wpa_cli','s31-ssh','s31-status','s31-rate','S50dropbear',
              'dropbear','S40network','curl','nano','htop','iperf3','mount','mountpoint','awk'}
    missing=required-{Path(k).name for k in original}
    need(not missing,'Missing daily tools: '+', '.join(sorted(missing)))
    directory(app)
    for base in (core,app):
        for rel in ('usr','usr/bin','usr/lib'):
            directory(base/rel)
    for folder,pat in [('usr/bin',r'(?:python3|pydoc3|idle3|2to3)(?:[.-].*)?'),
                       ('usr/lib',r'(?:python3(?:\..*)?|libpython3.*)')]:
        for p in sorted((core/folder).iterdir()):
            if re.fullmatch(pat,p.name):
                p.rename(app/folder/p.name)
    targets=[p for p in (app/'usr/bin').iterdir() if re.fullmatch(r'python3(?:\.\d+)?',p.name)
             and not p.is_symlink() and p.is_file() and p.stat().st_mode & 0o111]
    need(targets,'Missing Python executable')
    exe=max(targets,key=lambda p:len(p.name))
    need(exe.read_bytes()[:4]==b'\x7fELF','Python is not ELF')
    need(any(not p.is_symlink() and (p/'encodings').is_dir()
             for p in (app/'usr/lib').glob('python3.*')),'Missing Python encodings')
    remain=inventory(core)
    compare(original,{**inventory(app),**remain})
    for rel,(mode,_,_,_) in remain.items():
        if not stat.S_ISREG(mode):
            continue
        p=core/rel
        with p.open('rb') as f:
            magic=f.read(4)
            if magic.startswith(b'#!') and re.search(rb'\bpython(?:3(?:\.\d+)?)?\b',magic+f.read()):
                raise ValueError('Review Python dependency in /'+rel)
        if magic==b'\x7fELF' and p.suffix not in ('.ko','.o'):
            dyn=run(reader,'-d',p)
            need(not re.search(rb'\(NEEDED\).*?\[libpython',dyn),'Boot component links Python: '+rel)
    for p in (core/'opt',core/'opt/s31-python'):
        directory(p)
    need(not any((core/'opt/s31-python').iterdir()),'Mount directory is occupied')
    wrapper=core/'usr/bin/python3'
    with wrapper.open('x') as f:
        f.write(WRAPPER.replace('@EXE@',exe.name))
    wrapper.chmod(0o755)
    run('/bin/sh','-n',wrapper)
    for p in (app/'usr/bin').iterdir():
        if re.fullmatch(r'python3\.\d+',p.name):
            (core/'usr/bin'/p.name).symlink_to('python3')
    print('Moved',exe.name,'and its Python libraries. Boot file checks passed.',flush=True)

def tools(out):
    def find(name):
        for p in [Path('/usr/bin')/name,out/'host/bin'/name]:
            if p.is_file() and os.access(p,os.X_OK):
                return str(p)
        raise ValueError('Missing '+name+'. In Debian run: sudo apt-get install fakeroot squashfs-tools device-tree-compiler binutils')
    return [find(name) for name in ('fakeroot','unsquashfs','mksquashfs','dtc','readelf')]

def modes(unpack,image):
    # Independently inspect numeric owners and mode bits inside the images.
    rows={}
    for line in run(unpack,'-lln',image).splitlines():
        info,sep,path=line.partition(b' squashfs-root')
        if not sep:
            continue
        fields=info.split()
        need(len(fields)>=2 and b'/' in fields[1],'Unexpected unsquashfs listing')
        rows[path.split(b' -> ',1)[0]]=tuple(fields[:2])
    need(b'/usr/bin' in rows and len(rows)>5,'Unexpected squashfs listing')
    return rows

def package(work):
    out,fs,dt,n=inputs(work)
    _,unpack,pack,dtc,reader=tools(out)
    need(os.geteuid()==0 and os.environ.get('FAKEROOTKEY'),'Run without sudo and allow fakeroot')
    os.umask(0o022)
    with tempfile.TemporaryDirectory(prefix='.s31-repack-',dir=out) as td:
        t=Path(td)
        dest=t/'candidate'
        dest.mkdir(mode=0o700)
        src=t/'daily.squashfs'
        src.write_bytes(fs)
        dtb=dest/'split.dtb'
        dtb.write_bytes(split_tree(dt,n))
        run(dtc,'-q','-I','dtb','-O','dtb','-o',os.devnull,dtb)
        def extract(image,path):
            run(unpack,'-no-progress','-processors','1','-d',path,image)
        expected=modes(unpack,src)
        saved={}
        extract(src,t/'core')
        separate(t/'core',t/'python',reader)
        epoch=struct.unpack_from('<I',fs,8)[0]
        os.environ['SOURCE_DATE_EPOCH']=str(epoch)
        for name,start,end in [('core',ROOT,APPS),('python',APPS,STORAGE)]:
            tree=t/name
            image=dest/(name+'.squashfs')
            run(pack,tree,image,'-noappend','-no-progress','-comp','gzip','-b','256K',
                '-Xcompression-level','9','-processors','2')
            data=image.read_bytes()
            checkfs(data,end-start,name)
            current=modes(unpack,image)
            if name=='core':
                saved.update(current)
            else:
                saved.update({k:v for k,v in current.items() if k not in (b'',b'/usr',b'/usr/bin',b'/usr/lib')})
            check=t/('check-'+name)
            extract(image,check)
            compare(inventory(tree),inventory(check))
            print(f'{name:7} {len(data):,} bytes. Free {end-start-len(data):,} bytes. Round trip OK.',flush=True)
        for path,value in expected.items():
            need(saved.get(path)==value,'Image owner or mode changed at '+os.fsdecode(path))
        print('Original image ownership and mode check passed.')
        sums=''.join(f'{digest(p.read_bytes())}  {p.name}\n' for p in sorted(dest.iterdir()))
        (dest/'SHA256SUMS').write_text(sums)
        run('/usr/bin/sha256sum','-c','SHA256SUMS',cwd=dest)
        result=Path(tempfile.mkdtemp(prefix='s31-split-',dir=out))
        dest.rename(result)
        print(sums,end='')
        print('Candidate directory:',result)
        print('Packaging only. No hardware access. Keep the original images. Do not flash yet.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,default=WORK,help='daily worktree, not the original repo')
    args=parser.parse_args()
    work=args.work.resolve()
    if os.environ.get('FAKEROOTKEY'):
        package(work)
        return
    need(os.geteuid()!=0,'Run as your normal WSL user, without sudo')
    out,*_=inputs(work)
    faker,*_=tools(out)
    print('Verified both daily segments. Repacking in a private temporary directory...',flush=True)
    env=dict(os.environ,PATH='/usr/local/bin:/usr/bin:/bin',LC_ALL='C')
    env.pop('SOURCE_DATE_EPOCH',None)
    sys.exit(subprocess.call([faker,'--','/usr/bin/python3','-I',str(Path(__file__).resolve()),
                              '--work',str(work)],env=env))
if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,struct.error,OSError,subprocess.CalledProcessError) as exc:
        sys.exit('Stopped: '+str(exc))

