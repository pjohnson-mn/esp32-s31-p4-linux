#!/usr/bin/env python3
"""Estimate S31 lower-bank file budgets from the existing Buildroot target. No flashing."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

LIMIT = 0x1000000 - 0x960000
DEFAULT = Path.home() / "dev/esp32/s31/s31-daily-20261228-182859/out-buildroot-esp32s31"

def group(rel):
    name = rel.name
    p = rel.as_posix()
    if p.startswith(('usr/lib/python3','usr/lib/libpython3','usr/bin/python3','usr/bin/pydoc3','usr/bin/idle3','usr/bin/2to3')):
        return 'py'
    if p in ('usr/bin/curl','usr/bin/curl-config','usr/bin/openssl') or name.startswith('libcurl.so'):
        return 'curl'
    if p in ('usr/bin/iperf3','usr/bin/htop','usr/bin/nano','bin/nano') or name.startswith('libiperf.so') or p.startswith('usr/share/nano/'):
        return 'utils'
    if name.startswith(('libssl.so','libcrypto.so')) or p.startswith(('usr/lib/ossl-modules/','usr/lib/engines-')):
        return 'tls'
    return None

def paths(root):
    # Walk without following target symlinks into the host filesystem.
    for base,dirs,names in os.walk(root, followlinks=False):
        for name in names + dirs:
            path=Path(base)/name
            if path.is_symlink() or path.is_file():
                yield path.relative_to(root)

def dependencies(root, files, tool):
    linked={}
    pyrefs=[]
    for rel in files:
        path=root/rel
        if path.is_symlink():
            continue
        with path.open('rb') as src:
            magic=src.read(4)
            if magic.startswith(b'#!') and group(rel)!='py':
                if re.search(rb'\bpython(?:3(?:\.\d+)?)?\b', magic+src.read()):
                    pyrefs.append(str(rel))
        if magic!=b'\x7fELF' or rel.suffix in ('.ko','.o'):
            continue
        info=subprocess.run([tool,'-d',path],capture_output=True,env=dict(os.environ,LC_ALL='C'),check=True)
        linked[rel]={x.decode('ascii','replace') for x in re.findall(rb'\(NEEDED\).*?\[([^]]+)\]',info.stdout)}
    return linked, sorted(pyrefs)

def plan(files,linked,omit):
    # Retain optional shared libraries if other ELF files still link to them.
    omit=set(omit)
    if 'curl' in omit:
        omit.add('tls')
    omit.intersection_update({group(f) for f in files})
    while True:
        excluded={f for f in files if group(f) in omit}
        needed=set()
        for name,libs in linked.items():
            if name not in excluded:
                needed.update(libs)
        keep={group(f) for f in excluded if f.name in needed and '.so' in f.name}
        if not keep:
            return excluded,omit
        omit-=keep

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,default=DEFAULT)
    out=parser.parse_args().out.resolve()
    root=out/'target'
    pack=out/'host/bin/mksquashfs'
    real=out/'images/rootfs.squashfs'
    if not root.is_dir() or not pack.is_file() or not real.is_file():
        sys.exit('Expected the daily target, host/bin/mksquashfs and images/rootfs.squashfs under '+str(out))
    files=set(paths(root))
    required={'dropbear','wpa_supplicant','s31-ssh','s31-rate','S50dropbear','S40network','busybox'}
    missing=required-{f.name for f in files}
    if missing:
        sys.exit('Daily build is missing '+', '.join(sorted(missing)))
    tool=shutil.which('readelf') or next((str(x) for x in (out/'host/bin').glob('*-readelf')),None)
    if not tool:
        sys.exit('Need readelf in WSL or the Buildroot host directory.')
    print('Checking the existing target, including ELF library dependencies...',flush=True)
    linked, pyrefs=dependencies(root,files,tool)
    if pyrefs:
        print('Scripts mentioning Python:',', '.join(pyrefs[:12]))
    print('Lower-bank limit:',LIMIT,'bytes. Original packaged rootfs:',real.stat().st_size,'bytes.')
    print('py = Python 3, curl = curl + OpenSSL command, tls = optional TLS libraries')
    print('utils = nano, htop and iperf3. All cases keep SSH, Wi-Fi and CA certificates.')
    print('Files left out                 Trial bytes   Room in bytes')
    with TemporaryDirectory(prefix='s31-size-') as tmp:
        tmp=Path(tmp)
        seen=set()
        for requested in [(),('py',),('curl',),('py','curl'),('py','curl','utils')]:
            excluded,omit=plan(files,linked,requested)
            if excluded & {f for f in files if f.name in required}:
                sys.exit('Refusing to drop required tools')
            if frozenset(excluded) in seen:
                continue
            seen.add(frozenset(excluded))
            stage=tmp/str(len(seen))
            def ignore(folder,names):
                base=Path(folder).relative_to(root)
                return [f for f in names if base/f in excluded]
            shutil.copytree(root,stage,symlinks=True,ignore=ignore)
            target=tmp/(stage.name+'.sqfs')
            cmd=[str(pack),str(stage),str(target),'-noappend','-no-progress','-comp','gzip',
                 '-b','256K','-Xcompression-level','9','-processors','2','-all-root']
            result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            if result.returncode or not target.is_file():
                sys.exit('Compression failed: '+result.stdout.decode(errors='replace')[-900:])
            size=target.stat().st_size
            print(f"{'+'.join(sorted(omit)) or 'none (control)':29s} {size:11,d} {LIMIT-size:+15,d}",flush=True)
            if not requested:
                print('Control minus actual image:',size-real.stat().st_size,'bytes')
            shutil.rmtree(stage)
    print('Positive room is a candidate only. Temporary copies removed. No build or flash changes.')
    print('Check scripts, runtime dependencies and the final Buildroot image before deploying.')

if __name__=='__main__':
    try:
        main()
    except (OSError,subprocess.CalledProcessError) as e:
        sys.exit('Size check stopped: '+str(e))
