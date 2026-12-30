"""Offline comparison for the first S31 N32R32 migration. No device access or writes."""
from hashlib import sha256
from pathlib import Path
from struct import unpack_from, pack
import argparse
import re
import os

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

def dtb(image):
    magic, size = unpack_from(">II", image, 0x5e000)
    if magic != 0xd00dfeed or not 40 <= size <= 65536:
        raise ValueError("Unexpected DTB header")
    return image[0x5e000:0x5e000+size]

def main(backup, images):
    old = checked(backup, OLD)
    a = checked(images / "s31-waveshare-zero-n32r32-at-0x002000.bin", BOOT)
    b = checked(images / "s31-waveshare-zero-n32r32-at-0x290000.bin", LINUX)
    print("Backup and both deployed files match the recorded checksums.")
    new = bytearray(old)
    new[0x2000:0x2000+len(a)] = a
    new[0x290000:0x290000+len(b)] = b
    for name,addr,size in [('SPL',0x2000,39680),('U-Boot FIT',0xe000,297668),
                           ('Radio',0x6e000,1622016),('XIP kernel',0x290000,6979340)]:
        left = old[addr:addr+size]
        right = new[addr:addr+size]
        if left == right:
            print(name, "identical over new file length")
        else:
            first = next(i for i,pair in enumerate(zip(left,right)) if pair[0]!=pair[1])
            print(name, "changed, first difference at flash offset",hex(addr+first))
    original = dtb(old)
    current = dtb(new)
    for x,y in [(pack(">II",0x960000,0xc00000),pack(">II",0x960000,0x6a0000)),
                (pack(">II",0x1560000,0xaa0000),pack(">II",0x1000000,0x1000000)),
                (b"partition@1560000\0",b"partition@1000000\0")]:
        if current.count(x) != 1:
            raise ValueError("Unexpected layout fields in new DTB")
        current = current.replace(x,y)
    print("DTB after undoing three partition edits in memory:", "identical" if original == current else "additional differences")
    for label,data in [('Old',old),('New',new)]:
        fs = 0x960000
        if data[fs:fs+4]!=b'hsqs':
            raise ValueError("Unexpected root filesystem")
        used, = unpack_from("<Q",data,fs+40)
        upper = [field for field,offset in [('inode',64),('directory',72),('fragment',80),('ID',48)]
                 if 0x1000000-fs <= unpack_from("<Q",data,fs+offset)[0] < used]
        print(label, "SquashFS bytes used",used,"| table starts above 16 MiB:", ", ".join(upper) or "none checked above")
if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup",type=Path,default=BACKUP)
    parser.add_argument("--images",type=Path,default=IMAGES)
    args=parser.parse_args()
    if not args.backup or not args.backup.is_absolute():
        parser.error("Set S31_BACKUP or --backup to the absolute path of the original private before.bin.")
    if not re.fullmatch(r"[0-9a-f]{64}", OLD):
        parser.error("Set S31_BACKUP_SHA256 to the trusted original backup checksum.")
    if not args.images:
        parser.error("Supply --images or set S31_IMAGES to the pinned image directory.")
    try:
        main(args.backup,args.images)
    except (ValueError,OSError) as error:
        raise SystemExit("Stopped: "+str(error))
