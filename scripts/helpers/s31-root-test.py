#!/usr/bin/env python3
"""Reversible rootfs-only boot test for one Waveshare S31, December 28 build.
Default is a local preflight. --test and --undo require confirmation.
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
from tempfile import TemporaryDirectory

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


def prepare(args):
    before = checked(args.backup, OLD)
    boot = checked(args.images/'s31-waveshare-zero-n32r32-at-0x002000.bin', BOOT)
    linux = checked(args.images/'s31-waveshare-zero-n32r32-at-0x290000.bin', LINUX)
    need(len(before)==0x2000000 and len(boot)==2064384 and len(linux)==17244160,
         "Unexpected backup or deployment length.")
    oldfs = before[ROOT:END]
    newfs = linux[ROOT-START:END-START]
    for data,used in [(oldfs,6867698),(newfs,10097004)]:
        need(len(data)==COUNT and data[:4]==b'hsqs' and unpack_from('<Q',data,40)[0]==used,
             "Unexpected SquashFS.")
    need(ROOT%4096 == COUNT%4096 == 0 and COUNT==6946816, "Bad span.")
    print('Backup and both daily files verified locally.')
    return boot,linux,oldfs,newfs

def switch(args, call, ask=input):
    boot, linux, oldfs, newfs = prepare(args)
    if not (args.test or args.undo):
        print("Local checks only. No device access.")
        return
    need(args.test != args.undo, "Choose a single operation.")
    word = "TEST" if args.test else "UNDO"
    source, target = (newfs,oldfs) if args.test else (oldfs,newfs)
    need(identify(call("flash-id"))==MAC, "Wrong board MAC.")
    print("Only 0x960000 through 0xffffff will be written.")
    print("Kernel, radio, DTB, /persist and upper bank are excluded from writes.")
    print("Install the old root filesystem." if args.test else
          "Restore the daily root filesystem that previously failed to boot.")
    if ask(f"Type {word} to proceed or press Enter to cancel > ").strip()!=word:
        print("Cancelled. No write. Release BOOT and tap RESET to resume.")
        return
    with TemporaryDirectory(prefix='s31-root-test-') as tmp:
        tmp = Path(tmp)
        def stage(name,data):
            file=tmp/name
            file.write_bytes(data)
            need(file.read_bytes()==data, "Staging failed.")
            return str(file)
        # In the test state the previous filesystem fills only the lower slice.
        # Verify both existing segments, including the unchanged upper tail.
        current = linux[:ROOT-START]+source+linux[END-START:]
        bootfile = stage('check-boot.bin',boot)
        currentfile = stage('check-linux.bin',current)
        targetfile = stage('root-only.bin',target)
        need(identify(call('flash-id'))==MAC, 'Device changed.')
        print("Checking live deployment before writing. Keep this board attached.",flush=True)
        call("verify-flash","0x2000",bootfile,hex(START),currentfile)
        try:
            call("write-flash",hex(ROOT),targetfile)
            readback = tmp/'check-root.bin'
            call("read-flash",hex(ROOT),hex(COUNT),str(readback))
            need(readback.read_bytes()==target, "Rootfs readback mismatch.")
        except BaseException:
            print("Write or readback incomplete. Stay in download mode. Keep the original backup.")
            raise
    print(word+" VERIFIED. Open "+args.port+" at 115200, release BOOT and tap RESET once.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port",nargs="?",default="COM4")
    parser.add_argument("--backup",type=Path,default=BACKUP)
    parser.add_argument("--images",type=Path,default=IMAGES)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--test",action="store_true",help="install only the saved rootfs")
    mode.add_argument("--undo",action="store_true",help="return only this test region to daily image bytes")
    args=parser.parse_args()
    if not args.backup or not args.backup.is_absolute():
        parser.error("Set S31_BACKUP or --backup to the absolute path of the original private before.bin.")
    if not re.fullmatch(r"[0-9a-f]{64}", OLD):
        parser.error("Set S31_BACKUP_SHA256 to the trusted original backup checksum.")
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", MAC):
        parser.error("Set S31_BOARD_MAC to the independently recorded address of the original board.")
    if not args.images:
        parser.error("Supply --images or set S31_IMAGES to the pinned image directory.")
    if args.test or args.undo:
        need(version("esptool")=="5.7.0","Use the same esptool 5.7.0 environment as the successful readback.")
    def call(*cmd):
        print("Running",cmd[0],flush=True)
        base=[sys.executable,"-m","esptool","--chip","esp32s31","--port",args.port,
              "--baud","460800","--after","no-reset"]
        if cmd[0]=="flash-id":
            result=subprocess.run(base+list(cmd),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                  text=True, errors="replace")
            print(result.stdout,flush=True)
            need(result.returncode==0,"flash-id failed")
            return result.stdout
        subprocess.run(base+list(cmd),check=True)
    switch(args,call)

if __name__=="__main__":
    try:
        main()
    except PackageNotFoundError:
        sys.exit("Use the existing s31-tools Python environment.")
    except (ValueError,OSError,RuntimeError,subprocess.CalledProcessError,EOFError) as exc:
        sys.exit("STOP: "+str(exc))

