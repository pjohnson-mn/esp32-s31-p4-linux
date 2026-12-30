#!/usr/bin/env python3
"""Run from the top of the working S31 Git checkout. Default is check-only."""
import argparse
from pathlib import Path
import re
import subprocess as sp
import tempfile

rev = "8b172cef95d42f954ff96d1ad4db2aeb6420fad8"
external = Path("buildroot-external")
config = external / "configs/esp32s31_defconfig"
suffix = "board/esp32-s31/wifi-patches"
folder = external / suffix / "linux" / rev
driver = Path("drivers/net/wireless/espressif/esp32s31_softmac.c")
src = Path("out-buildroot-esp32s31/build") / ("linux-" + rev) / driver
patches = sorted((Path(__file__).resolve().parent / "patches").glob("*.patch"))

def require(condition, msg):
    if not condition:
        raise SystemExit(msg)

def git(*args):
    return sp.check_output(["git", *args], text=True).strip()

def verify():
    require(src.is_file(), "Expected your patched source at " + str(src))
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / driver
        scratch.parent.mkdir(parents=True)
        original = src.read_bytes()
        scratch.write_bytes(original)
        for direction, sequence in [("-R", reversed(patches)), ("-N", patches)]:
            for patch in sequence:
                code = sp.run(["patch", "--batch", "--fuzz=0", "-p1", direction,
                               "-i", str(patch)], cwd=tmp).returncode
                require(code == 0, "Patch check failed for " + patch.name +
                        ". Check that all three changes are in your working driver.")
        require(scratch.read_bytes() == original, "Round trip did not match.")
    print("Three patches reversed and reapplied on a temporary copy. Driver matches.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true",
                        help="install patches and update the S31 defconfig only")
    args = parser.parse_args()
    require(config.is_file() and not git("rev-parse", "--show-prefix"),
            "Run at the top of the esp32-s31-p4-linux repository.")
    require(len(patches) == 3, "Extract the entire archive, including patches/.")
    require(not git("status", "--porcelain", "--", str(config)),
            "The S31 defconfig has local changes. Review and save them separately first.")
    old = config.read_bytes()
    text = old.decode()
    require(rev in text, "This S31 defconfig does not explicitly pin " + rev +
            ". Inspect the kernel version before porting these patches.")
    desc = (external / "external.desc").read_text()
    name = re.search(r"^name:\s*([A-Za-z0-9_]+)\s*$", desc, re.M)
    require(name, "Could not identify the Buildroot external tree.")
    entry = "$(BR2_EXTERNAL_" + name[1] + "_PATH)/" + suffix
    key = "BR2_GLOBAL_PATCH_DIR"
    pattern = r'^' + key + r'="([^"\r\n]*)"(?=\r?$)'
    matches = re.findall(pattern, text, re.M)
    require(len(matches) <= 1 and text.count(key + "=") == len(matches),
            "Unexpected patch configuration. Inspect the defconfig.")
    require(entry not in text and not (external / suffix).exists(),
            "Wi-Fi patch path exists already. Check git status and git diff.")
    value = " ".join(filter(None, [(matches or [""])[0], entry]))
    line = key + '="' + value + '"'
    if matches:
        updated = re.sub(pattern, lambda m: line, text, flags=re.M)
    elif "# BR2_GLOBAL_PATCH_DIR is not set" in text:
        updated = text.replace("# BR2_GLOBAL_PATCH_DIR is not set", line)
    else:
        nl = "\r\n" if "\r\n" in text else "\n"
        updated = text.rstrip("\r\n") + nl + line + nl
    verify()
    print("Destination:", folder)
    print(line)
    if not args.write:
        print("Preview only. Pass --write to install.")
        return
    require(git("branch", "--show-current") == "s31-wifi-workaround",
            "First run git switch -c s31-wifi-workaround at your tested commit.")
    require(config.read_bytes() == old, "Defconfig changed. Recheck.")
    folder.mkdir(parents=True, exist_ok=False)
    for patch in patches:
        with (folder / patch.name).open("xb") as f:
            f.write(patch.read_bytes())
    config.write_bytes(updated.encode())
    print("Installed. Review the config and three patch files before committing.")
    print("The existing output tree has not been changed.")

if __name__ == "__main__":
    main()
