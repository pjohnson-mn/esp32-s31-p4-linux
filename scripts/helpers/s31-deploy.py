#!/usr/bin/env python3
"""Back up the Waveshare N32R32, optionally deploy the pinned December 28 build.
No erase-all, no security overrides, no network transfers. See --help.
"""
import argparse
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

SIZE = 32 * 1024 * 1024
HALF = SIZE // 2
DEFAULT = os.environ.get("S31_IMAGES") or None
FILES = (
    (0x002000, 2064384, "8619a753e3096de20e3b72ce3d9097c92c3d2841a029a38683794610062752d7"),
    (0x290000, 17244160, "bdeb2324638969b7d195952f4be48af5cfab44760c80890a9d3621923ba370ce"),
)
def need(test, message):
    if not test:
        raise RuntimeError(message)

def digest(blob):
    return sha256(blob).hexdigest()

def images(folder):
    result = []
    for addr, size, expected in FILES:
        file = folder / f"s31-waveshare-zero-n32r32-at-0x{addr:06x}.bin"
        data = file.read_bytes()
        need(len(data) == size and digest(data) == expected,
             f"Wrong size or checksum for {file}. This helper only accepts the posted build.")
        print(f"OK {file.name}  [{addr:#x}, {addr+size:#x})")
        result.append((addr, data))
    return result

def identify(text):
    text = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", text)
    for pattern in [r"ESP32-?S31\b", r"Manufacturer:\s*(?:0x)?c8\b",
                    r"Device:\s*(?:0x)?4019\b",r"Detected flash size:\s*32\s*MB\b"]:
        need(re.search(pattern, text, re.I), "Expected an ESP32-S31 with GD25Q256 (c8:4019), 32 MB. Check flash-id.")
    need(not re.search(r"secure download mode (?:is )?enabled|stub (?:is )?disabled|using (?:the )?rom bootloader", text, re.I),
         "Cannot rely on upper flash access in this mode.")
    m = re.search(r"\bMAC(?:\s*\(BASE\))?:\s*([\da-f]{2}(?::[\da-f]{2}){5})\b", text, re.I)
    need(m, "Could not read the board MAC from esptool output.")
    return m.group(1).lower()

def deploy(args, call, home, ask=input):
    parts = images(args.images)
    mac = identify(call("flash-id"))
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    session = Path(mkdtemp(prefix=mac.replace(':','')+'-', dir=home))
    backup = session / "before.bin"
    print("Private backup location", backup, flush=True)
    def read(path):
        call("read-flash","0x0","0x2000000",str(path))
        need(path.stat().st_size == SIZE, "Incomplete read. Keep the board in download mode.")
        return path.read_bytes()
    original = read(backup)
    saved = digest(original)
    (session/"before.sha256").write_text(saved+"  before.bin\n", encoding="ascii")
    with TemporaryDirectory(dir=session) as temp:
        temp = Path(temp)
        need(original == read(temp/"second.bin"), "The two flash reads differ. Backup unverified.")
        need(original[:HALF] != original[HALF:], "Upper bank mirrors lower bank. Stop and check stub support.")
        need(original[0x5e000:0x5e004] == bytes.fromhex("d00dfeed") and
             b"Waveshare ESP32-S31-Zero\0" in original[0x5e000:0x6e000] and
             original[0x960000:0x960004] == b"hsqs", "Existing board or Linux layout differs from the expected one.")
        print("Two identical 32 MiB reads. Backup SHA-256",saved)
        print("Keep the backup private. It may contain credentials.")
        need(original[HALF:].count(255) == HALF,
             "Old storage contains non-FF bytes. Backup retained. No write. Inspect storage before changing its layout.")
        if not args.flash:
            print("Backup only. Reset the board to resume the existing installation.")
            return
        expected = bytearray(original)
        cmd = ["write-flash"]
        for addr, data in parts:
            p = temp / f"at-{addr:06x}.bin"
            p.write_bytes(data)
            need(p.read_bytes()==data, "Staging failed")
            expected[addr:addr+len(data)] = data
            cmd.extend([hex(addr),str(p)])
        need(original[0x20e000:0x290000] == expected[0x20e000:0x290000] and
             len(expected) == SIZE and original[0x1560000:] == expected[0x1560000:], "Layout mismatch")
        print("This replaces boot firmware, kernel and rootfs and changes the storage layout on",mac)
        print("No whole-chip erase. Keep power and USB connected until verification ends.")
        if ask("Type FLASH to install or press Enter for backup only > ").strip() != "FLASH":
            print("No write. Reset the board to resume Linux.")
            return
        need(identify(call("flash-id")) == mac,"Board changed. No write.")
        need(digest(backup.read_bytes()) == saved, "Backup changed. No write.")
        try:
            call(*cmd)
            after = read(temp/"after.bin")
            if after != expected:
                offset = next(i for i, (a,b) in enumerate(zip(after,expected)) if a!=b)
                raise RuntimeError(f"Unexpected flash content at {offset:#x}. Keep the backup.")
        except BaseException:
            print("Write or verification incomplete. Stay in download mode. Do not retry blindly.")
            raise
    print("VERIFIED all 32 MiB including unchanged /persist. Release BOOT and tap RESET.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port",help="Windows serial port, e.g. COM7")
    parser.add_argument("--images",type=Path,default=DEFAULT,help="image directory (or set S31_IMAGES)")
    parser.add_argument("--baud",type=int,default=460800)
    parser.add_argument("--flash",action="store_true",help="offer to install after verified backup, with a FLASH prompt")
    args=parser.parse_args()
    if not args.images:
        parser.error("Supply --images or set S31_IMAGES to the pinned image directory.")
    ver=version("esptool")
    v=re.match(r"^(\d+)\.(\d+)",ver)
    need(v and int(v[1])==5 and int(v[2])>=3, "Use esptool >=5.3,<6.")
    print("esptool",ver)
    def call(*cmd):
        print("Running",cmd[0],flush=True)
        base=[sys.executable,"-m","esptool","--chip","esp32s31","--port",args.port,
              "--baud",str(args.baud),"--after","no-reset"]
        if cmd[0]=="flash-id":
            result=subprocess.run(base+list(cmd),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                  text=True, errors="replace")
            print(result.stdout,flush=True)
            need(result.returncode==0,"flash-id failed")
            return result.stdout
        subprocess.run(base+list(cmd),check=True)
    deploy(args,call,Path.home()/"S31-private-backups")

if __name__=="__main__":
    try:
        if os.name=="posix":
            os.umask(0o077)
        main()
    except PackageNotFoundError:
        sys.exit('Missing esptool. Install with python -m pip install "esptool>=5.3,<6"')
    except (OSError,RuntimeError,subprocess.CalledProcessError,EOFError) as exc:
        sys.exit("STOP: "+str(exc))
