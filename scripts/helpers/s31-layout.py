#!/usr/bin/env python3
"""Collect S31 flash-layout sources and sizes for review. Run inside the daily tree."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from tempfile import NamedTemporaryFile
import os, re, subprocess, sys

root = Path.cwd()
out = root / 'out-buildroot-esp32s31'
images = out / 'images'
board = root / 'buildroot-external/board/esp32-s31'
cfg = board / 'genimage.cfg'
dtb = images / 'esp32s31-waveshare-zero.dtb'
rev = '8b172cef95d42f954ff96d1ad4db2aeb6420fad8'
kernel = out / 'build' / ('linux-' + rev)
dest = Path(__file__).resolve().parent
files = {}
report = []

def note(line):
    print(line)
    report.append(line)

def add(path):
    if not path.is_file() or path.is_symlink():
        return
    path = path.resolve()
    if root not in path.parents or path.stat().st_size > 512 * 1024:
        return
    data = path.read_bytes()
    if b'\x00' in data:
        return
    files[path.relative_to(root).as_posix()] = data

for p in [cfg, dtb, images / 'rootfs.squashfs', kernel / '.config']:
    if not p.is_file():
        sys.exit('Missing ' + str(p) + '\nRun from the failed daily build worktree in WSL.')
for p in [cfg, board/'scripts/buildroot_finalize.py', board/'post-image.sh',
          board/'post-build.sh', root/'Makefile']:
    add(p)
note('Build output sizes')
for name in ['rootfs.squashfs','rootfs-generic.squashfs',dtb.name,'xipImage',
             'radio.bin','spl_app.bin','u-boot.itb']:
    p = images / name
    if p.is_file():
        size = p.stat().st_size
        note(f'{name}  {size} bytes  ({size/1048576:.3f} MiB)')
size = (images/'rootfs.squashfs').stat().st_size
note(f'Difference vs reported 6946816-byte slot = {size-6946816:+d} bytes')
note(f'Headroom in a hypothetical 12 MiB slot = {12*1048576-size:+d} bytes')
note('The 12 MiB example has no assigned address. No layout is being changed.')
note('Selected configuration lines')
for p, prefix in [(kernel/'.config',r'CONFIG_(?:MTD|SQUASHFS|XIP_KERNEL|JFFS2|ESP32S31_FLASH)'),
                  (out/'.config',r'BR2_(?:TARGET_ROOTFS_SQUASHFS|LINUX_KERNEL_INTREE_DTS_NAME|ROOTFS_POST_IMAGE_SCRIPT=)')]:
    if p.is_file():
        for line in p.read_text().splitlines():
            if re.match(prefix, line):
                note(line)

# Capture only the flash node and partition subtrees, skipping unrelated DT payloads.
for tool in [out/'host/bin/dtc',kernel/'scripts/dtc/dtc']:
    if not os.access(tool,os.X_OK):
        continue
    run = subprocess.run([str(tool),'-q','-I','dtb','-O','dts',str(dtb)],capture_output=True,text=True)
    if run.returncode:
        continue
    lines = run.stdout.splitlines()
    selected = []
    depth = 0
    for line in lines:
        if not depth and re.search(r'^\s*(?:[\w-]*flash[\w-]*@|partitions(?:@|\s)|partition@).*\{\s*$',line):
            depth = 1
        elif depth:
            depth += int(line.rstrip().endswith('{')) - int(line.strip()=='};')
        else:
            continue
        selected.append(line)
    if selected:
        files['compiled-flash.dts.txt'] = ('\n'.join(selected)+'\n').encode()
        note('Captured the compiled flash/partition nodes.')
        break
else:
    note('No compiled flash nodes extracted. Check source and runtime layout.')

# Keep only board-related DTS sources, the flash driver and layout-related patches.
dts = kernel/'arch/riscv/boot/dts'
for base in [dts,board]:
    if not base.exists():
        continue
    for p in base.rglob('*.dts*'):
        if p.suffix in ('.dts','.dtsi') and ('s31' in p.name.lower() or base==board):
            add(p)
for p in (kernel/'drivers/mtd').rglob('*.c'):
    if 's31' in p.name.lower() or b'XIP-accessible' in p.read_bytes():
        add(p)
for p in (root/'buildroot-external/board').rglob('*.patch'):
    if p.stat().st_size <= 512*1024 and re.search(rb'partition@|XIP-accessible|esp32s31-waveshare-zero\.dts',p.read_bytes()):
        add(p)
# Record just the line numbers of other possible layout overrides, never the whole config.
for p in [root/'buildroot-external/external.mk',*board.glob('*.mk'),*board.glob('scripts/*.py')]:
    if p.is_file():
        for i,line in enumerate(p.read_text().splitlines(),1):
            if re.search('genimage|rootfs.squashfs|mtdparts|waveshare-zero|S31_GENIMAGE_SCRIPT',line,re.I):
                note(f'{p.relative_to(root)}:{i} {line.strip()}')
files['report.txt'] = ('\n'.join(report)+'\n').encode()
with NamedTemporaryFile(dir=dest,prefix='s31-layout-',suffix='.zip',delete=False) as f:
    with ZipFile(f,'w',ZIP_DEFLATED) as z:
        for name,data in sorted(files.items()):
            z.writestr(name,data)
    path = f.name
with ZipFile(path) as z:
    if z.testzip():
        sys.exit('Archive verification failed.')
    print('\nArchive contents')
    print('\n'.join(z.namelist()))
print('\nReview and attach this file in chat\n'+path)
