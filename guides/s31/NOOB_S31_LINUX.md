# NOOB S31 Linux

A running field guide for the Waveshare ESP32-S31-Zero and the GrieferPig Linux port. Last updated **2027-01-02**. This records one lab setup. Results on the other boards are still open.

**Public edition.** Names, network identifiers and machine-specific paths have been redacted. Replace `YOUR_WINDOWS_USER`, `REDACTED_BACKUP_FOLDER` and `REDACTED_HOME_SSID` locally. Addresses in `192.0.2.0/24` are examples. `S31-Channel-Test` is the disposable network defined by the example sketch. Use [the owner’s manual](OWNERS_MANUAL.md) for normal operation and [the checklist](S31-TODO.md) to track hardware validation.

**Using the repository copy.** Find [Control Center](../../apps/s31-control/), the [telemetry dashboard](../../apps/s31-dashboard/) and the story apps in `apps/`. Boot and diagnostic helpers live in `scripts/helpers/`. Keep each application folder intact. For instructions that assume an extracted ZIP, work from the matching application folder and skip extraction. The RC1 firmware reference is tag `s31-n32r32-v0.1.0-rc1`. These notes include historical flash and recovery experiments for a single board. Do not replay those steps on a working installation. The public comparison and migration tools require private paths and a separately verified backup digest. Board-specific writes also require the expected device identity. Keep these settings outside Git.

**Working N32R32 baseline · December 29, 2026.** [REDACTED] confirmed the local firmware backup, commit, tag and push to the personal fork for `s31-n32r32-v0.1.0-rc1`. JFFS2 storage passed a write and remount test with 10.1 MiB available. The board mounts storage at /mnt on reboot and Python read a persistent file there. The [Windows SSH upload](#upload-from-windows-over-ssh) passed and Python watch mode ran on the board. See `OWNERS_MANUAL.md` for everyday commands and recovery. The Waveshare ESP32-S31-Zero boots the split Linux image and runs Python 3.14.6. [REDACTED] reported that the routed ping, Wi-Fi reconnection after reboot and password SSH login from Windows all worked. Keep the six functional Wi-Fi patches, both Linux cores, 12 Mbps legacy TX and MTU 1500. The 6 Mbps recovery setting remains available. Leave the optional MAC shortcut and statistics off. See [first split boot](#first-split-boot-on-the-n32r32) and [save the working build](#save-the-working-build).

[Build the daily candidate and set up password SSH](#daily-build-candidate)

### What counts as ready

1. **Automatic startup and recovery.** After initial Wi-Fi setup, the board should join the normal WLAN on a cold boot and reconnect after the AP returns. Check for DHCP, default route, DNS and a successful application request without serial commands. Normal reboot retained settings. A full flash sometimes left wlan0 down. On the next planned flash, distinguish erased configuration from a startup failure before changing init scripts. See [Wi-Fi recovery](#3-wi-fi-recovery).
2. **Stable day-to-day networking.** Confirm a real upload and download on the normal WLAN without repeated hardware restarts or stalls. Address any reproducible failure first. The isolated S3 was a lab access point.
3. **Repeatable build and rollback.** Preserve the known-good binaries and exact revision, confirm the needed settings and patches are tracked, then make a clean image for the verified board variant before scaling out. Keep diagnostic changes separable.

Next, [start NTP and Control Center at boot](#start-ntp-and-control-center-at-boot). The [RC1 idle baseline and per-core test](#rc1-idle-baseline-and-per-core-test) is recorded. Keep IRQ placement and driver settings unchanged. The 0009B batch splits and boot profiling remain deferred.

[Start here](#1-start-here) · [Build](#2-build-in-wsl) · [Wi-Fi recovery](#3-wi-fi-recovery) · [Patch history](#4-what-fixed-wi-fi) · [Benchmarks](#5-benchmark-results) · [CPU and interrupts](#6-cpu-and-interrupts) · [Boot](#7-boot-and-persistence) · [Control Center](#first-control-center-run) · [Hardware discovery](#check-the-live-hardware-inventory) · [Running log](#8-next-test-and-running-log) · [Sources](#9-sources-and-files)

## 1. Start here

### Know which terminal you are in

| Terminal | What to run there |
|---|---|
| Windows PowerShell | Python benchmark servers and checks of free space on the Windows volume holding WSL |
| Debian under WSL2 | Git, Buildroot, kernel configuration, driver source and patch files |
| S31 serial console as root | `ip`, `iw`, `wpa_cli`, `dmesg`, driver settings and the downloaded test scripts |

Do Wi-Fi experiments from serial so a disconnect leaves the console accessible. Leave out the prompt characters when pasting commands. Examples use placeholders for LAN addresses. Keep credentials, SSIDs, MAC addresses, hostnames, private addresses and raw logs out of a public PR.

### Hardware and software we actually tested

| Item | Observation |
|---|---|
| Board | Waveshare ESP32-S31-Zero N32R32. Device tree reported `Waveshare ESP32-S31-Zero`. Used the `s31-waveshare-zero` image variant. |
| Other boards | Three more boards described as 16 MB. Verify their exact flash and PSRAM variants before choosing an image. Cluster testing is pending. |
| CPU | 32-bit RISC-V, both cores available to Linux with SMP. Boot reported CPU 320 MHz, memory clock 160 MHz. |
| Storage | 32 MiB physical flash, 16 MiB accessible via execute-in-place (XIP). These numbers describe different limits. |
| Memory | 32 MiB PSRAM variant. One `free -h` sample showed 30.5 MiB total, 23.5 MiB available, no active swap. |
| System | Linux 6.18.0, SMP PREEMPT, riscv32. Buildroot, musl toolchain, BusyBox 1.38.0, read-only SquashFS root and writable JFFS2 at `/persist`. |
| Console | `/dev/ttyGS0` over USB in our session. Serial gettys configured at 115200 on ttyGS0 and ttyS0. |
| Wi-Fi | On-board 2.4 GHz `wlan0`, managed station, WPA2-PSK and CCMP. `wpan0` is a separate interface. |
| Utilities | `wget` with `--post-file`, `sha256sum`, `awk`, `iw` and `wpa_cli` worked. `iperf`, `iperf3` and `nc` were absent in the tested image. |

This is a small Linux appliance. Use shell scripts or cross-compiled programs, keep temporary data small, and add permanent packages through Buildroot. The desktop workflow of installing packages with `apt` applies to the Debian host. Keep a backup of the working binaries before experimenting. A full flash can replace persistent settings.

### First checks on the board

```sh
cat /proc/device-tree/model
echo
uname -a
cat /proc/cmdline
free -h
cat /proc/swaps
mount | grep -E 'squashfs|jffs2|/persist'
ip link
iw dev
```

## 2. Build in WSL

### Known revisions and paths

- Upstream project [GrieferPig/esp32-s31-p4-linux](https://github.com/GrieferPig/esp32-s31-p4-linux). In this checkout `origin` points upstream and `myfork` points to the personal fork.
- Local upstream base `c512d7d`, immediately after Waveshare support at `8d584bc`. Our last reviewed six-patch commit is `65f8af4` on `s31-no-tx-amsdu`. Check the current branch before editing.
- Pinned Linux revision `8b172cef95d42f954ff96d1ad4db2aeb6420fad8`. This is a different Git repository from the top-level project.
- Existing six-patch output `out-s31-no-amsdu`. Earlier outputs include `out-buildroot-esp32s31` and `out-s31-rates-clean`. Treat `out-s31-rates` as damaged.
- Driver relative to the Linux source tree is `drivers/net/wireless/espressif/esp32s31_softmac.c`.

**Starting from a new clone** — use the personal fork with the tested patches. A fresh upstream clone alone will not reproduce this patch series. Replace `YOUR_GITHUB_NAME` with the fork owner and verify that the branch exists on the fork. Skip this section if you already have the checkout.

```bash
mkdir -p ~/dev/esp32/s31
cd ~/dev/esp32/s31
git clone --origin myfork --branch s31-no-tx-amsdu \
  https://github.com/YOUR_GITHUB_NAME/esp32-s31-p4-linux.git
cd esp32-s31-p4-linux
git remote add origin https://github.com/GrieferPig/esp32-s31-p4-linux.git
git log -1 --oneline
```

**WSL, from the existing checkout**

```bash
cd ~/dev/esp32/s31/esp32-s31-p4-linux
git status --short --branch
git remote -v
git log -5 --oneline --decorate
git submodule status buildroot
REV=8b172cef95d42f954ff96d1ad4db2aeb6420fad8
OUT="$PWD/out-s31-no-amsdu"
KDIR="$OUT/build/linux-$REV"
DRIVER="$KDIR/drivers/net/wireless/espressif/esp32s31_softmac.c"
git ls-files "buildroot-external/board/esp32-s31/wifi-patches/linux/$REV/*"
grep BR2_GLOBAL_PATCH_DIR buildroot-external/configs/esp32s31_defconfig
```

Expect six numbered patches on the tested branch. The global patch path should include both `board/esp32-common/patches` and `board/esp32-s31/wifi-patches`. The rate test lives at `buildroot-external/board/esp32-s31/overlay/usr/bin/s31-rate-test`.

### Rebuild without losing the working output

Use the WSL Linux filesystem under `~/dev`. Windows PATH entries with spaces previously stopped Buildroot. The subshell below limits the PATH change to this build. Run from the checked-out patched branch. Verify the free space on the Windows drive as well as inside WSL.

```bash
(
  set -eo pipefail
  export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
  git submodule update --init buildroot
  NEW_OUT="$PWD/out-s31-$(date +%Y%m%d-%H%M%S)"
  echo "Output directory $NEW_OUT"
  make TARGET=esp32s31 OUT_ROOT="$NEW_OUT" image 2>&1 | tee "$NEW_OUT.log"
  find "$NEW_OUT" -type f -iname '*waveshare*zero*.bin'
)
```

This is a fresh-output recipe based on the build used here. It assumes the working WSL build dependencies are installed. A clean Debian installation has not been tested in this log. Check the final image packaging messages if the search returns nothing. Verify the correct board image, save its checksum and retain a known-good recovery copy. The exact successful flash command, tool version and offsets were not captured. Use the matching release or checkout instructions before writing flash. Do not infer offsets from kernel partition logs.

For an **existing** healthy output, a temporary edit to `$DRIVER` can be recompiled from the repo root after setting `OUT` above.

```bash
(
  set -e
  export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
  test -s "$KDIR/Makefile"
  make -C buildroot O="$OUT" BR2_EXTERNAL="$PWD/buildroot-external" \
    BR2_DL_DIR="$PWD/cache/downloads/buildroot" linux-rebuild
  make TARGET=esp32s31 OUT_ROOT="$OUT" image
)
```

Edits inside `out-*` disappear when Buildroot extracts a fresh tree. Keep durable changes in the numbered patches. Use fresh output to verify changes to that series. Never apply the same patches twice. For a *new* kernel patch whose paths start with `a/drivers/`, the dry run from the project root is `patch --dry-run --fuzz=0 --forward -d "$KDIR" -p1 < new.patch`. An outer patch beginning with `a/buildroot-external/` belongs at the project root instead.

### Three config files people confuse

| File relative to the repo root | Purpose |
|---|---|
| `buildroot-external/configs/esp32s31_defconfig` | Version-controlled Buildroot defaults including the global patch path |
| `out-s31-no-amsdu/.config` | Generated Buildroot package and image settings |
| `out-s31-no-amsdu/build/linux-8b172…/.config` | Generated **Linux kernel** options. Section 6 records the actual values. |

### Build failures we encountered

| Symptom | What helped |
|---|---|
| ncurses could not install `terminfo/a/ansi` when the checkout was under `/mnt/c` | Later builds worked under the Linux home directory. The exact original remedy and cause were not captured. |
| `Your PATH contains spaces` | Use the clean PATH above. |
| `No rule to make target 'all'` in the Linux directory | The kernel Makefile was zero bytes, the kernel config only 32 bytes, and 95,152 files were empty. Rebuild in fresh output. Replacing the Makefile alone would leave a damaged tree. |
| WSL appeared to have hundreds of GB free | The Debian virtual disk lived on Windows C, which had only about 21 GB free. After selected cache cleanup, Windows reported about 156 GB free. Check `Get-PSDrive C` in PowerShell and `df -h .` in WSL. |

Both `git fsck --full` and `git -C buildroot fsck --full` passed. These checks cover Git objects. They do not check extracted build files. The logged journal I/O errors named `sdd` while the active Debian checkout was on `sdf` in that boot. Disk pressure was plausible. The exact cause remains unproven. Inspect cache contents before deleting anything, especially model weights.

### Daily build candidate

**Use the existing WSL checkout.** Save `s31-daily.py` in Windows Downloads. The launcher creates a separate branch and sibling Git worktree from the reviewed six-patch commit `65f8af4`. It clones the pinned Buildroot submodule locally and shares the original download cache. It leaves the original working files and build outputs alone. It creates no commits, pushes nothing and never flashes hardware. Changes on later experiment branches and uncommitted files are excluded.

```bash
cd ~/dev/esp32/s31/esp32-s31-p4-linux
python3 /mnt/c/Users/YOUR_WINDOWS_USER/Downloads/s31-daily.py
```

The script prints the new directory and a resume command. It runs the project config target before the image target and checks selected package symbols, the built driver source, SSH init, target utilities and image candidates. Inspect the project's packaging results and the printed Waveshare Zero files, sizes and checksums. Full log is in the new worktree at `out-buildroot-esp32s31/daily.log`. A clean build may take time. Do not commit generated outputs. After verification, review `git status --short` and stage only the intended changes under `buildroot-external` in the new worktree.

| Profile | Contents |
|---|---|
| Default | Six Wi-Fi patches with 12 Mbps default, Dropbear, BusyBox nc, nano, htop, curl, CA certificates, iperf3, board status and recovery helpers |
| `--lean` | Same Wi-Fi, Dropbear, nc and helpers, without requesting the five additional packages |

**December 28 packaging failure.** The full profile in `s31-daily-20261228-182859` reached the post-image step. The first confirmed packaging error was from genimage while assembling `s31-generic_full_flash.bin`. The Python traceback and nested make errors propagated that failure.

| Generic S31 | Bytes | MiB |
|---|---:|---:|
| Allocated rootfs partition | 6,946,816 | 6.625 |
| Generated `rootfs-generic.squashfs` | 10,100,736 | 9.633 |
| Excess | 3,153,920 | 3.008 |

#### N32R32 first, 16 MiB later

**Build decision, December 28.** Keep the full daily package selection for the Waveshare N32R32. The original finalizer uses a shared 16 MiB genimage layout. Its board switch changes the filenames and device tree. All variants get a 6.625 MiB rootfs limit. The uploaded report confirmed that both SquashFS files are exactly 10,100,736 bytes. A board selection alone cannot fix this build.

The working board reported a 32 MiB master (`mtd0`) with 4 KiB erase sectors. Its separate `mtd5` JFFS2 mount had 120 KiB used and 400 KiB available. The 32 MiB profile preserves its position. The spare 16 MiB partition was labelled `storage`. Its contents and use are unknown.

| Partition | Start | Size before | Size with N32R32 option |
|---|---:|---:|---:|
| spl | 0x002000 | 48 KiB | 48 KiB |
| u-boot-fit | 0x00e000 | 320 KiB | 320 KiB |
| dtb | 0x05e000 | 64 KiB | 64 KiB |
| radio-bundle | 0x06e000 | 1,664 KiB | 1,664 KiB |
| persist | 0x20e000 | 520 KiB | 520 KiB |
| linux | 0x290000 | 6.8125 MiB | 6.8125 MiB |
| rootfs | 0x960000 | 6.625 MiB | 12 MiB |
| storage | 0x1000000 → 0x1560000 | 16 MiB | 10.625 MiB |

The driver `esp32s31_flash.c` maps the lower 16 MiB. The read routine handles requests crossing the boundary. Above it, each OpenSBI READ4 operation handles up to 64 bytes and temporarily parks the peer core. The current SquashFS extends to 0x1302000 exclusive, leaving 2,482,176 bytes in the proposed rootfs partition. Its upper 3,153,920 bytes, potentially including filesystem metadata, may slow boot or first access. Only a real boot can measure the cost. The kernel has 164,084 bytes of slot headroom. Keep the XIP window at 16 MiB.

**Apply the opt-in patch once** in the failed worktree. The commands below assume both files are in Windows Downloads. Run the block in Debian WSL.

```bash
(
  set -e
  D="$HOME/dev/esp32/s31/s31-daily-20261228-182859"
  DL=/mnt/c/Users/YOUR_WINDOWS_USER/Downloads
  cd "$D"
  git apply --check "$DL/s31-n32.patch"
  git apply "$DL/s31-n32.patch"
  cd ~/dev/esp32/s31/esp32-s31-p4-linux
  S31_N32R32=1 python3 "$DL/s31-daily.py" --resume "$D"
  cd "$D/out-buildroot-esp32s31/images"
  sha256sum -c SHA256SUMS
)
```

After applying the patch, omit both git apply commands on retries. Include `S31_N32R32=1` for each N32R32 build. Without it, the original genimage path runs. The 16 MiB daily profile is deferred. Do not run the N32R32 package on a smaller board.

The option selects only Waveshare Zero, keeps the original radio bundling and patches a separate copy of the device tree. It checks the input board, RAM declaration, flash window, original partitions, radio extents, image sizes, new partition order and segment placement. It writes two address-specific binaries, a matching DTB and checksums under `out-buildroot-esp32s31/images`. Each binary already includes the appropriate payloads. The original board DTB still describes the old storage layout.

| Output | Expected byte range for this input, end excluded | Includes |
|---|---|---|
| `s31-waveshare-zero-n32r32-at-0x002000.bin` | 0x002000 to 0x1fa000 | SPL, U-Boot, modified DTB and radio |
| `s31-waveshare-zero-n32r32-at-0x290000.bin` | 0x290000 to 0x1302000 | XIP Linux and SquashFS |
| `s31-waveshare-zero-n32r32.dtb` | Embedded in the first segment | For inspection |

**Stop before flashing.** The old storage partition loses its first 5.375 MiB. This changes the filesystem base even if some bytes remain. No data migration is performed. Save and verify a full 32 MiB flash backup, export any needed storage files and retain the known-good image before any write. Treat the backup as sensitive because it may contain credentials. Neither binary belongs at offset zero. Avoid a whole-chip erase and do not concatenate the segments. They intentionally skip `/persist`. A correct layout does not guarantee the flash tool or boot firmware will preserve existing settings. Verify 32 MiB flash addressing, the checksum manifest and the matching board before any deployment.

**Test scope.** Patch application and reversal checks passed against the supplied source. Host tests used the supplied compiled flash subtree in a synthetic DTB and stand-in payloads of the reported sizes. They exercised the opt-in branch twice, verified SHA256SUMS, segment placement and unchanged persist bytes, and rejected an incompatible model, a changed map, invalid radio size and oversized inputs. The upstream radio generation and normal genimage invocation were mocked. Actual Buildroot packaging subsequently passed. The board later booted with the smaller root filesystem. Full daily startup and storage performance remain unconfirmed. After the first successful boot, confirm `mtd7` size `00c00000`, `mtd8` size `00aa0000`, `/persist` and Wi-Fi. Then test password SSH and a real transfer.

#### N32R32 build and flash readback passed

The December 28 WSL run in `s31-daily-20261228-182859` reached the end of the launcher. The target and all six driver checks passed. All nine manifest entries verified. The log lines containing `echo "ERROR: we shouldn't have a /etc/ld.so.conf ..."` were echoed shell checks. No corresponding failure stopped make. The real SquashFS size was 10,100,736 bytes. Both binaries matched the planned boundaries.

| Start | Bytes | SHA-256 |
|---|---:|---|
| 0x002000 | 2,064,384 | `8619a753e3096de20e3b72ce3d9097c92c3d2841a029a38683794610062752d7` |
| 0x290000 | 17,244,160 | `bdeb2324638969b7d195952f4be48af5cfab44760c80890a9d3621923ba370ce` |

The old and new persist range is [0x20e000, 0x290000). The first segment ends at 0x1fa000 exclusive. The second begins at 0x290000 and ends at 0x1302000 exclusive. The physical write reaches 3,153,920 bytes into old storage, while the new partition map reserves 5,636,096 bytes of that storage for rootfs growth. Export needed storage data first.

**First migration only.** The Windows helper checks the exact sizes and SHA-256 values above. It expects the existing Waveshare Linux layout and 32 MiB GD25Q256. It intentionally stops on any non-erased byte in the old storage area. A subsequent update with this new rootfs already installed needs different checks. Do not bypass a stop or use the helper to restore an image.

Close the serial console, keep the single target attached, leave Debian WSL available, and use Windows PowerShell. Save the helper in Downloads. Replace COM7 with the actual port. For a dedicated Python environment use the following commands.

```powershell
Set-Location "$HOME\Downloads"
python -m venv "$env:LOCALAPPDATA\s31-tools"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py -m pip install "esptool>=5.5,<6"
& $py .\s31-deploy.py COM7 --flash
```

The public helper needs a local images directory via `S31_IMAGES` or `--images`. Use `--images "C:\path\to\images"` if both binaries are already in a Windows folder. Omitting `--flash` runs backup only. The script compares two 32 MiB reads and retains a private before.bin and checksum in a unique folder under `$HOME\S31-private-backups`. Backups can include credentials. Keep them off chat and out of Git. If the old storage contains data, the backup is retained and the write is blocked.

Check board identity and backup path. Enter `FLASH` only if ready to change this board's layout. Press Enter to cancel. During deployment keep power and USB connected. The helper checks the MAC again, writes the two separate regions, then compares a full 32 MiB readback to the expected image, including persist. Wait for `VERIFIED all 32 MiB`. On a write or readback error, retain the original backup and keep the board in download mode for diagnosis. On success release BOOT, tap RESET, reconnect at 115200 and check the following over serial.

```sh
cat /proc/mtd
df -h /persist
s31-status
```

Confirm mtd7 is 00c00000, mtd8 is 00aa0000, settings survived and wlan0 has a lease. Check the SSH instructions below. If boot fails, save the first serial error, especially any read4, MTD or SquashFS messages.

Host tests used simulated serial responses and stand-in images. They exercised a successful install, backup only, cancellation, changed board identity, mismatched reads, mirrored halves, nonempty storage and a wrong readback. **Hardware result, December 28.** The first N32R32 deployment on COM4 reached the final verification message with esptool 5.7.0. The stub read 33,554,432 bytes in 271.1 seconds. The entire flash matched the expected contents, including unchanged /persist bytes. The helper leaves the board in the bootloader by design. Release BOOT and tap RESET once. Keep the private before.bin and before.sha256. The after.bin file was temporary. No repeat flash is needed. The original daily filesystem did not produce a visible login. The later root filesystem test booted successfully.

Espressif documents the [S31 stub and supported flash models above 16 MiB](https://docs.espressif.com/projects/esptool/en/latest/esp32s31/troubleshooting.html#flash-and-external-memory-support-limitations), [erase behavior and flash reads](https://docs.espressif.com/projects/esptool/en/latest/esp32s31/esptool/basic-commands.html) and [reset modes](https://docs.espressif.com/projects/esptool/en/latest/esp32s31/esptool/advanced-options.html). Keep the stub enabled. Do not use a whole-chip erase or override device security protections.

#### First boot after N32R32 deployment

**Observed** — Windows still lists COM4. The serial terminal was silent and the board was absent from the Wi-Fi client list after restart. The verified flash contents alone cannot confirm boot. The cause is still unknown. Leave the private backup intact and do not run the deployment tool again.

**First check** — Close the serial terminal. Hold BOOT, tap RESET, release BOOT. Run in Windows PowerShell.

```powershell
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py -m esptool --chip esp32s31 --port COM4 flash-id
```

This checks communication with the download loader without rewriting flash. Expect ESP32-S31, manufacturer c8, device 4019 and 32 MB. If successful, release BOOT and tap RESET for a normal boot. If the result is a connection failure, save the exact error before attempting recovery. A silent USB console does not establish that Linux reached the root mount.

**Download mode passed.** After manual BOOT and RESET, esptool 5.7.0 on COM4 reported the S31, a running stub, manufacturer c8, device 4019 and 32 MB. The final RTS reset is a core reset over USB Serial/JTAG. It can leave the chip in download mode because the boot strap is not sampled again. Start the monitor on COM4 at 115200, release BOOT and physically tap RESET once. If USB disconnects, reopen the monitor. This step covers the manual download test and does not explain the earlier silent cold start. See [Espressif on leaving download mode](https://docs.espressif.com/projects/esptool/en/latest/esp32s31/troubleshooting.html#leaving-download-mode-in-usb-serial-jtag-mode).

**Quick offline check.** If the console stays silent, save `s31-compare.py` to Windows Downloads and run the following in PowerShell with the Debian worktree available.

```powershell
& "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe" "$HOME\Downloads\s31-compare.py"
```

The script checks the private pre-upgrade backup and the two deployed files against their recorded hashes, compares boot components over each new file length, checks the device tree after reversing the partition edits in memory, and reports selected SquashFS table locations. It never opens COM4 or changes files. A table above the mapped window indicates a dependency on upper-flash reads. This alone cannot identify where startup stopped. The script was tested with synthetic data. Use the WSL example below as a simpler alternative.

**Early serial output** — Waveshare identifies TX on GPIO58 as the default UART0 ROM output. With power disconnected, wire board TX to a 3.3 V USB-to-TTL adapter RX and GND to GND only. Leave VCC and adapter TX disconnected. Power the board normally over its USB port. Open the adapter's separate COM port at 115200 8N1 with flow control off and tap RESET without BOOT. Preserve the first boot lines and first failure. See [Waveshare pinout](https://docs.waveshare.com/ESP32-S31-Zero), [manual download mode](https://docs.waveshare.com/ESP32-S31-Zero/Firmware-Flashing) and [Espressif boot modes](https://docs.espressif.com/projects/esptool/en/latest/esp32s31/advanced-topics/boot-mode-selection.html).

**Optional local comparison** — Use WSL for this specific first deployment. Compare the saved flash to the component files left by the same build. It reads local files only. Do not upload before.bin. A changed board DTB is expected. A match over the compared range says nothing about whether that component executed. The example has been tested with stand-in data only.

```bash
D="$HOME/dev/esp32/s31/s31-daily-20261228-182859/out-buildroot-esp32s31/images"
B=/mnt/c/Users/YOUR_WINDOWS_USER/S31-private-backups/REDACTED_BACKUP_FOLDER
python3 - "$B" "$D" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

backup = Path(sys.argv[1])
images = Path(sys.argv[2])
before = (backup / 'before.bin').read_bytes()
expected = (backup / 'before.sha256').read_text().split()[0]
if len(before) != 33554432 or sha256(before).hexdigest() != expected:
    raise SystemExit('Backup size or checksum mismatch. Stop.')
print('Private backup verified')
for label, start, limit, name in [
    ('SPL', 0x2000, 0xe000, 'spl_app.bin'),
    ('U-Boot FIT', 0xe000, 0x5e000, 'u-boot.itb'),
    ('Board DTB', 0x5e000, 0x6e000, 's31-waveshare-zero-n32r32.dtb'),
    ('Radio', 0x6e000, 0x20e000, 'radio.bin'),
    ('Kernel', 0x290000, 0x960000, 'xipImage')]:
    data = (images / name).read_bytes()
    if not (0 < len(data) <= limit - start):
        raise SystemExit('Unexpected size for ' + name)
    print(label, 'identical over new file length' if data == before[start:start+len(data)] else 'changed')
PY
```

#### Offline comparison and root filesystem boot test

The backup and both deployment files matched the recorded SHA-256 values. SPL and U-Boot FIT matched over the new file lengths. The radio first differed at 0x6e010 and the XIP kernel at 0x2901cf. Reversing the three partition edits in memory made the DTB identical. A first difference gives an address, not the nature or severity of a change.

| SquashFS | Bytes used | Checked tables beginning above 16 MiB |
|---|---:|---|
| Previously working | 6,867,698 | None |
| Full daily image | 10,097,004 | Inode, directory, fragment and ID |

The new filesystem needs upper-flash access for [SquashFS metadata](https://docs.kernel.org/filesystems/squashfs.html). The old filesystem ends below the mapped limit. A verified esptool read does not exercise the running Linux flash driver. No serial boot trace has established how far Linux gets.

**Hardware result — Linux boots with the previous root filesystem.** This was reported after the root-only test. The daily kernel, radio bundle, DTB and bootloaders were retained by the test design. The boot result alone does not establish that Wi-Fi works or that the upper bank caused the original symptom. The root swap changed both flash placement of filesystem metadata and the contents of userspace, including startup scripts and potentially modules. Keep this working state. Do not use --undo for normal recovery.

Keep the original backup private. Use only the first deployment on the recorded N32R32 board. Close the serial console. Enter download mode with BOOT held while tapping RESET, then release BOOT. In Windows PowerShell run the following with the helper in Downloads.

```powershell
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py "$HOME\Downloads\s31-root-test.py" COM4 --test
```

The helper checks the backup, both deployed hashes, MAC and flash ID. Type TEST if ready. The helper checks both live firmware segments with [verify-flash](https://docs.espressif.com/projects/esptool/en/latest/esp32s31/esptool/advanced-commands.html) before writing. Only the 6,946,816-byte range from 0x960000 through 0xffffff is overwritten. The old filesystem's superblock limits how much of the partition is used. The remaining daily image bytes above the boundary are intentionally untouched, as is /persist. The helper reads back the test region and compares every byte. Keep power attached. If verification fails, stop and retain the error.

On TEST VERIFIED open the monitor at 115200 on COM4 and press physical RESET without BOOT. Record the first output or error. If a shell appears, use uname -a, cat /proc/mtd and mount. The old filesystem does not include the daily SSH helpers. Do not assume Wi-Fi must connect for a boot to count.

Omitting both mode flags performs only local checks. The --undo option requires UNDO and returns the changed bytes to the daily image that failed to boot. It is not a recovery to known-good firmware. Avoid it after a successful test unless intentionally repeating the failed configuration. The helper was tested against simulated flash for region isolation, cancellation, mismatch refusal and byte-for-byte reversal. The board booted after the test. Reversal has not been tried on hardware.

**Confirmed after the root swap.** The running kernel listed mtd7 rootfs as 00c00000 (12 MiB) and mtd8 storage as 00aa0000 (10.625 MiB). These are partition capacities. The active SquashFS is still the smaller image. The persist mount on mtd5 reported 520 KiB total, 120 KiB used and 400 KiB available, matching its earlier usage. No mount or filesystem on mtd8 was confirmed.

The first Wi-Fi status showed SCANNING with no IPv4 address. The supplicant responded. Check whether the saved network is the isolated S3 test AP or the normal WLAN before changing settings.

```sh
wpa_cli -i wlan0 list_networks
wpa_cli -i wlan0 scan_results | grep -E 'REDACTED_HOME_SSID|S31-Channel-Test'
wpa_cli -i wlan0 status
ip -4 addr show wlan0
```

The scan results are cached. A single scanning sample cannot establish a connection failure. The upper-flash check below works offline.

#### Read-only upper flash check after a successful root swap

The root-only test preserved the last part of the 10,100,736-byte daily image. The last 8 KiB start at 0x9a0000 within rootfs, or 0x1300000 in flash. They can be compared without rebuilding or writing to the board. These offsets apply only to the recorded deployment and root-only test. Check the partition size and label before reading. A faulty upper-bank read could stall the board. If it stalls, stop and record the last line.

On the S31 serial console run

```sh
cat /proc/mtd
df -h /persist
wpa_cli -i wlan0 status | grep '^wpa_state='
ip -4 addr show wlan0
grep -q '^mtd7: 00c00000 .*"rootfs"' /proc/mtd && (
    dd if=/dev/mtdblock7 bs=4096 skip=2464 count=2 | sha256sum
)
```

Look for two complete input and output records. A missing device node or short read is inconclusive. In WSL, run

```bash
cd ~/dev/esp32/s31/s31-daily-20261228-182859/out-buildroot-esp32s31/images
tail -c 8192 s31-waveshare-zero-n32r32-at-0x290000.bin | sha256sum
```

A matching digest demonstrates this small read after boot works. It does not establish successful early mounting or the speed and reliability of other reads. A mismatch with two full records warrants confirming the source binary and mapping first. The lower-bank budget is 6,946,816 bytes. Only 79,118 bytes remain above the old filesystem's bytes-used figure before padding. Plan to measure the actual compressed size of a smaller boot image with SSH before flashing again.

**Hardware result — hashes matched.** The reported digest of the final 8,192 bytes of the deployed daily filesystem matched the same bytes read through Linux after booting the smaller root. This sample is wholly above 16 MiB. It confirms that the running Linux system can read this upper-bank sample correctly. It does not test early mount, crossing the boundary in one read, sustained read latency, or the rest of the filesystem. The full daily image's silent start remains unexplained. Wi-Fi last reported SCANNING, with no subsequent connection result recorded.

#### Size check for an SSH-capable root filesystem

Keep the current bootable combination in place and leave the 32 MiB partition map intact. The immediate target is a compressed boot filesystem of at most 6,946,816 bytes with Wi-Fi, password-capable Dropbear and the board helpers. A larger application filesystem can be evaluated later.

Save `s31-size.py` in Windows Downloads. Run from any Debian WSL directory.

```bash
python3 /mnt/c/Users/YOUR_WINDOWS_USER/Downloads/s31-size.py
```

The helper reads the daily Buildroot target and runs its host mksquashfs on temporary copies. It uses gzip level 9 and 256 KiB blocks. The first row is the complete control. Other rows compare excluding Python, curl and its optional TLS libraries, or a combination with nano, htop and iperf3. Identical file sets are skipped. The helper checks ELF dependencies and flags scripts mentioning Python. It does not validate dynamic loading or every runtime dependency. A positive margin only identifies a candidate for a real build. The staged target can differ from the packaged filesystem in permissions, device nodes and other details. Check the control delta and final packaged size before deploying anything. No trial file is retained or written to the S31.

Testing used a fixture with an ELF file, symlinks, scripts and a simulated packer. See [Buildroot target directory caveats](https://buildroot.org/downloads/manual/manual.html) and [mksquashfs options](https://manpages.debian.org/trixie/squashfs-tools/mksquashfs.1.en.html).

#### Keeping Python on the N32R32

The WSL size trial completed on December 28. All rows retain Wi-Fi, SSH and CA certificates. A positive margin means the trial fits below the 16 MiB address boundary.

| Files omitted from the trial | Compressed bytes | Margin in bytes |
|---|---:|---:|
| None | 10,096,640 | −3,149,824 |
| Python 3 | 6,696,960 | +249,856 |
| curl group | 9,719,808 | −2,772,992 |
| curl group and Python 3 | 6,316,032 | +630,784 |
| curl group, Python 3, nano, htop and iperf3 | 5,976,064 | +970,752 |

The control was 4,096 bytes smaller than the packaged daily image. Leaving Python out of the boot filesystem saved 3,399,680 bytes against that control and left 244 KiB of estimated headroom. Nothing was removed from the build or the board.

**32 MiB candidate design.** Keep Python 3 for interactive work, small scripts and cluster jobs. Split the existing 12 MiB rootfs allocation into two read-only filesystems. Keep boot, networking, password-capable SSH and the everyday tools in the lower 6.625 MiB. Reserve the upper 5.375 MiB for the interpreter, standard library and Python-specific shared libraries. This proposal leaves the existing persist and storage ranges alone. It requires packaging and partition changes. The current board still reports one mtd7 rootfs spanning both regions.

Make Python available on demand after login so an upper-flash problem cannot block startup. Test the second image's actual size, executable paths, library loading, import speed and free memory on the board. The 3.24 MiB saving is a sizing estimate for the split. A small successful upper-flash read alone cannot establish that a full Python session works. The silent boot with the larger image remains unexplained. Revisit Python separately on the 16 MiB variants.

**Wi-Fi follow-up.** The supplicant kept reporting SCANNING after the root swap. Compare the saved network list with a fresh scan, especially after using the isolated ESP32-S3 access point. On the serial console run

```sh
wpa_cli -i wlan0 list_networks
wpa_cli -i wlan0 scan
sleep 5
wpa_cli -i wlan0 scan_results | grep -E 'REDACTED_HOME_SSID|S31-Channel-Test'
wpa_cli -i wlan0 status
```

**Result on December 28.** The only network loaded by the supplicant was ID 0, `S31-Channel-Test`. That SSID was absent from the fresh scan. The home SSID `REDACTED_HOME_SSID` appeared twice on 2462 MHz at −51 and −70 dBm, both WPA2-PSK with CCMP. There was no matching configured network, which explains the repeated SCANNING state.

Run `esp32-config` on the S31 serial console. Open Wi-Fi setup, select the home SSID, enter the password locally, save and let networking restart. Leave the BSSID unrestricted if offered. After 15 seconds check the connection.

```sh
wpa_cli -i wlan0 status
ip -4 addr show wlan0
ip route
ping -c 3 1.1.1.1
```

Expect the home SSID, `wpa_state=COMPLETED`, an IPv4 lease and a default route. The home gateway previously forwarded traffic even when it did not answer pings itself. If scanning continues, check `wpa_cli -i wlan0 list_networks` again to see which profile loaded.

**Connection restored.** The board was reported connected after the profile check. This confirms recovery on the daily kernel with the earlier root filesystem. A new lease, routing, password SSH and automatic reconnection after a cold boot have yet to be verified on the split build.

#### Package the split candidate in WSL

Save `s31-split.py` in Windows Downloads. Run as the usual Debian user from any WSL directory. Keep the board on the working setup. This step has no serial access.

```bash
python3 /mnt/c/Users/YOUR_WINDOWS_USER/Downloads/s31-split.py
```

If a host tool is missing, install the tools in Debian and repeat the command.

```bash
sudo apt-get install fakeroot squashfs-tools device-tree-compiler binutils
```

The helper checks the two recorded daily image hashes and the packaging module from `s31-n32.patch`. It extracts the packaged filesystem under fakeroot and separates the target interpreter, library and standard modules. It retains the existing Python selection, including any upstream pruning. The helper checks the device tree, partition bounds, required boot tools, direct ELF references to libpython, script references, unpacked contents, ownership and mode bits. Keep the original images and the private flash backup.

Each successful run creates a separate `out-buildroot-esp32s31/s31-split-*` directory under the daily worktree with the following outputs.

| File | Role | Size limit |
|---|---|---:|
| `split.dtb` | Revised Waveshare device tree | 65,536 bytes |
| `core.squashfs` | Boot, network, SSH and a Python launcher | 6,946,816 bytes |
| `python.squashfs` | On-demand CPython filesystem | 5,636,096 bytes |
| `SHA256SUMS` | Checksums for these three files | — |

The new partition is inserted before storage. Expect rootfs on mtd7, python on mtd8 and storage on mtd9 if devices enumerate in this order. The storage address stays at 0x1560000. Check any saved numeric MTD references before deploying. The launcher looks up the python partition by label and size, then mounts it read-only under `/opt/s31-python` the first time root calls `python3`. It adds no startup service. Check that the mount succeeds and scripts run on hardware.

**WSL result, December 29.** The input checks, two extraction round trips, original ownership and mode checks passed in `s31-split-0cxdgw0e`. The helper moved Python 3.14 and its libraries. The previous size estimate for the boot filesystem matched exactly.

| Candidate | Bytes | Free bytes | SHA-256 |
|---|---:|---:|---|
| core.squashfs | 6,696,960 | 249,856 | `9281958c35efa44c1a8ee4977eb9341490e1ea0316e465b1db97687050255375` |
| python.squashfs | 3,399,680 | 2,236,416 | `8601af2ef607d7cc6db43f7fd0ee4d70b27582df403a33c7f2a22dfee2b7a9cf` |
| split.dtb | Within 64 KiB slot | — | `f9d2b5ecbf3b6282dedbd5df70830545024aefeabcb3f4d8ad6311ddcfeb36d8` |

#### Install the split candidate on the original N32R32 only

`s31-install-split.py` targets the single board, original private backup, daily binaries and split candidate recorded here. Keep the original backup and WSL output directory. Use the same Windows Python environment with esptool 5.7.0. The helper uses the [esptool stub for GD25Q256 upper flash](https://docs.espressif.com/projects/esptool/en/latest/esp32s31/troubleshooting.html#flash-and-external-memory-support-limitations) and [separate sector-aligned writes](https://docs.espressif.com/projects/esptool/en/latest/esp32s31/esptool/basic-commands.html). The older deployment and root-test scripts expect different layouts.

On the currently working S31, check for hard-coded references to the old storage device. If either command prints a matching line, review it before installing. Storage moves from mtd8 to expected mtd9, with its address and size unchanged. The new mtd8 should be the read-only Python filesystem. A wrong device number could make a storage mount fail.

```sh
grep -nE 'mtd(block)?8([^0-9]|$)' /etc/fstab /persist/etc/fstab.extra 2>/dev/null
grep 'mtdblock8' /proc/mounts
sync
```

Save the helper in Windows Downloads. In Windows PowerShell, run the local check. This first command sequence leaves COM4 alone.

```powershell
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$tool = "$HOME\Downloads\s31-install-split.py"
& $py $tool COM4
```

Proceed only after `Local checks passed`. Close the serial monitor. Hold BOOT, tap RESET and release BOOT. Keep USB power connected throughout the operation.

```powershell
& $py $tool COM4 --install
```

Read the prompt and type `INSTALL` in uppercase to authorize installation. The helper checks board identity, records a private 32 MiB backup and validates live firmware against the known combination of daily kernel and previous filesystem. It permits legitimate changes in persist and storage. The snapshot and cached inputs stay in `$HOME\S31-private-backups`. Do not post or commit these files. The prior backup remains necessary for recovery.

| Write order | Address range, end excluded | Content |
|---|---|---|
| 1 | 0x1000000 to 0x133e000 | Python SquashFS, including 240 KiB beyond the previous daily write |
| 2 | 0x960000 to 0xfc3000 | Core SquashFS |
| 3 | 0x5e000 to 0x6e000 | Padded device tree |

The helper checks the extra upper range against the original erased bytes. The old 244 KiB tail below 16 MiB remains outside the new core image. The loader, kernel, radio, persist and storage stay outside all three write ranges. The operation is not atomic. On success a second full flash read matches all expected bytes, including the current persist and storage. The helper prints `INSTALL VERIFIED all 32 MiB`. If it stops before verification, retain the error and private run folder.

**First boot.** After verification open COM4 at 115200. With BOOT released, tap RESET once. Allow time for the login prompt. Check Linux and Wi-Fi before requesting the first upper filesystem mount.

```sh
cat /proc/mtd
df -h /persist
s31-status
wpa_cli -i wlan0 status
ip -4 addr show wlan0
ip route
ping -c 3 1.1.1.1
```

Look for the labels rootfs, python and storage with sizes 006a0000, 00560000 and 00aa0000. When these match, try the launcher from the serial root shell.

```sh
python3 -c 'import sys; print(sys.version); print(sys.prefix)'
grep ' /opt/s31-python ' /proc/mounts
python3 -c 'import json; print(json.dumps({"s31": 32}))'
```

Expect CPython 3.14 and a read-only SquashFS mount. Record any errors or stalls separately from boot results. Set up the unique SSH password with `s31-ssh password` locally and follow the password SSH instructions below. Verify a second boot, independent Wi-Fi reconnection and SSH before expanding to another board.

**Rollback after verified installation.** If Linux fails to boot or the candidate is unusable, close the terminal and re-enter download mode. In the same PowerShell session run the command below and confirm with `ROLLBACK`.

```powershell
& $py $tool COM4 --rollback
```

This checks for the exact installed split image and restores the previously booting mixed layout. It preserves the current persist and storage. It uses the cached inputs and the pinned original backup. It does not restore the earlier large daily root that produced no visible login. Wait for `ROLLBACK VERIFIED` before resetting.

**Interrupted write only.** Remain in download mode, keep the error and use the exact private `split-run-*` directory printed for the failed operation. Review the failure before retrying. If a write started and failed, the helper can check the saved marker and snapshot, require unchanged bytes outside the three write ranges, and restore the previous bootable layout. It refuses a verified run or unexpected changes elsewhere.

```powershell
$run = Read-Host 'Full private folder path for the interrupted run'
& $py $tool COM4 --recover $run
```

Confirm with `RECOVER` only for that interrupted run. If any checks fail, retain the error. Avoid whole-chip erase or bypassing the checks.

**Testing so far.** Simulated 32 MiB flash tests covered file-only preflight, cancellation, mismatched identity, missing stub, unexpected live data, wrong candidate checksum, verification failure, interrupted writes in each region, recovery and rollback with changed settings. The board subsequently booted the split layout. The installation verification log was not supplied.

#### First split boot on the N32R32

On December 29 the serial shell ran `s31-status` and `python3 --version` printed `Python 3.14.6`. The new layout matched the design.

| Device | Label | Capacity | First boot observation |
|---|---|---:|---|
| mtd5 | persist | 520 KiB | Mounted, 120 KiB used and 400 KiB available |
| mtd7 | rootfs | 6.625 MiB | Daily shell and status helper ran |
| mtd8 | python | 5.375 MiB | Interpreter launched through the on-demand wrapper |
| mtd9 | storage | 10.625 MiB | JFFS2 mounted and marker read after remount |

Linux reported 30.5 MiB total RAM, 22.7 MiB available and no swap. The radio reported `data_6m=Y`, `legacy_mbps=12` and `tx_amsdu_advertised=0`. At 73.43 seconds the board reported DISCONNECTED with no IPv4 address or route displayed. The supplicant listed network 0 as `REDACTED_HOME_SSID`, BSSID any, with `[TEMP-DISABLED]`. Bringing wlan0 up and requesting `reconnect` returned OK, but the state was still DISCONNECTED 15 seconds later. The profile survived. The reason for the hold is still unknown.

**Retry a temporarily disabled home profile.** Keep the existing rate and password for this first retry. On the serial console start an interactive session so the events stay visible.

```sh
wpa_cli -i wlan0
```

At the `>` prompt run `list_networks`. If the only profile is still the home network on ID 0 and it is disconnected, enter `select_network 0`. [Selecting a network clears its temporary hold](https://android.googlesource.com/platform/external/wpa_supplicant_8/+/refs/heads/main/wpa_supplicant/wpa_supplicant.c) and selects that profile exclusively for this session. On a board with other saved networks, check the ID and be aware that the others will be disabled in memory. Wait for a connection or failure event, then enter `status` and `quit` separately. Do not use `save_config` for this test.

If connected, check `ip -4 addr show wlan0` and `ip route` from the shell. If the hold returns, record the events leading up to it, especially the reason, duration, BSSID, any deauthentication message and any four-way handshake failure. The temporary flag alone does not identify the cause. The previous image also reported WRONG_KEY during handshake trouble. Preserve the saved profile while investigating.

**Explicit selection worked on December 29.** With the daily 12 Mbps setting unchanged, `select_network 0` re-enabled the saved home profile. WPA2-PSK key negotiation completed with CCMP on 2462 MHz at the selected AP (BSSID redacted). Status reported `wpa_state=COMPLETED` and `ip_address=REDACTED`. No password change was needed. The cause of the initial temporary hold is still unknown.

The console also printed `Unknown event 37` and repeated `CTRL-EVENT-BEACON-LOSS` messages. No disconnect appeared in this trace. [The supplicant reports beacon loss as a separate event](https://android.googlesource.com/platform/external/wpa_supplicant_8/+/refs/heads/main/wpa_supplicant/events.c). Check whether traffic continues before tuning the radio. At the interactive prompt type `quit` to leave the client. From the shell run

```sh
ip route
ping -c 20 1.1.1.1
wpa_cli -i wlan0 status
iw dev wlan0 station dump | grep -E 'beacon loss|beacon rx|signal:|tx retries|tx failed|connected time'
```

Use the same routed host that answered on the earlier image. The gateway itself did not answer ICMP then. Check for a default route, ping loss and any change in association. If connected and traffic is working, proceed to local SSH password enrollment below. After reboot capture status before any manual network selection.

**Successful follow-up on hardware.** [REDACTED] reported success for the routed ping, password setup, reboot, automatic Wi-Fi reconnection and SSH login from Windows. No additional recovery script was needed for that reboot. The first boot had required explicit network selection. The report did not include ping counts, a new address, beacon statistics or repeated cold boots. Keep this build as the reference before further changes.

To check the standard library, try `python3 -c 'import json, sys; print(json.dumps({"prefix":sys.prefix}))'`. A version string alone does not test imports.

Set the SSH password locally with the instructions below. After reboot, check `s31-status` and `s31-ssh status` before touching the network. A successful manual reconnect does not establish automatic startup.

#### Save the working build

Run these blocks in Debian WSL with the daily worktree and the two split helpers still in Windows Downloads. These are the historical RC1 checkpoint commands. [REDACTED] reported success on the personal fork. Do not recreate or move the existing RC1 tag.

The first block copies the split files, both original daily binaries and both helpers to a new private folder under the WSL home directory. It verifies the five firmware files, checks the index and stages the specific source changes, including the split packager. The authorized_keys path must be a symlink to the board's persistent location. Keep the original private backup and Windows recovery directory. The installer and board-specific backup stay out of Git.

```bash
cd ~/dev/esp32/s31/s31-daily-20261228-182859 && (
  set -eu
  out=out-buildroot-esp32s31
  dl=/mnt/c/Users/YOUR_WINDOWS_USER/Downloads
  b=buildroot-external/board/esp32-s31
  save=$(mktemp -d "$HOME/s31-n32-rc1-XXXXXX")
  echo "Private backup: $save"
  cp "$out"/s31-split-0cxdgw0e/{core.squashfs,python.squashfs,split.dtb,SHA256SUMS} "$save/"
  cp "$out"/images/s31-waveshare-zero-n32r32-at-*.bin "$save/"
  cp "$dl"/{s31-split.py,s31-install-split.py} "$save/"
  grep -- "s31-waveshare-zero-n32r32-at-" "$out/images/SHA256SUMS" > "$save/bins.sha256"
  (cd "$save" && sha256sum -c SHA256SUMS bins.sha256)
  git branch --show-current
  git remote get-url --push myfork
  git diff --cached --quiet || { echo "Already staged files. Stop here."; exit 1; }
  test "$(readlink "$b/overlay/root/.ssh/authorized_keys")" = /persist/etc/s31-ssh/authorized_keys
  mkdir -p tools
  cp -n "$save/s31-split.py" tools/
  cmp "$save/s31-split.py" tools/s31-split.py
  git add -- tools/s31-split.py buildroot-external/configs/esp32s31_defconfig \
    "$b"/daily-busybox.fragment "$b"/scripts/{buildroot_finalize,s31_n32}.py \
    "$b"/wifi-patches/linux/8b172*/0004-s31-legacy-rates.patch \
    "$b"/overlay/etc/init.d/{S39s31-rate,S50dropbear} \
    "$b"/overlay/usr/bin/{s31-rate,s31-ssh,s31-status}
  git add -f -- "$b/overlay/root/.ssh/authorized_keys"
  git diff --cached --stat
)
```

Continue only if all five files report OK, the branch and personal fork are correct and the staged files are the intended changes. Run `git diff --cached` to review. Keep credentials, raw flash backups, generated images, logs and the private lab guide out of Git.

```bash
cd ~/dev/esp32/s31/s31-daily-20261228-182859 && (
  set -eu
  tag=s31-n32r32-v0.1.0-rc1
  branch=$(git symbolic-ref --short HEAD)
  if ! git diff --cached --quiet; then
    git commit -m "esp32s31: checkpoint N32R32 split Python, Wi-Fi and password SSH"
  fi
  git tag -a "$tag" -m "Waveshare N32R32 RC1: Linux, Wi-Fi, Python 3.14.6 and SSH"
  git push --atomic -u myfork "$branch" "refs/tags/$tag"
  git log -1 --oneline --decorate
)
```

The annotated tag identifies this source checkpoint. The split packager is tied to the original hashes and worktree. A fresh clone still needs a reproducible build path. If a push fails after tag creation, check `git log -1 --decorate --oneline` and the remote, then retry only the push once any authentication issue is resolved. Do not force an existing tag to move.

#### First use of the storage partition

Use this once on the Waveshare N32R32 split layout only. The expected storage region starts at 0x1560000 and runs to 0x2000000 exclusive. It has 2,720 erase sectors of 4 KiB each. The kernel driver in the pinned source has separate READ4, WRITE4 and ERASE4 paths above 16 MiB. Python has already exercised reads there. The initial hardware test below succeeded. On the working RC1 board skip initialization and go directly to the boot mount procedure.

**This initializes blank flash.** Run from the S31 serial shell with stable power. Keep the private backup. The test requires the exact mtd9 label and geometry, checks for an existing mount and verifies the digest of 11,141,120 bytes of 0xff. It stops if the digest differs or reading fails. [JFFS2 queues blank blocks for erasure](https://codebrowser.dev/linux/linux/fs/jffs2/scan.c.html) and may take time. The [MTD partition name](https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/master/drivers/mtd/mtdsuper.c) selects storage. The test creates a temporary mount point, stores a marker in flash, unmounts, remounts and checks the marker.

```sh
(
  set -e
  grep -E '^mtd9: 00aa0000 00001000 "storage"$' /proc/mtd
  if grep -E '^(mtd:storage|mtd9|/dev/mtd(block)?9) ' /proc/mounts; then
    echo 'Already mounted. Stopping.'
    exit 1
  fi
  echo 'Checking all 10.625 MiB for erased bytes...'
  echo '718f29e6fe13c72f3abb5313f6222d5741717bd8e4f3b5dc42cd1667cbf415da  /dev/mtdblock9' | sha256sum -c -
  dir=/tmp/s31-storage
  mkdir -m 700 "$dir"
  echo 'Initializing JFFS2. Keep power connected.'
  mount -t jffs2 -o nosuid,nodev mtd:storage "$dir"
  mountpoint -q "$dir"
  echo 'S31 RC1 storage OK' > "$dir/rc1-check.txt"
  sync
  umount "$dir"
  mount -t jffs2 -o nosuid,nodev mtd:storage "$dir"
  mountpoint -q "$dir"
  grep -x 'S31 RC1 storage OK' "$dir/rc1-check.txt"
  df -h "$dir"
)
```

Look for `S31 RC1 storage OK` and a df row for the storage filesystem. The mount point under /tmp is transient. Files on the mounted storage partition reside in flash. This test leaves storage mounted and makes no boot configuration changes. After initialization the digest will differ, so do not repeat this test. On any error stop and inspect `cat /proc/mounts` and `dmesg | tail -30`. Avoid erasing or formatting a nonblank partition. The host test exercised the digest and guards on fixture files with simulated mounts. **Hardware result on December 29.** The erased-byte checksum passed. JFFS2 mounted twice and the marker returned `S31 RC1 storage OK` after the remount. The board reported 10.6 MiB total, 500 KiB used, 10.1 MiB available and 5% usage at /tmp/s31-storage. The [Linux deadline scheduler](https://codebrowser.dev/linux/linux/kernel/sched/deadline.c.html) logged `DL replenish lagged too much` during the initial read. The log does not establish the cause. Neither the checksum nor the marker test failed.

#### Mount storage at boot

Run from the serial shell while the tested storage is still mounted at /tmp/s31-storage. The read-only root can only supply mount directories that already exist. Use an empty /data if present or an empty /mnt otherwise. The board's S00persist script uses `mount -a -T /persist/etc/fstab.extra` after mounting /persist. Test one temporary entry with the same command before saving it. This will unmount the temporary path. Close any files open there. If the test stops, check /proc/mounts and keep the error. Do not repeat the erased-flash test.

```sh
(
  set -e
  cd /
  old=/tmp/s31-storage
  f=/persist/etc/fstab.extra
  mountpoint -q /persist
  grep -q "^mtd:storage $old jffs2 " /proc/mounts
  grep -qx 'S31 RC1 storage OK' "$old/rc1-check.txt"
  [ -f "$f" ] && [ ! -L "$f" ] || exit 1

  dst=
  for d in /data /mnt; do
    [ -d "$d" ] && [ ! -L "$d" ] || continue
    mountpoint -q "$d" && continue
    [ -z "$(ls -A "$d")" ] || continue
    dst=$d
    break
  done
  [ -n "$dst" ] || { echo 'No empty mount point'; exit 1; }
  if grep -Eq "mtd:storage|mtd(block)?9|[[:space:]]$dst[[:space:]]" /etc/fstab "$f"; then
    echo 'Check existing fstab entries first'
    exit 1
  fi

  row="mtd:storage $dst jffs2 rw,nosuid,nodev 0 0"
  t=$(mktemp /tmp/s31-mount.XXXXXX)
  echo "$row" > "$t"
  sync
  umount "$old"
  mount -a -T "$t"
  grep "^mtd:storage $dst jffs2 rw" /proc/mounts
  grep -x 'S31 RC1 storage OK' "$dst/rc1-check.txt"
  for sub in apps scripts config www lib; do mkdir -p "$dst/$sub"; done

  next=$(mktemp /persist/etc/fstab.XXXXXX)
  cat "$f" > "$next"
  printf '\n%s\n' "$row" >> "$next"
  mv "$next" "$f"
  rm "$t"
  sync
  df -h "$dst"
  echo "Boot mount saved at $dst"
)
```

Only after `Boot mount saved`, run `reboot`. At the next login, run this block. The first line locates the actual mounted filesystem so a missing mount cannot silently redirect writes.

```sh
(
  set -e
  d=$(awk '$1=="mtd:storage" && $3=="jffs2" {print $2}' /proc/mounts)
  [ -n "$d" ] || { echo 'Storage did not mount'; exit 1; }
  df -h "$d"
  grep -x 'S31 RC1 storage OK' "$d/rc1-check.txt"
  ls "$d"
  python3 -c 'import json,sys; print(json.dumps({"storage":open(sys.argv[1]).read().strip()}))' "$d/rc1-check.txt"
)
```

The setup block was checked with simulated mounts for both paths, occupied paths, marker failures, configuration conflicts and mount failure. The board subsequently confirmed automatic mounting at /mnt. To disable the added entry, remove only the new `mtd:storage` line from /persist/etc/fstab.extra and sync. The old /tmp directory is not needed after reboot.

#### First automatic storage mount and Python import

**Confirmed on the N32R32 after reboot, December 29.** The extra fstab entry selects `mtd:storage /mnt jffs2 rw,nosuid,nodev 0 0`. The board found `apps`, `scripts`, `config`, `www`, `lib` and `rc1-check.txt` on that mount. CPython imported `json` and `sys`, read the marker from JFFS2 and returned `{"storage": "S31 RC1 storage OK"}`. Wi-Fi reported COMPLETED at 12 Mbps TX and −59 dBm with an IPv4 lease and a default route. The SSH PID file was present. RAM available was 21.1 MiB at the status check.

Python felt slow. The elapsed time was not measured. The first invocation after reboot includes the on-demand mount of the Python SquashFS. Both the interpreter and its standard library live above the 16 MiB mapped window. The pinned flash driver's upper-bank read path transfers up to 64 bytes per firmware call. These are plausible costs. A later run may benefit from cached data. For recurring work, start one process and handle several jobs in it.

Optional timing check after a reboot, before other Python commands. The difference in the first column of /proc/uptime gives approximate elapsed seconds. A first-run difference combines mounting and cold reads.

```sh
for run in 1 2; do
    echo "Run $run"
    cat /proc/uptime
    python3 -c 'import json; print(json.dumps({"ok":True}))'
    cat /proc/uptime
done
```

The marker and directories showed January 1970 timestamps. Check `date -u` before relying on timestamps or scheduling jobs. Those entries alone cannot tell us if time was synchronized later.

#### Upload from Windows over SSH

Download `s31-put.py` to Windows Downloads. The helper runs on the PC. It uses the [OpenSSH client without a pseudo-terminal](https://man.openbsd.org/ssh) and a shell command on the S31. Supply the board address with `--host`. The helper requires a trusted host key. If this PC has never connected, compare the server fingerprint with `s31-ssh status` on serial before accepting it through a normal SSH login. Keep passwords out of the command line.

```powershell
cd "$HOME\Downloads"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$Board = Read-Host "Current S31 IPv4 address"
& $py .\s31-put.py --host $Board --demo
```

The demo uploads and runs a small shell greeting at `/mnt/scripts/s31-hello.sh`. Run the saved copy later with `ssh "root@$Board" "sh /mnt/scripts/s31-hello.sh"`. For an existing local file, substitute its actual name.

```powershell
& $py .\s31-put.py .\sensor.py --host $Board --dir apps
ssh "root@$Board" "python3 /mnt/apps/sensor.py"
```

The helper checks that /mnt is writable JFFS2 storage, stages a temporary file in the destination directory, compares SHA-256, publishes it and checks the final file. Existing files require explicit `--replace`. Keep enough free space for the staged copy. Use `--host` if the address changes. Allowed directories are apps, scripts, lib, config and www. The default is scripts. Use `--name` for a simple filename without spaces. The tool preserves bytes, including line endings. Save shell scripts with LF endings. User-supplied files are never run by the uploader. Invoke them separately with the intended interpreter.

**Test scope.** A Linux loopback SSH session with a test directory and simulated mount table passed the demo, binary transfer and replacement tests. A missing mount, checksum mismatch, symlink and unintended overwrite were rejected. On 2026-12-29, Windows PowerShell prompted for the password and the S31 verified the 4,056-byte upload to `/mnt/apps/sensor.py`. An earlier port 22 timeout affected both the uploader and direct SSH. Access recovered without a confirmed fix. A timeout before authentication does not test the password.

#### Run sensor.py on the S31

Save the standalone `sensor.py` beside `s31-put.py` in Downloads and use the upload example above. Once the upload reports OK, run the SSH command. By default one Python process takes five readings with a two-second pause between them. This avoids paying for Python startup on every reading.

The monitor reports uptime, CPU busy time by core, available RAM and Wi-Fi signal on wlan0. It looks for temperature in the Linux thermal, hwmon and IIO interfaces and prints the first source path it finds. A missing reading appears as `--` or JSON `null`. The base device tree marks the on-chip temperature sensor disabled. A temperature reading from another source may represent a different device.

Run these alternatives from the S31 shell.

```sh
python3 /mnt/apps/sensor.py --once --json
python3 /mnt/apps/sensor.py --watch
```

Press Ctrl+C to stop watch mode. For an interactive watch over SSH use `ssh -t "root@$Board" "python3 /mnt/apps/sensor.py --watch"`. The monitor makes no configuration changes and needs no external wiring. The default run passed on Linux. A loopback SSH upload to a simulated storage mount and a single JSON reading also passed. The Windows SSH watch command ran successfully on the N32R32.

**First watch run on hardware, 2026-12-29**

| Uptime (s) | CPU0 busy | CPU1 busy | Available MiB | Signal dBm |
|---:|---:|---:|---:|---:|
| 1325 | 59.2% | 29.6% | 19.3 | −61 |
| 1348 | 87.1% | 92.9% | 17.6 | −60 |
| 1351 | 60.8% | 53.8% | 17.8 | −61 |
| 1354 | 64.2% | 52.9% | 17.9 | −59 |
| 1357 | 63.9% | 53.4% | 17.9 | −61 |
| 1361 | 62.9% | 54.8% | 17.8 | −61 |

No temperature source was detected. Across the final four samples the unweighted mean was 58.3% of total two-core capacity. These are system-wide busy percentages from /proc/stat, including kernel and interrupt work. Earlier quiet Wi-Fi tests already showed substantial load on channel 11.

The first two uptime readings were 23 seconds apart. The others were 3–4 seconds apart. The script samples CPU counters and uptime before reading signal and printing, then sleeps for two seconds. If /proc/net/wireless lacks a usable signal, Python invokes iw through os.popen. That fallback is a possible cost. This run did not identify which path ran or how much CPU the Python process itself used.

#### First native monitor run on the N32R32

On 2026-12-29 the owner launched `s31mon` from Windows with `ssh "root@$Board" /mnt/apps/s31mon`. The program printed all five samples and exited to PowerShell. The native program reads CPU and memory counters directly. The owner’s manual covers the WSL build and upload workflow.

| Sample | CPU0 busy | CPU1 busy | Available KiB |
|---|---:|---:|---:|
| 1 | 57% | 25% | 21,816 |
| 2 | 51% | 28% | 21,816 |
| 3 | 50% | 26% | 21,804 |
| 4 | 51% | 20% | 21,800 |
| 5 | 50% | 25% | 21,796 |

Across the five samples, CPU0 averaged 51.8% and CPU1 averaged 24.8%. The two-core mean was 38.3% busy with 21.3 MiB available. The last four Python watch samples averaged 58.3% busy with about 17.9 MiB available. The native run showed about 20 percentage points less overall load and 3.4 MiB more available RAM. Both tools report system totals. Python also checked signal and temperature availability. Network activity and cache state could differ between runs, so the comparison cannot isolate language overhead.

**When the terminal looks stuck.** The original launcher filtered image-build output and buffered the log. A run that appeared to stop after `Kconfig checked` subsequently printed CMake `Performing Test HAVE_... - Failed` results. These are [feature probes](https://cmake.org/cmake/help/latest/module/CheckCSourceCompiles.html). A negative probe alone does not establish a build failure. The initial failure mentioned before this retry has no captured error yet.

While a build is running, open a second WSL terminal and use the actual directory printed by the launcher. This example follows the December 28 run. Ctrl+C in the second terminal stops the log viewer.

```bash
D="$HOME/dev/esp32/s31/s31-daily-20261228-182859"
tail -n 30 -f "$D/out-buildroot-esp32s31/daily.log"
```

If make exits with an error, look above the final nested make errors for the first relevant compiler, CMake or packaging error. The log is append-only. For the N32R32 patch use the opt-in command above. For the stock layout, use the original repository and the same worktree. Do not launch a second build against an active output directory.

```bash
cd ~/dev/esp32/s31/esp32-s31-p4-linux
python3 /mnt/c/Users/YOUR_WINDOWS_USER/Downloads/s31-daily.py --resume "$D"
```

The updated launcher streams make output to the terminal and log, marks stage boundaries and exit codes, and reports the make PID after each 30 seconds of silence. A live process alone does not prove progress. The change applies on the next invocation only. Host checks covered partial lines, quiet periods, errors, config-only runs and resuming. The N32R32 image subsequently passed the WSL build checks.

**Before flashing.** Keep the known-good image and save personal settings separately. The reported 32 MiB is physical flash. The 16 MiB XIP window and individual image slots are separate constraints. Do not write a binary merely because it is smaller than 32 MiB. Use the matching N32R32 Waveshare package, layout checks and known working flash method. Flashing may erase saved credentials and host keys. No upgrade of the other boards is implied. The opt-in N32R32 packaging changes rootfs and storage. It keeps the original startup order and persist size.

**Password SSH from a trusted LAN.** Return to the normal Wi-Fi network. On the new image, log in at the local serial console and run the first command. Enter a unique, strong root password twice at the hidden prompts. After the confirmation, reboot.

```sh
s31-ssh password
reboot
```

After reboot the same password also applies to local root login when the shadow mount is active. Check these over serial.

```sh
s31-ssh status
s31-status
```

Use the current wlan0 address, not an old lease. In Windows PowerShell run the following. Check the server fingerprint against the serial output before accepting.

```powershell
$Board = Read-Host 'Current S31 IPv4 address'
ssh "root@$Board"
```

- First boot with no saved credentials leaves the listener off. Password access needs no client key. Optional `s31-ssh key` from serial accepts one Ed25519 public key and replaces any previously enrolled public key. Password and key access can coexist. Key enrollment alone starts a key-only listener. A private client key never belongs on the board.
- The script saves a salted SHA-512 crypt hash and a per-board Ed25519 host key under `/persist/etc/s31-ssh`. It overlays the root entry in a temporary copy of the system shadow file at startup and bind mounts that copy on /etc/shadow. The image has no supplied login secret. Use `s31-ssh password` on serial and reboot to change it. This helper depends on writable persist, the BusyBox applets, working shadow support and file bind mounts. If the service fails, keep serial access and check `/etc/init.d/S50dropbear start` there. Never send password, shadow contents, host private key or credential backups in logs.
- The listener uses port 22, with forwarding disabled. Limit network access to trusted management clients. This is a privileged root login. Do not expose it to the public internet. `s31-ssh disable` on serial stops future logins and marks the service disabled across reboots, retaining credentials. Existing sessions may remain. `s31-ssh enable` restores the service with existing credentials.
- `s31-rate 6` applies and saves the recovery rate. `s31-rate 12` restores the daily profile setting. The saved rate is read at S39 when the driver parameter is present. A later driver reload can return to the compiled default of 12. If connectivity fails, use serial. Keep the MTU at 1500. When a full flash removes the WLAN profile, configure it with `esp32-config` as before.
- Practical acceptance is a normal reboot, Wi-Fi lease, SSH login and one real transfer. Review `df -h /persist` and `cat /proc/mtd` from `s31-status` before considering layout changes. No further CPU experiments are planned.

**Validation boundary.** The launcher was tested against disposable local Git repos, both config profiles, simulated Buildroot output and the saved S31 driver with all six patches reversed and reapplied without fuzz. The only expected driver source difference was the 12 Mbps initial rate. Host-side shell tests simulated the service, mount, terminal, password hashing tool and radio controls. WSL packaging and split image fit passed. [REDACTED] confirmed reboot, Wi-Fi reconnection and password SSH on the split build. Public-key login and repeated cold boots remain untested.

## 3. Wi-Fi recovery

Work down this list. Scan, association, WPA, IPv4 and routing can each succeed or fail independently.

| Stage | Board command | What success means |
|---|---|---|
| Driver | `iw dev` and `iw phy` | A managed `wlan0` and usable frequencies are present. |
| Interface | `ip link set wlan0 up` then `ip link show wlan0` | Administrative `UP`. `NO-CARRIER` can remain until association. |
| Scan | `iw dev wlan0 scan \| grep 'SSID:'` | The receiver sees access points. Try when no other scan is running. |
| Association | `iw dev wlan0 link` | Names a connected access point. |
| WPA | `wpa_cli -i wlan0 status` and `iw dev wlan0 station dump` | Look for `wpa_state=COMPLETED` and `authorized: yes`. |
| IPv4 | `ip -4 addr show wlan0` and `ip route` | A usable address and expected default route. A link-local IPv6 address alone did not get us IPv4. |
| Local delivery | `ip neigh show dev wlan0` | After sending traffic, inspect the gateway entry. `FAILED` means neighbor resolution failed in that attempt. |
| Routed traffic | `ping -c 5 1.1.1.1` | Replies confirm routed IPv4 to that endpoint. This uses no DNS. |
| Application traffic | Run a verified HTTP transfer from section 5 | Confirms sustained two-way delivery to the chosen host. |

### After a full flash

On this board the interface sometimes started down after flashing. The Wi-Fi settings survived a normal reboot. With saved configuration present, start here on serial.

```sh
ip link set wlan0 up
wpa_cli -i wlan0 status
ps | grep '[w]pa_supplicant'
```

If the control socket is missing **and** the daemon is absent, restart the network service once. This interrupts networking.

```sh
/etc/init.d/S40network restart
sleep 5
wpa_cli -i wlan0 status
iw dev wlan0 link
ip -4 addr show wlan0
ip route
```

If no network is configured, open `esp32-config` and use its Wi-Fi setup. For a running supplicant deliberately disconnected during a test, use `wpa_cli -i wlan0 reconnect`. If WPA completes without a lease, inspect `ps | grep '[u]dhcpc'` before starting another DHCP client. When none is running, `udhcpc -i wlan0 -n -q` is a one-shot lease test. The normal network service should manage renewal.

**Two traps from this session**

- A gateway that ignored ICMP echo still forwarded packets to `1.1.1.1`. The OPNsense rule responsible was never confirmed. Earlier, even a static IPv4 address and a permanent neighbor entry failed. A MAC value with ARP flags `0x0` was not a valid resolved entry. A manually installed permanent entry only tested whether bypassing ARP helped.
- A static test address from an earlier boot disappeared. `Network unreachable` called for rechecking address and route before drawing conclusions about the radio. Return to DHCP for the baseline. Avoid copying a test address onto multiple boards.

### Diagnostic logging

Use serial. The kernel can print into the same terminal while you type. `dmesg` is a rolling buffer, so an unchanged count of six timeout messages did not mean restarts stopped. The changing cookie and epoch values showed new events.

For a short foreground debug run, only if the saved config exists and you can tolerate a disconnect, stop the managed client first. Run the commands individually. Stop the foreground process with Ctrl+C before restarting networking.

```sh
/etc/init.d/S40network stop
ps | grep '[w]pa_supplicant'
```

If a supplicant is still running, resolve that before launching a second one. Otherwise run the following.

```sh
umask 077
ip link set wlan0 up
wpa_supplicant -D nl80211 -i wlan0 -c /persist/etc/wpa_supplicant.conf -d \
  > /tmp/wifi-debug.log 2>&1
```

After Ctrl+C, inspect locally and restore normal service.

```sh
grep -Ei 'EAPOL-Key|RX message|ack=|handshake|deauth|CTRL-EVENT-CONNECTED' /tmp/wifi-debug.log
/etc/init.d/S40network start
```

The log exists only if something created it. A normal service restart does not create that file. Logs may contain identifying details. Never publish passwords, derived keys or unreviewed debug output.

## 4. What fixed Wi-Fi

### Failure sequence

1. **Scanning worked.** The kernel already had the Wi-Fi driver. Initially `wlan0` was down.
2. **Association succeeded, then the WPA four-way handshake stalled.** Home AP reason 2 and phone hotspot reason 15 both occurred. The debug log repeatedly showed message 1 arriving, message 2 being sent and control-port TX status `ack=0`. The generic `WRONG_KEY` warning alone could not settle whether the password was wrong. The driver reported no acknowledgement for those attempts.
3. **Basic-rate EAPOL got us through WPA.** The board reached `COMPLETED` with CCMP, but DHCP still failed. The kernel repeatedly logged `native TX retirement failed: -110`, `TX BA timed out` and hardware restarts. BA means Block Ack.
4. **Data traffic needed its own workaround.** Disabling TX A-MPDU targeted those restarts. With the conservative 6 Mbps data patch in the stack, DHCP obtained an IPv4 address, the default route appeared and external pings succeeded. A prior 65 Mbps link indication had coexisted with failed ARP and DHCP.
5. **Sustained uploads exposed another problem.** At 9 Mbps, some large uploads stalled despite successful pings. The PC had actually received partial bodies. We then discovered that the driver still advertised TX A-MSDU after its constant was set false.

### Six patches in application order

All change the S31 SoftMAC driver on the pinned kernel. Each patch builds on earlier ones. The results establish a working combination on this board. We have not isolated or proven every underlying defect.

| Patch | Change and reason |
|---|---|
| `0001-s31-eapol-basic.patch` | Preserve the selected basic rate for outbound EAPOL, the handshake traffic. |
| `0002-s31-no-tx-ampdu.patch` | Set TX A-MPDU to zero to investigate Block Ack timeouts. A-MPDU groups multiple MAC frames. RX aggregation remains separate. |
| `0003-s31-data-6m.patch` | Use a conservative 6 Mbps legacy transmit rate for ordinary data. |
| `0004-s31-legacy-rates.patch` | Make the legacy rate selectable at runtime. The same project commit added `s31-rate-test`. |
| `0005-s31-test-no-tx-amsdu.patch` | Set `sm_tx_amsdu=false`. Alone, this changed validation but left hardware registration unconditional. Do not label measurements after this patch alone as A-MSDU off. |
| `0006-s31-gate-tx-amsdu.patch` | Gate `ieee80211_hw_set(hw, TX_AMSDU)` on that constant and expose the actual advertised flag. A-MSDU packs multiple payloads inside one MAC frame. This change retained `TX_FRAG_LIST` and the existing checksum path. |

**Local Git checkpoints from the session**

| Commit | Branch or milestone |
|---|---|
| `506ff0e` | `s31-wifi-workaround`, first three patches |
| `d3158f1` | `s31-wifi-rates`, runtime selection and test |
| `bc53ad9` | First attempt to disable TX A-MSDU |
| `65f8af4` | `s31-no-tx-amsdu`, hardware flag gated, six-patch checkpoint |

Use `git branch -vv` and `git log --oneline --decorate -8` to check what is local and what tracks the fork. The project was forked. An upstream PR remains deferred. Stage specific files only. Exclude build outputs, build logs, duplicate loose patches and `:Zone.Identifier` files. If adding this guide to a checkout, review `git diff --cached` after `git add -- NOOB_S31_LINUX.md`.

### Check the running driver and choose a rate

**S31 root shell**. This assumes the six patches are present. The subshell keeps the temporary variables local. The write is runtime-only.

```sh
(
  set -e
  set -- /sys/module/*/parameters/legacy_mbps
  [ "$#" = 1 ] && [ -w "$1" ] || { echo "Check patched image and root access"; exit 1; }
  p=${1%/*}
  for n in eapol_basic eapol_basic_submitted data_6m data_6m_submitted legacy_mbps legacy_submitted tx_amsdu_advertised; do
    printf '%s = ' "$n"
    cat "$p/$n"
  done
  echo 12 > "$p/legacy_mbps"
  echo Y > "$p/data_6m"
)
ping -c 5 1.1.1.1
iw dev wlan0 link
```

To recover, rerun the block with `echo 6` in place of `echo 12`. The rate tests generally reset to 6 on exit, even if the rate was 12 beforehand.

| Parameter | Reading it correctly |
|---|---|
| `eapol_basic` | `Y` enables the basic-rate policy for EAPOL. |
| `data_6m` | Historical name. After patch 4, `Y` enables the forced legacy policy and `legacy_mbps` selects the speed. |
| `legacy_mbps` | Supported values are 6, 9, 12, 18, 24, 36, 48 and 54. This controls outbound data. |
| `legacy_submitted` | Accepted forced-rate submissions at all selected legacy speeds. |
| `data_6m_submitted` | Only the 6 Mbps subset. A zero while testing 12 can be expected. |
| `eapol_basic_submitted` | Accepted EAPOL submissions with the workaround. Submission counters do not establish over-the-air success. |
| `tx_amsdu_advertised` | `-1` before setup, `0` disabled, `1` enabled. Verified `0` in the successful sweep. |

The AP can send HE frames at a different speed. A Wi-Fi 6 association and a legacy 12 Mbps transmit rate can coexist. Radio link rate and application payload throughput are different measurements.

## 5. Benchmark results

### Reproduce the tests

On the board, get its current IPv4 address with `ip -4 addr show wlan0`. On Windows, stop any previous server with Ctrl+C. Run one Python helper at a time from the folder containing it. Use a trusted LAN. During this session an OPNsense rule was needed between the board's WLAN and the PC. Limit TCP 8765 to the test board and PC, then close the temporary access when finished.

```powershell
Set-Location "$HOME\Downloads"
$Board = Read-Host "Current S31 IPv4 address"
python .\s31-irq.py $Board
```

The server prints two commands for the **S31 serial console**. The first downloads a temporary shell script with `wget`. The second verifies its SHA-256 digest against the PC's printout before running it. Use the fresh commands from the selected server. If automatic address selection chooses the wrong NIC, append `--bind` followed by the PC's reachable LAN IPv4 address. A new DHCP address may require restarting the server with the updated board IP.

| Test | Purpose |
|---|---|
| `s31-rate-test` on the board | Six 512-byte pings per candidate. Default target `1.1.1.1`. Accepts a reachable IPv4 address as its argument. Run over serial. |
| `s31-bench.py` | Initial upload and download checks. |
| `s31-tx-check.py` | 512 KiB POSTs comparing 6 and 9 Mbps at MTUs 1500 and 1280. Records partial uploads on the PC. |
| `s31-tx-sweep.py` | Three 512 KiB uploads per candidate at MTU 1500. Primary rate comparison. |
| `s31-throughput.py` | One and two simultaneous connections, 512 KiB each. Measures overlap during uploads. |
| `s31-cpu.py` | First 2 MiB CPU test. Sampling overhead affected the interval. Superseded for CPU diagnosis by the IRQ test. |
| `s31-irq.py` | Two 15-second quiet intervals around verified 2 MiB TX and RX. Reads counters at boundaries. |
| `s31-state.py` | Compare connected, detached, interface down and reconnected, plus a fixed CPU workload. First run recorded in section 8. |
| `s31-ps.py` | Power-save probe rejected on this build with error -95. No timed trials ran. |

The Python helpers are separate working files. A Git checkout alone may lack them. TX means the S31 uploads to the PC. RX means the S31 downloads. Mbps is decimal megabits per second. KiB and MiB measure binary payload sizes.

### Why short pings misled us

- Before the final A-MSDU fix, 24 Mbps returned 6/6 small pings but recorded 18 retries. With 50 larger 1,200-byte pings it lost 34% and logged 414 additional retries and 17 failures.
- At 9 Mbps the PC received only 164,906 of 524,288 bytes at MTU 1500 and 282,274 at MTU 1280 before early EOF. The S31 timeout and a PC-side 400 response were consistent with an incomplete request. A missing confirmation did not mean zero bytes reached the PC.
- After the final fix even 36 Mbps returned all six small pings, but required 44 retries. At 48 Mbps only 3/6 returned, and at 54 Mbps none did. The rate sweep returned to 6 successfully.
- Earlier and later runs had different signal levels, firmware and sampling costs. Compare rates within a controlled run. Do not attribute all improvement between runs to one patch.

### Controlled upload sweep with TX A-MSDU disabled

Three verified 512 KiB transfers per rate, MTU 1500, signal about −43 dBm. Packet counts come from station statistics and can include other traffic.

| Forced TX Mbps | Verified | Payload Mbps | TX packets | Retries | TX failed |
|---:|---:|---:|---:|---:|---:|
| 6 | 3/3 | 1.084 | 1,105 | 100 | 0 |
| 9 | 3/3 | 1.108 | 1,103 | 241 | 0 |
| **12** | **3/3** | **1.228** | **1,103** | **116** | **0** |
| 18 | 3/3 | 0.942 | 1,105 | 1,131 | 0 |
| 24 | 3/3 | 0.653 | 1,105 | 3,382 | 1 |

**Decision** — 12 Mbps was about 13% faster than 6 in this sweep. The higher rates lost useful throughput to retries. Keep the conservative default until other boards, access points and signal levels have been tested.

### One connection versus two

At 12 Mbps TX and MTU 1500, with signal around −43 dBm, two trials per condition gave these aggregate rates.

| Direction and stream count | Board Mbps | PC upload body Mbps | Retries | Failed |
|---|---:|---:|---:|---:|
| TX × 1 | 1.188 | 1.608 | 92 | 0 |
| TX × 2 | 1.177 | 1.552 | 132 | 0 |
| RX × 1 | 1.824 | — | 6 | 0 |
| RX × 2 | 1.744 | — | 9 | 0 |

The board timed the full wget invocation. The PC timed the interval from first to last body read. The two single uploads each had a 0.92 s difference. The measurement cannot assign that entire interval to process startup. Parallel uploads overlapped only 32% and 42% of their combined receive windows, so the result is limited to this test.

## 6. CPU and interrupts

### RC1 idle baseline and per-core test

**30 December 2026 · N32R32.** The connected board reported 36.45% non-idle across both CPUs before either dashboard started. Earlier quiet runs with 12 Mbps TX were around 38%. This makes the original Control Center bug a separate issue. Its corrected supervisor slept at 0% in the observed disconnected samples. The original PC monitor kept checking HTTP after the dashboard server stopped. The current Windows monitor uses ping and SSH by default.

| 30-second sample | CPU0 idle | CPU1 idle | CPU0 hard IRQ | CPU1 hard IRQ | Both cores non-idle | MAC/s |
|---|---:|---:|---:|---:|---:|---:|
| Neither service started | 51.4% | 75.7% | 29.5% | 17.2% | 36.45% | 195.5 |
| Original dashboard running with page hidden | 51.7% | 74.2% | 29.5% | 17.4% | 37.05% | 190.2 |
| Both pages refreshing, fixed Control Center | 47.3% | 66.1% | 31.0% | 18.7% | 43.30% | 190.0 |
| Dashboard refreshing, Control Center disconnected | 50.2% | 72.0% | 30.1% | 17.7% | 38.90% | 191.3 |

For the first row, hard IRQ time averaged 23.35 percentage points of the reported per-core totals. Soft IRQ time added 4.95 points. The other 8.15 points include other non-idle time. These are system measurements. Subtracting two rows does not isolate one program. The mesh client was pinned to the stronger AP before these measurements. The later RC1 test confirmed channel 11.

**Why CPU1 matters.** In the [S31 interrupt code](https://github.com/GrieferPig/linux-esp32-s31/blob/8b172cef95d42f954ff96d1ad4db2aeb6420fad8/drivers/irqchip/irq-esp-smp-s31.c#L200-L275), each core can service a local system timer. The [RISC-V timer wrapper](https://github.com/GrieferPig/linux-esp32-s31/blob/8b172cef95d42f954ff96d1ad4db2aeb6420fad8/drivers/clocksource/timer-riscv.c) calls the timer handler directly. This path can do work while the generic `riscv-timer` interrupt count stays at zero. The [idle loop](https://github.com/GrieferPig/linux-esp32-s31/blob/8b172cef95d42f954ff96d1ad4db2aeb6420fad8/kernel/sched/idle.c#L332-L336) restarts the tick in forced polling mode. The radio driver requests polling on association. No timer duration is available from these event counts alone.

**Keep the current settings.** In experiment 0007, disabling the Wi-Fi polling request reduced quiet load from 33.8% to 23.8% but increased job time from 3.130 to 3.395 seconds. In a separate isolated 6 Mbps test on image 0008, job times were 2.117, 3.180 and 2.108 seconds on channels 1, 11 and 1. Those results justify measuring useful work alongside idle time. They do not establish the best channel on this mesh. Leave radio affinity, TX rate, polling and kernel settings alone for the first run.

**Windows PowerShell** · Save `s31-baseline.py` in Downloads. Use the current board IPv4 address and the PC that already has its verified SSH host key. Leave Wi-Fi associated. For a quiet sample, pause the PC watcher with Ctrl+C, close refreshing pages and avoid file transfers. Closing the Control Center launcher leaves its supervisor and any managed jobs running. Record any active apps. Resume the watcher after the test.

```powershell
Set-Location "$HOME\Downloads"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$Board = Read-Host "Current S31 IPv4 address"
& $py .\s31-baseline.py $Board
```

Allow about two minutes. One SSH connection streams a shell script to the board. It samples two quiet intervals around four short 4 MiB jobs in CPU0, CPU1, CPU1, CPU0 order. Each job reads zeros through a pipe and verifies a checksum. Only the test children are pinned. This workload includes pipe and process overhead and differs from the old two-worker test. Use `--idle-only` when running the workload would interfere with another task. The helper uses uptime, keeps data in RAM and makes no configuration changes.

- Compare the two quiet samples. If traffic, CPU load or snapshot width changes substantially, repeat before drawing conclusions. The script checks the AP and frequency at boundaries and omits SSIDs and device addresses from its report.
- The timer row uses high-resolution timer events when exposed by `/proc/timer_list`. A dash means unavailable. SCHED and TIMER are softirq counts, separate from timer hardware events. Do not add them together.
- A CPU0/CPU1 elapsed-time ratio above 1 means that CPU0 took longer for the same work. Look for a repeatable difference on both passes. CPU1 timer activity with a quiet MAC row supports investigating the timer path, but does not prove how much time it consumes.
- Local shell and parser checks passed with simulated S31 inputs and real host worker runs. The [first RC1 hardware run](#first-rc1-result-on-the-pinned-mesh-ap) also completed.

### First RC1 result on the pinned mesh AP

On 30 December 2026, the first hardware run started and finished at 2462 MHz (channel 11), −43 dBm, with `legacy_mbps=12` and `data_6m=Y` reported at startup. The helper counted one Control Center process and no original dashboard process. Both quiet samples recorded around one received WLAN packet per second and no transmitted packets at the displayed precision.

| Measurement | Quiet A | Quiet B |
|---|---:|---:|
| Elapsed time and widest snapshot, seconds | 31.41 / 1.08 | 31.47 / 1.15 |
| Two-core mean non-idle | 36.97% | 35.79% |
| Non-idle CPU0 / CPU1 | 46.6% / 27.3% | 45.2% / 26.3% |
| Hard IRQ CPU0 / CPU1 | 29.1% / 17.6% | 28.3% / 17.3% |
| Soft IRQ CPU0 / CPU1 | 4.6% / 5.9% | 4.5% / 5.4% |
| Total accounting ticks/s CPU0 / CPU1 | 87.0 / 97.4 | 87.4 / 98.1 |
| High-resolution timer events/s CPU0 / CPU1 | 101.4 / 100.4 | 101.0 / 100.5 |
| SCHED softirqs/s CPU0 / CPU1 | 97.5 / 95.4 | 97.4 / 93.0 |
| MAC interrupts/s CPU0 / CPU1 | 169.3 / 0 | 163.0 / 0 |

**Fixed work.** CPU0 took 4.84 seconds twice. CPU1 took 4.25 and 4.16 seconds. CPU0 took 15.1% longer relative to CPU1. Moving this job from CPU0 to CPU1 saved 0.635 seconds on average, or 13.1% relative to CPU0. The two comparisons support using CPU1 as a candidate for a single, compute-heavy worker. This result includes process startup and pipe traffic. It does not justify pinning the system, the supervisor or all applications to CPU1.

**Timer observations.** Both cores recorded about 100 high-resolution timer events per second even though the generic `riscv-timer` row stayed at zero. This supports the local timer explanation for the zero row. It does not measure timer handler duration. The MAC events ran on CPU0 only. The channel matches the slower channel in an earlier controlled test, but the AP, rate, firmware and workload differ. Only a matched comparison could isolate a channel effect here.

**Accounting check.** The average of the two non-idle readings was 36.38%. Each percentage uses the reported ticks on that core as its denominator. The per-core totals differed consistently, so avoid treating that number as an exact fraction of wall time or a prediction of recoverable performance. The [kernel CPU counters](https://man7.org/linux/man-pages/man5/proc_stat.5.html) use USER_HZ units. The pinned kernel's [stat implementation](https://github.com/GrieferPig/linux-esp32-s31/blob/8b172cef95d42f954ff96d1ad4db2aeb6420fad8/fs/proc/stat.c#L25-L38) can take idle time from a separate source. A count of timer events is a different measurement from the sum of these time fields. The cause of the discrepancy remains open.

### Short counter check over USB

Leave the board on the current AP. Pause the PC watcher and dashboard refreshes for this minute. On the S31 serial shell, paste the block below. It timestamps only the CPU rows and avoids SSH, timer listings, radio queries and benchmark jobs. It reads the user, nice, system, idle, I/O wait, hard IRQ, soft IRQ and steal fields. The guest fields overlap earlier counters and are excluded.

```sh
for pass in 1 2; do
    read -r t0 rest < /proc/uptime
    { read -r all; read -r c0; read -r c1; } < /proc/stat
    read -r t1 rest < /proc/uptime
    printf '%s\n' "time $t0 $t1" "$c0" "$c1"
    if [ "$pass" = 1 ]; then sleep 60; fi
done | awk '
$1=="time" { n++; t[n]=($2+$3)/2; width[n]=$3-$2; next }
{
  sum=0
  for (i=2;i<=9;i++) sum+=$i
  if (n==1) { base[$1]=sum; next }
  dt=t[2]-t[1]
  if (dt<=0) exit 1
  printf "%s %.2f ticks/s over %.2fs (reads %.2f/%.2fs)\n",$1,(sum-base[$1])/dt,dt,width[1],width[2]
}'
```

**USB result, 30 December 2026.** Over 60.47 seconds CPU0 reported 86.79 ticks/s and CPU1 reported 98.03 ticks/s. The gap was 11.24 ticks/s. This matches the earlier CPU0 readings of 87.0 and 87.4 and CPU1 readings of 97.4 and 98.1 closely. The discrepancy reproduced without the baseline helper’s long snapshots. It does not establish missing cycles, lost timer interrupts or an equivalent percentage of recoverable performance.

### Compare accounting at rest and under load

The mesh can pin a client to an AP but cannot force that client onto a particular channel. Leave the AP and its settings alone. Switching APs also changes signal, location and other conditions. Defer a channel-only comparison until a controlled test AP is available.

This test checks whether CPU0 gets closer to 100 accounted ticks/s during a sustained job. In this kernel, [the idle counter](https://github.com/GrieferPig/linux-esp32-s31/blob/8b172cef95d42f954ff96d1ad4db2aeb6420fad8/fs/proc/stat.c#L25-L38) can come from idle duration tracking while [interrupt time](https://github.com/GrieferPig/linux-esp32-s31/blob/8b172cef95d42f954ff96d1ad4db2aeb6420fad8/kernel/sched/cputime.c#L39-L92) can be measured on interrupt entry and exit. That makes an idle-versus-busy comparison useful. It does not identify a kernel bug.

**Windows PowerShell** · Save `s31-accounting.py` in Downloads. Pause the watcher and page refreshes, keep the same AP and run from a PC with a verified SSH host key. Substitute the current address. Resume the watcher afterward.

```powershell
Set-Location "$HOME\Downloads"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$Board = Read-Host "Current S31 IPv4 address"
& $py .\s31-accounting.py $Board
```

Allow about two minutes. The test runs two 20-second quiet windows around four 8 MiB jobs in CPU0, CPU1, CPU1, CPU0 order. Each job streams zeros through a checksum process. The script checks the digest and samples both cores around every job. It sets affinity only for its workers. It checks the AP and frequency at phase boundaries, keeps samples in RAM and makes no persistent change. A change between checks can go undetected.

Read each core’s four numbers as total, idle, user + nice + system, and hard + soft IRQ ticks per second. Totals include I/O wait and steal. MAC counts use their own timing just outside the CPU snapshots. Compare CPU0’s total and idle fields in both CPU0 rows against the quiet and CPU1 rows. If the gap closes when CPU0 idle approaches zero, investigate idle accounting first. If the gap persists when CPU0 is busy, examine broader timekeeping and IRQ accounting. Compare job duration only within the same workload size. The earlier 4 MiB times are from a shorter test. The helper passed local tests on Linux with simulated S31 link and IRQ data. The live results follow.

**Board results, 30 December 2026.** The link stayed at 2462 MHz at the sampled boundaries, with signal between −44 and −42 dBm. The widest CPU snapshot took 0.17 seconds. Each row averages two phases. The CPU columns show total and idle ticks per second.

| Phase | CPU0 total / idle | CPU1 total / idle | 8 MiB elapsed, A and B | Mean elapsed |
| --- | ---: | ---: | ---: | ---: |
| Quiet | 86.60 / 45.10 | 97.70 / 71.65 | — | — |
| Job on CPU0 | 99.10 / 0.90 | 96.70 / 73.85 | 8.62 s, 8.96 s | 8.790 s |
| Job on CPU1 | 83.45 / 35.40 | 99.60 / 0.00 | 7.26 s, 7.57 s | 7.415 s |

**What the counters tell us.** CPU0 recorded 86.6 ticks/s in both quiet windows. When CPU0 ran the job, about 93% of its gap to 100 ticks/s closed. When CPU1 ran it, CPU0 recorded even fewer ticks than at rest despite also recording less idle time. The gap depends on which core is working. Idle accounting is worth checking, but idle duration alone cannot explain this pattern. The earlier 36% figure describes the non-idle share of the time Linux accounted for. We cannot tell how much CPU time an optimization could free up by assigning the gap to either busy or idle time.

**What to do.** CPU1 finished both jobs sooner, saving 1.375 seconds on average (15.6% of the CPU0 time, including startup). The earlier 4 MiB test favored CPU1 too. During their respective jobs CPU0 and CPU1 averaged 30.5 and 29.8 combined IRQ and softIRQ ticks/s. Those rates alone do not explain the timing difference. Leave scheduling and radio settings unchanged. For a CPU-heavy application, compare its normal runtime with a run pinned to CPU1 before making affinity permanent. Resume the ping and SSH watcher after testing. This benchmark does not diagnose intermittent SSH timeouts.

### Kernel configuration confirmed in WSL

From the repo root this prints enabled options from the kernel build that produced our six-patch baseline.

```bash
grep -E '^CONFIG_(HZ|NO_HZ|IRQ_TIME|TICK_CPU|VIRT_CPU|PREEMPT|HIGH_RES_TIMERS|SMP|CPU_IDLE)' \
  out-s31-no-amsdu/build/linux-8b172*/.config
```

**Recorded 2026-12-27**

```text
CONFIG_NO_HZ_COMMON=y
CONFIG_NO_HZ_IDLE=y
CONFIG_HIGH_RES_TIMERS=y
CONFIG_PREEMPT_BUILD=y
CONFIG_PREEMPT=y
CONFIG_PREEMPT_COUNT=y
CONFIG_PREEMPTION=y
CONFIG_TICK_CPU_ACCOUNTING=y
CONFIG_IRQ_TIME_ACCOUNTING=y
CONFIG_PREEMPT_RCU=y
CONFIG_SMP=y
CONFIG_HZ_100=y
CONFIG_HZ=100
CONFIG_CPU_IDLE=y
CONFIG_CPU_IDLE_GOV_MENU=y
```

- `HZ=100` gives a nominal 10 ms scheduler tick. `NO_HZ_IDLE` allows Linux to stop periodic scheduler ticks on idle CPUs. The nominal tick frequency does not impose a 100-per-second limit on device interrupts or high-resolution timers.
- Both CPUs are available to Linux. Kernel preemption, high-resolution timers and interrupt-time accounting are configured. A compiled-in idle governor does not prove which low-power state the board enters.
- The captured boot command line included `irqaffinity=1 esp32s31_idle=wfi`. The SMP log reported concurrent per-hart WFI enabled. Verify actual interrupt placement using `/proc/interrupts`.
- This config is evidence about the generated build. If the image changes, capture it again and record the image checksum. The filter omits commented-out settings.

### Measurement correction

The original CPU script read several files in shell loops around `sleep 3`. Its reported upload sample intervals were 7.62 and 7.30 s and one RX sample was unavailable. Those durations included measurement work. They do not establish a timer fault. The more useful IRQ script reads the counters in bulk. Its snapshot widths were 0.08–0.12 s.

### Earlier verified transfer run

Forced TX 12 Mbps, MTU 1500, TX A-MSDU flag 0, signal −59 to −60 dBm. Each transfer was 2 MiB.

| Direction | Board Mbps | Board seconds | PC body Mbps | TX packets | Retries | Failed |
|---|---:|---:|---:|---:|---:|---:|
| Upload | 1.434 | 11.70 | 1.637 | 1,458 | 173 | 0 |
| Download | 2.283 | 7.35 | — | 231 | 18 | 0 |

The download row counts the board's outgoing packets during download. The interface byte-rate windows differed slightly from the timed payload transfers. Do not mix those denominators.

| Phase | Seconds sampled | CPU0 busy | CPU1 busy | CPU0 IRQ | CPU1 IRQ | CPU1 softirq | Interrupts/s | Switches/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Quiet before | 15.65 | 49.3% | 27.2% | 30.2% | 17.6% | 5.9% | 192.8 | 284.8 |
| TX | 12.12 | 94.1% | 87.3% | 41.1% | 30.0% | 41.1% | 412.2 | 241.1 |
| RX | 7.75 | 92.3% | 99.7% | 40.8% | 30.3% | 24.7% | 351.7 | 208.8 |
| Quiet after | 15.74 | 48.3% | 26.8% | 29.5% | 17.4% | 5.6% | 188.4 | 276.5 |

Busy here is 100% minus idle. I/O wait was zero in these samples. IRQ and softirq columns are components of busy time. The two quiet samples averaged about **38% busy across the two CPUs**. That is the current estimate, replacing the earlier roughly 45% figure.

### Where the interrupts went

Rates are events per second. Pairs are **CPU0 / CPU1**. Linux IRQ numbers can change with a new build. Use the interrupt matrix source and driver label to identify them.

| Source | Quiet before | TX | RX | Quiet after |
|---|---:|---:|---:|---:|
| IRQ 50, source 120, Wi-Fi MAC | 178.6 / 0 | 301.4 / 0 | 264.6 / 0 | 172.8 / 0 |
| IRQ 48, source 122, Wi-Fi power | 6.7 / 0 | 5.6 / 0 | 5.8 / 0 | 6.9 / 0 |
| IPI0 rescheduling | 0.5 / 0.6 | 1.1 / 0.9 | 0.5 / 0.4 | 0.5 / 0.6 |
| IPI1 function calls between cores | 1.9 / 4.4 | 13.9 / 89.5 | 31.6 / 49.0 | 2.4 / 5.0 |
| NET_RX softirq | 0 / 4.0 | 0 / 94.3 | 0 / 73.0 | 0 / 3.7 |
| TASKLET softirq | 0 / 0 | 0 / 70.2 | 0 / 0 | 0 / 0 |
| SCHED softirq | 97.9 / 95.2 | 60.7 / 49.7 | 58.3 / 16.8 | 97.8 / 84.9 |

The MAC averaged 175.7 events/s out of 190.6 reported interrupts/s while connected and quiet, about **92% by count**. This cannot tell us how much CPU time that interrupt handler consumed. CPU1 reported substantial IRQ time even though both displayed radio IRQs ran on CPU0. The source of that time remains open. NET_RX counts softirq activity, not individual packets. Leave IRQ affinity, driver queue depth, tick rate and CPU accounting unchanged while collecting the comparison.

## 7. Boot and persistence

**Why does it pause after JFFS2?** The last visible line says the extended-attribute subsystem completed. BusyBox init runs `/etc/init.d/rcS` synchronously before starting the login prompts. That script runs the numbered startup scripts in order. The last visible message alone cannot identify a slow script. Our USB console was ttyGS0, while `/proc/consoles` showed ttyS0 as the preferred console.

| Observed startup point | Approximate seconds since boot |
|---|---:|
| PID 1 process start | 0.05 |
| syslogd | 47.41 |
| klogd | 48.14 |
| crond | 61.28 |
| getty processes | 61.84–61.95 |
| Running udhcpc and wpa_supplicant instances | 150.98 and 155.06 |

Those are approximate start times of the processes still alive when sampled. The command below uses 100 userspace clock ticks per second for this board. This conversion is separate from the kernel scheduler setting. They cannot establish how long each startup script took. Later network processes may have been started manually. No evidence yet pins the delay on JFFS2, DHCP or radio initialization alone.

- `S00persist` checks the mount, migrates settings when the layout marker is absent, restores selected settings and overlays, and conditionally sets up zram. Files under `/run` are transient.
- `S00s31-radio` reads `/etc/modprobe.d/esp32s31-radio.conf`, a symlink to `/persist/etc/modprobe.d/esp32s31-radio.conf`. It handles built-in and modular drivers differently.
- With `mode=wifi` in the file, one test still printed `mode=combo`. The live device tree had radio and Wi-Fi enabled and Bluetooth disabled. The mode string alone was inconclusive. `esp32-config radio restart` could leave wlan0 down and the supplicant absent.
- `S40network` invokes `ifup -a`. The persistent supplicant configuration was `/persist/etc/wpa_supplicant.conf`. `S47ntpd` and `S95userapp` depend on separate enable settings.
- The radio reported fallback to full RF calibration after NVS was unavailable. The regulatory database load also failed. The repeated `W (...) wifi:` lines expanded to rate and power listings. None of those messages alone established the cause of the failed handshake.
- `radio_health` and the attempted debugfs `hwflags` path were unavailable on this image. The sixth patch added a directly readable parameter for that reason.

**Read-only checks on the board**

```sh
tty
cat /proc/consoles
cat /proc/uptime
awk '$2 ~ /^\((init|syslogd|klogd|udhcpc|wpa_supplicant|ntpd|crond|getty)\)$/ {
    printf "%8.2f seconds  %s\n", $22/100, $2
}' /proc/[0-9]*/stat | sort -n
ls -l /etc/modprobe.d/esp32s31-radio.conf
cat /etc/modprobe.d/esp32s31-radio.conf
for dev in radio radio/wifi radio/bluetooth; do
    echo "$dev"
    cat "/proc/device-tree/soc/$dev/status"
    echo
done
dmesg | grep -Ei 'radio core|TX BA|retirement failed|hardware restart|TX_AMSDU'
```

Two optional experiments were prepared separately. `s31-boot-trace.patch` instruments rcS and writes `/run/s31-boot.log`. `s31-wlan-autoup.patch` adds `S39wlan0` ahead of networking and writes `/run/s31-wlan0.log`. Neither is counted among the six confirmed kernel patches. Deployment and results remain unverified.

## 8. Next test and running log

### TinyStories and Story Lab

The [apps directory](../../apps/README.md) contains three independent ways to run TinyStories on RC1. For a quick hardware check, use the [PowerShell CLI](../../apps/s31-stories/). It uploads a temporary file to RAM and checks the default output automatically. You can leave the firmware and startup hooks alone.

| Physical N32R32 test | Prompt tokens | New tokens | First token | Total | Decode rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lily, greedy | 5 | 40 | 236 ms | 2.676 s | 15.98 tokens/s |
| Little robot, seed 2236182566 | 12 | 96 | 418 ms | 6.271 s | 16.23 tokens/s |

The CLI ran under UID 61031. Times exclude SSH login and upload. Decode rate excludes the first generated token. The default run matched the reference, and replaying the robot seed under RV32 emulation produced the same story. These are individual measurements with different prompts and settings.

For the next hardware test, follow [Story Lab on the S31](../../apps/s31-story-board/). Close PowerShell after installation, open port 8081 and try both examples. Record app and per-core CPU, available RAM, current and peak RSS, first-token latency and decode rate. The [PC-hosted version](../../apps/s31-story-lab/) is another option if you want to keep the web page on localhost. Both web builds have passed emulator tests. Check the [hardware checklist](S31-TODO.md) for outstanding board tests.

### Read-only telemetry on port 8080

The S31 serves the web page itself. For a first install, follow the [build and upload instructions](../../apps/s31-dashboard/README.md#install-from-powershell). You can run this dashboard independently of Control Center.

**Already installed?** In PowerShell at the checkout root, check the server before starting it.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py .\apps\s31-dashboard\deploy.py $Board --action status
```

If it prints `Dashboard stopped`, run `& $py .\apps\s31-dashboard\deploy.py $Board --action start`. If it prints a PID, skip that step. Run `Start-Process "http://${Board}:8080/"` on the allowed PC. The files survive a reboot, but the server needs to be started again. See the [owner’s manual](OWNERS_MANUAL.md#web-dashboard) to change viewers, stop the server or measure CPU use.

### First Control Center run

**30 December update.** Use the idle-fix package for a new installation. If it is already running, skip the installation. Control Center works without the original dashboard. Follow the owner’s manual for an existing installation.

**Start here if the N32R32 is already running RC1.** Keep the working firmware and 12 Mbps Wi-Fi profile. This test adds a small application to the existing storage partition. It requires no reflash, boot script edits or SSH forwarding. The older Wi-Fi experiments below are historical and can interrupt the connection.

The read-only dashboard lives on the board at port 8080. Control Center opens a separate page on your Windows PC and sends commands through SSH. A native C program on the board, `s31cc`, supervises the scripts you start. The two tools can coexist. Record which are running when you measure CPU use.

**Before installing**

1. Use USB serial to run `s31-status` and `s31-ssh status`. Note the current IPv4 address and host fingerprint. The examples use `192.0.2.18`. Substitute the actual address throughout.
2. At the **S31 shell**, check the storage mount and free space.

```sh
awk '$2=="/mnt" {print}' /proc/mounts
df -h /mnt
```

Look for `mtd:storage /mnt jffs2 rw,...`. If that line is absent, stop and follow the storage recovery instructions in `OWNERS_MANUAL.md`. An empty directory alone does not prove storage is mounted.

3. On Windows, confirm [SSH access](#upload-from-windows-over-ssh) from the same account you will use to install. Compare any new key with the USB fingerprint. Use the existing `s31-tools` Python environment and Debian WSL with the RC1 cross-compiler.
4. Open PowerShell at the root of the checkout. Start each [Control Center](../../apps/s31-control/) command block below at the checkout root unless indicated otherwise. If already installed, skip installation and reconnect. For high idle CPU on an old build, follow the [upgrade instructions](../../apps/s31-control/README.md#update-an-existing-installation-to-fix-high-idle-cpu). The included `S31-Control-Preview.html` is an offline demo with simulated data. It never runs your scripts.

**Windows PowerShell · first install only**

```powershell
Set-Location .\apps\s31-control
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
wsl.exe -d Debian -- bash ./build.sh
if ($LASTEXITCODE -eq 0) {
    & $py .\control.py $Board --install
}
```

WSL builds `dist/s31cc`. The launcher checks the RV32 binary and checksum, uploads it to `/mnt/apps/s31cc` and opens an SSH session. Expect up to two password prompts. The first Python mount may take a while.

Leave PowerShell open. Use the full private `127.0.0.1` link printed by the launcher if the browser does not open. The port and token change each launch. Keep this URL out of screenshots and shared logs.

**Run one script at a time**

1. Select **Files → Upload** and choose `examples\heartbeat.sh` from the extracted folder. Leave **Auto** and **Retry** off.
2. In **Applications**, start `heartbeat.sh` and select its **Logs**. Expect UID `61031` and an uptime line every five seconds. If the UID differs, stop the app and investigate before running other code.
3. Note the PID and uptime. Press **Ctrl+C** in PowerShell to close the PC connection, then use the next command block. Check whether the same PID is still running and uptime advanced. Stop the script in **Applications**.
4. Choose **Applications → Import ZIP**, select `examples\memory.zip`, review the Python source and select **Install script**. Start `memory.py`. Look for `MemAvailable` about every ten seconds. Stop it when finished.

**Windows PowerShell · reconnect from the checkout root without reinstalling**

```powershell
Set-Location .\apps\s31-control
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py .\control.py $Board
```

**Ctrl+C** closes the PC launcher. The supervisor is designed to keep jobs running on the S31. To stop the supervisor and its managed jobs, press **Ctrl+C** and run this in the same PowerShell window. Wait five seconds before reconnecting.

```powershell
& $py .\control.py $Board --shutdown
```

**Auto** applies when the supervisor starts. Without the optional boot setup, the first PC connection after reboot launches it. **Retry** allows three restarts after failures, five seconds apart. Run trusted scripts only. They share one account and can consume RAM or use the network.

Record the binary size, UID, PID before and after reconnect, and any errors in `S31-TODO.md`. The Linux host tests used socket pairs for the supervisor transport and simulated browser elements. The fixed RV32 supervisor and browser ran on this board. Verify the job UID and reconnect behavior with a managed job in a separate test.

### Start NTP and Control Center at boot

This is optional for the RC1 N32R32 with the idle-fix supervisor already installed. The board can run **Auto** apps with the PC off. The browser still runs on Windows over SSH. The old web dashboard stays off unless you start it separately.

**Before enabling** · In a fresh PowerShell window, run `$Helpers = (Resolve-Path .\scripts\helpers).Path` from the checkout root. Use [s31-boot.py](../../scripts/helpers/s31-boot.py) from this checkout. Review the **Auto** switches under **Applications**. Leave them off for the first test unless you want those scripts to run unattended. Close the PC launcher with Ctrl+C. Use the PC that already knows the verified SSH host key. Substitute the current board address.

**Windows PowerShell**

```powershell
Set-Location "$Helpers"
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py .\s31-boot.py $Board status
```

Use `s31-boot v4` from the current checkout. It recognizes v2 and v3 startup programs and preserves the optional [rack monitor](../../apps/s31-rack/) when changing Control Center or Wi-Fi recovery. A rack-only install reports `program=rack-only`. If you see `stat: not found`, replace any earlier helper with v4 and repeat `status`. The first helper relied on a command missing on this RC1 board. Those warnings alone do not indicate a mount failure. Versions 2 through 4 use `ls -ldn` to check numeric ownership and permissions in both setup and the boot program. If either check still fails, keep the output and investigate before enabling startup.

Look for both checks marked `OK`, then `program=stock` with `enabled=0` or the previously installed `program=s31-boot`. If a custom program is present, keep it and review how to combine the two before continuing. A missing boot record is normal before the first reboot.

```powershell
& $py .\s31-boot.py $Board enable
```

Check for `NTP enabled=1` and `User app enabled=1 program=s31-boot`. The helper keeps the configured NTP server and timezone. It enables NTP if needed and schedules the supervisor for the next boot. It leaves running apps alone. If setup fails or SSH drops, check status again before rebooting. A partially completed setup may have saved only one service.

**S31 shell** · When active work is finished, reboot once. SSH will disconnect.

```sh
sync
reboot
```

**Verify before opening Control Center.** Allow about two minutes for startup and DHCP. If the IP changed, update `$Board`. In the same PowerShell window in `scripts/helpers` run the following.

```powershell
& $py .\s31-boot.py $Board status
```

| Check | What proves it worked |
|---|---|
| Clock | `NTP enabled=1`, a process ID and UTC close to a trusted clock. Allow extra time for DNS and synchronization. |
| Boot attempt | `OK cc1 replied` confirms the startup program reached the supervisor. Look for `Python ready` before using Python apps. |
| Still running | One `s31cc` PID with the launcher closed, plus `Control socket present`. A PC session can add a second relay PID. |

Use the normal `control.py` command to open the browser afterward. An SSH login alone does not start the supervisor. A script that requires accurate timestamps must wait for a valid clock because NTP synchronization can finish after apps start.

**Undo** · From `scripts/helpers` run `& $py .\s31-boot.py $Board disable-cc`. This disables future Control Center launches and its Wi-Fi retry. It preserves rack monitoring if installed, otherwise it restores stock startup. NTP, app policies and live jobs are unchanged. From the Control Center folder, `& $py .\control.py $Board --shutdown` stops current jobs and the supervisor for this session. A future PC connection can launch it again. To turn off NTP separately, run `esp32-config nonint do_ntp disable` on the S31.

**How the startup sequence works**

1. `S00persist` reads `/persist/etc/fstab.extra`. The existing RC1 entry mounts `mtd:storage` at `/mnt`. The helper leaves the mount table and Wi-Fi settings alone.
2. `S47ntpd` reads `/etc/default/ntpd`. The helper uses `esp32-config nonint do_ntp enable` only when disabled. If already enabled with no process, it requests a service start. Configuration files are linked into `/persist/etc`.
3. `S95userapp` reads `/etc/default/userapp` and launches `/usr/local/bin/startup-program` in the background. Setup checks the persistent links, hashes the existing program against the stock RC1 text or this helper’s version, and publishes verified files by rename under `/persist`. No kernel rebuild, cron job or change to the read-only init scripts is required.
4. The launcher checks the writable JFFS2 mount and root ownership and permissions on the executable and its parent directories. It tries up to 30 times at two-second intervals for a WLAN IPv4 address. Offline it uses `0.0.0.0` as a telemetry label. It prepares Python as root as the PC launcher does. Shell apps can still run if Python is unavailable.
5. The launcher sends one `hello` request to the local relay, checks the `cc1` reply, records the result in `/run/s31-boot.status` and exits. The supervisor uses its existing lock and Unix socket. The transient userapp PID file is removed if it belongs to this launcher. Use the boot record, socket and live PIDs to check it. The init script’s own status tracks the short-lived launcher. There is no watchdog restarting a deliberately stopped supervisor.

**USB recovery** · If a managed app interferes with networking, check `cat /run/s31-boot.status` and `cat /etc/default/userapp` on the serial console. For this helper’s hook, run `esp32-config nonint do_startup disable`, then `sync` and `reboot` when safe. This prevents the next automatic launch. Review Auto policies before reopening the browser. Use `disable-cc` to restore the stock program when SSH is available.

**Update check** · Back up both partitions before flashing. Retaining `/persist` keeps the service flags, NTP configuration, hook and mount entry on compatible images. Retaining `mtd:storage` keeps the installed executable and apps. Check both ranges even on a no-erase update. Confirm mounts and the boot record before opening the UI.

**Test boundary** · The RC1 init scripts were exercised with a simulated filesystem and process launcher. The host build answered the startup request over the socket-pair test transport. Setup, repeated enable, rollback, custom hook refusal, missing storage, delayed DHCP, offline fallback and unavailable Python passed host tests. The first live status showed NTP running, the stock startup program disabled and zero Auto policies. Version 2 passed simulated setup, launch and rollback without `stat`. On the N32R32, v2 passed the persistent link and storage checks before and after enabling the hook. The user app changed from `enabled=0 program=stock` to `enabled=1 program=s31-boot`. The existing NTP and supervisor PIDs stayed the same. The first reboot confirmed offline startup. The later v3 reboot confirmed unattended recovery. A cold boot with an Auto app remains to be tested.

**First reboot with the hook enabled.** The board associated about 63 seconds after boot and logged `PREV_AUTH_NOT_VALID` at 66 seconds. The supplied log showed no later association attempt. At roughly 3½ minutes, the USB console showed `OK cc1 replied, IP label 0.0.0.0, Python ready`, one supervisor PID and an ntpd PID. UTC still showed January 1970. The hook worked offline. The subsequent profile listing confirmed `[TEMP-DISABLED]` on the only saved profile. The cause of the hold remains open.

**Recovery on the same boot.** As in the [earlier recovery](#first-split-boot-on-the-n32r32), selecting profile 0 once restored the connection. The supplicant reported re-enablement, completed WPA key negotiation and reached `COMPLETED`. The existing DHCP client was running. IPv4 and the default route returned. All five gateway pings succeeded, averaging 37.880 ms. Both service PIDs remained unchanged. UTC still showed 1970 at 00:07:50 and 00:08:31 on the board clock. Both readings reflect time since boot. The configured server name resolved and both ping requests received replies. The next `date -u` showed 2026-12-31 01:50:12 UTC without a manual NTP restart. This confirms automatic clock recovery after a manual Wi-Fi retry. The exact time to synchronize was not measured. The only log line matching `grep -i ntp` was an unrelated kernel message containing “Mountpoint”.

### Optional Wi-Fi retry at boot

On the first RC1 reboot, the board started offline. After one manual Wi-Fi retry, the PC reached the board over SSH. The same supervisor and NTP process IDs were present, the control socket existed and UTC had recovered. The saved `IP label 0.0.0.0` describes the initial launch. Version 3 shows the current address separately under `Live wlan0 IPv4`. Status checks the socket file. Open the normal PC launcher to test the full browser session.

**Opt in on a connected board.** Use the current `s31-boot.py` v4. Leave the existing boot setup enabled. From the same PowerShell window in `scripts/helpers`, run the following.

```powershell
& $py .\s31-boot.py $Board status
```

Check for v4, both checks marked OK and `User app enabled=1 program=s31-boot`. With one connected profile numbered 0, enable retries for the next boot.

```powershell
& $py .\s31-boot.py $Board wifi-on
```

Expect `Wi-Fi boot retry: on`. The helper verifies the installed hook before replacing it. It leaves the current connection, credentials and NTP settings alone. It does not reboot. When ready, stop active work, run `sync` then `reboot` on the S31, and allow up to five minutes. Check status again before opening Control Center. If SSH is unavailable, use USB serial.

```sh
cat /run/s31-wifi.log
cat /run/s31-boot.status
wpa_cli -i wlan0 status
ip -4 addr show wlan0
ip route
date -u
```

The helper checks about 20, 60 and 140 seconds after the startup hook begins. It can request up to three retries of profile 0 using the same `select_network 0` operation that recovered this board manually. It requires one temporarily disabled profile, a disconnected supplicant, an enabled interface without carrier and no IPv4 address. An accepted request means the command ran. Look for `WPA completed`, an address and a default route to verify recovery. A healthy boot may show no attempts. The worker exits after its startup checks. The small log in RAM disappears on reboot.

**Manual testing.** A deliberate disconnect can look like a temporary hold. Run `touch /run/s31-wifi.pause` over USB before manually disconnecting during the startup window. This blocks pending retries until reboot. The helper skips explicitly disabled profiles and multiple networks. It does not monitor later outages.

**Rollback.** Run `& $py .\s31-boot.py $Board wifi-off` in `scripts/helpers` to remove retries while keeping Control Center, NTP and any rack monitor enabled. Use the v4 helper with rack startup. The separate `disable-cc` action removes Control Center startup and retries, retaining any rack hook. A compatible update must retain both the settings and storage partitions.

**Validation boundary.** Host simulations covered the single-profile retry, a healthy link, a connection restored during inspection, a persistent hold, a rejected request, an explicit pause, administrative down, other profile flags, multiple profiles, repeated activation and exact v2 rollback. The first live v3 retry passed on the N32R32. The underlying cause of the initial hold remains open.

**First live v3 reboot** · The first association ended in deauthentication. The RAM log recorded the worker starting at 69.49 seconds of uptime, the first retry accepted at 96.00 seconds, and WPA completion observed at 139.44 seconds. The last timestamp marks when the worker checked. The connection may have completed earlier. The board reported `wpa_state=COMPLETED` and an IPv4 address matching the Control Center boot label. The supervisor replied and Python was ready. No manual Wi-Fi command was needed.

**Local time** · The clock read 02:34:29 UTC on December 31, 2026, equivalent to 20:34:29 CST on December 30 in US Central time. Both `date -u` and the PC boot helper deliberately print UTC. Run `date` on the S31 to check the local display. If needed, set it once with `esp32-config timezone America/Chicago`.

### Test a Python app at boot

Use [s31-heartbeat.zip](../../apps/s31-control/examples/s31-heartbeat.zip) from `apps/s31-control/examples` with the idle-fix Control Center and the enabled boot hook. Keep the ZIP intact. This is a Python app for the S31. The existing Windows launcher imports it. No compiler, extra Python packages, network access from the app or firmware changes are needed.

**First run** · Close any existing launcher. In a new PowerShell window, set `$Helpers = (Resolve-Path .\scripts\helpers).Path` and `$Control = (Resolve-Path .\apps\s31-control).Path` from the checkout root. Check the boot record and start a browser session. Substitute the board’s current IPv4 address. The first command that contacts the board should report one supervisor, the socket and `Python ready`.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py "$Helpers/s31-boot.py" $Board status
& $py "$Control/control.py" $Board
```

1. Choose **Applications → Import ZIP**, select `s31-heartbeat.zip`, review `heartbeat.py` and choose **Install script**. Leave **Auto** and **Retry** off. If the name is taken, inspect the existing file first.
2. Choose **Start** and **Logs** for `heartbeat.py`. With **Follow** checked, look for at least two lines about ten seconds apart. Allow extra time for the first Python launch. The app checks both real and effective UID. If either differs from 61031 it exits with a STOP message. For any error, leave Auto off and save the log.
3. Expect `uid=61031`, a stable PID and increasing `beat` and `age`. The `parent` value should match the supervisor PID. The `started_at` field is the approximate time in seconds on the board’s monotonic clock when the script began. It stays fixed even if NTP corrects the date.
4. Leave **Auto** and **Retry** off. Note the latest beat, PID, parent and start time. With the app running, press Ctrl+C in the PC launcher and wait 30 seconds. On the USB console run `pidof s31cc` and `ps | grep '[h]eartbeat[.]py'`. Expect the parent PID and one heartbeat process. Run the same PowerShell launcher command again. Open **Logs** without pressing **Start**. The PID, parent and start time should match. Confirm the count and age advanced during the disconnect.
5. Choose **Stop** and wait for the script to stop. Enable **Auto** only and wait for the saved policy message. Keep **Retry** off so a failure stays visible. Press Ctrl+C in the Windows launcher. The saved policy starts the app on the next supervisor launch.

**Check the saved policy** · At the S31 USB prompt, run the following before rebooting.

```sh
cat /mnt/control/.heartbeat.py.cfg
echo
```

Expect `10` for Auto on and Retry off. The file has no trailing newline. If the file is missing or the value differs, check the application name and policy in Control Center before rebooting. Leave the launcher closed for the boot test.

**Prove unattended startup** · Finish any other active work. Run `sync` then `reboot` on the S31. Leave the PC launcher closed. Once the board has started, run these read-only commands over USB serial. If the startup record is still waiting for Wi-Fi or preparing Python, give it time and check again.

```sh
cat /run/s31-boot.status
pidof s31cc
ps | grep '[h]eartbeat[.]py'
```

Expect one supervisor and one Python heartbeat. Record the Python PID **before reconnecting**. PIDs can change or be reused across boots. Compare the post-boot USB reading with the next browser session on that same boot. If the process listing is blank, capture the boot record and run `ps` to check for a shortened command line. Keep the launcher closed while collecting evidence. A PC connection can start a stopped supervisor and its Auto apps.

Run the PowerShell commands again. In **Applications → heartbeat.py → Logs**, verify the PID matches the post-boot USB reading and the count advances. Leave the script running, press Ctrl+C in PowerShell, wait 20 seconds and reconnect. The PID and `started_at` must stay the same across that disconnect and the count should have increased. A second `s31cc` during a PC session can be the relay. Only one heartbeat should run.

**Cleanup** · Clear **Auto**, wait for the saved policy message, then choose **Stop**. Remove the stopped file under **Files** if desired. Save any useful log lines first. The supervisor keeps its last 8 KiB of app output in RAM. The app writes no heartbeat files. A separate cold power-on test can be done with Auto still enabled after a clean shutdown.

**Host test scope** · The idle-fix package reader accepted the exact ZIP with Auto and Retry off. The unmodified app refused the host UID. A separate test simulated UID 61031 and a monotonic clock. The host supervisor test used socket pairs and a disposable copy with the expected UID set to the host user. It verified two beats, automatic startup after a supervisor restart, rejection of a duplicate launch and cleanup.

**First manual run on RC1** · The Python app reported five beats at ages 0, 10, 20, 30 and 40 seconds. PID 333, UID 61031, parent PID 298 and start time 7013 seconds stayed constant. This confirms the app ran under the expected account. The next test confirmed that the heartbeat survived closing the PC launcher.

**Disconnect and memory sample** · USB showed one supervisor (298) and the same Python 3.14 process (333) running as UID 61031. The user saw continuing log output after reconnecting. With the launcher closed, the one-thread Python process reported 5,664 KiB resident (5.53 MiB), 6,804 KiB virtual and 6,948 KiB peak virtual size. The board reported 19 MiB available, 8 MiB free and no swap. RSS includes shared pages. A single reading cannot establish the memory cost of another app.

**First unattended Python start** · The owner confirmed that the heartbeat ran after reboot with Auto configured on the N32R32. This establishes the reboot result. Compare the USB PID with the browser log on this boot to check continuity. A full power cycle remains a separate test.

### Monitor a Linux node with a XIAO ESP32-S3

The rack controller listens for two signs of life. The GPIO heartbeat tells you a Linux process is still running even when Wi-Fi drops. The UDP message adds CPU, memory and uptime. Both start automatically once installed. The serial console works without LEDs or a display.

**First board only.** Follow the [rack wiring checks](../../apps/s31-rack/README.md#before-installation) before enabling GPIO6 at every boot. The XIAO receives slot 1 on D0, not on its GPIO6. Give the XIAO the S31 address as slot 1's allowed sender. Use the XIAO's own address for the destination below. Let temporary test commands finish first.

From the checkout root in PowerShell with the SSH key already verified, run the following.

```powershell
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$Board = Read-Host 'S31 IPv4'
$S3 = Read-Host 'XIAO IPv4'
& $py .\apps\s31-rack\deploy.py $Board install --s3 $S3 --slot 1
```

Check `node 1` on the XIAO. Both ages should refresh and the node should become HEALTHY under normal load. Close PowerShell and check again. Then follow the [reboot test and removal steps](../../apps/s31-rack/README.md#verify-and-operate). On the first N32R32 the persistent monitor returned to HEALTHY after a Linux reboot without restarting either sender from the PC. The [hardware results](../../apps/s31-rack/README.md#first-hardware-results) show how to distinguish monitor overhead from whole-board CPU usage.

**Unexpected heartbeats on unused inputs.** In the first bench run two unconnected inputs tracked the connected node. With INPUT_PULLDOWN on the monitor, all three unused slots showed zero accepted and zero rejected edges at 799 seconds of uptime. No LED is required to see those counters.

### Try a Wi-Fi command from your PC

Start with a working rack monitor and a trusted LAN. Leave the heartbeat wire alone. Your PC can play the part of the future two-button display. The S31 runs a native service with the existing rack monitor. You can keep the Control Center browser closed.

In the same shell that already connects to this S31 over SSH, run these commands at the checkout root. Setup briefly interrupts monitoring and saves the new build for the next boot. It does not reboot the board.

```powershell
$Cmd = '.\apps\s31-rack\command.py'
& $py $Cmd $Board setup
& $py $Cmd $Board ping
& $py $Cmd $Board status
& $py $Cmd $Board apps
```

**What to look for.** Setup prints the slot number and available commands. Expect `pong`, then uptime and memory. If `cc` is true, `apps` should list Control Center scripts. An empty list is fine. With `cc` false, check `pidof s31cc` on the board. The other three read commands still work. Confirm that the XIAO sees fresh heartbeat and telemetry again.

The first setup is read-only. Keep the key in your home folder private. The messages are authenticated and travel in plain text. Use the [WSL instructions, troubleshooting and optional app permissions](../../apps/s31-rack/README.md#optional-wi-fi-commands) for more. To go back to monitoring alone, use `& $py $Cmd $Board disable`. This command uses SSH.

### First OLED display

Start with the hardware inventory below, then use the [OLED wiring and first connection steps](../../apps/s31-oled/README.md#first-connection-or-after-a-reboot). The test board had no I²C adapter until the temporary overlay was applied. The overlay defaults of 35 and 36 still show in the defaults column after remapping. Look for current SCL 5 and SDA 4 in `esp32-overlay describe i2c0`. A kernel consumer on both lines is expected once the overlay owns them.

After the known display answers at 3c, run the [status monitor](../../apps/s31-oled/). The first 16 rows are yellow on our panel. The next 48 are cyan. If the full frame takes several seconds, check whether the code is starting a new shell command for every small write. Keeping one Python process and one device handle brought the striped frame test down to about 0.3 seconds per frame.

**Reading your first run from WSL.** From the checkout root, follow the [WSL instructions](../../apps/s31-oled/README.md#run-with-the-display-already-working). Python runs on the S31. Expect the first line to show `writes=36 data=1024 bytes`. Later lines should usually be smaller because unchanged areas stay on the screen. The first board run completed 15 updates with no reported timeouts. After the last pause, the program sends display-off and returns to the shell.

**Optional speed test.** After the normal monitor exits, use the [WSL comparison](../../apps/s31-oled/README.md#compare-100-and-400-khz) on the dedicated OLED bus. It replays fixed values so each clock speed gets the same pixels. A successful run prints four timing summaries and confirms restoration of 100 kHz. Leave the overlay at 100 kHz for daily use while the faster setting is under evaluation.

### Check the live hardware inventory

After the application test, open **Hardware → Refresh → Export report**. Save the `s31-hardware-*.json` file on the PC. You can also collect the same inventory over SSH from the checkout root if the Control Center build fails. This standalone command requires no installed supervisor.

**Windows PowerShell · standalone discovery**

```powershell
Set-Location .\apps\s31-control
$Board = Read-Host "Current S31 IPv4 address"
& "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe" .\discovery.py $Board
```

The standalone command writes a timestamped JSON file in the current PC folder. Both methods read Linux metadata without opening peripheral devices, driving pins, sampling ADC values or scanning bus addresses. Check `system.model`, `system.kernel`, `system.console` and `complete`. A true completion flag means the script reached its last line. Review `interfaces` and `raw` for the evidence behind each observation.

| Observation | Interpretation |
|---|---|
| Device node found | Linux exposes a device path. Check ownership, driver binding and physical routing before use. |
| Linux class found | A controller appears in sysfs. A matching userspace device may still be absent. |
| Disabled in tree | The matching device-tree nodes found by the script are marked disabled. Check the running configuration before planning a change. |
| Device tree only | A hardware declaration was found. The script did not find the corresponding Linux interface. |
| No matching path | Check kernel options, path naming and access permissions. The result alone cannot establish whether the silicon supports the feature. |

**Source clues to compare with the live export.** The saved `test32` Linux tree at `8b172cef` predates the final split-storage layout. In `arch/riscv/boot/dts/espressif/`, the Waveshare board inherits the generic, WROOM-3 and SoC definitions. The snapshot shows both general-purpose I²C controllers, GPSPI2 and GPSPI3, UART1–3, both LEDC blocks, the ADC and both general-purpose timers disabled. The enabled `ana_i2c` regulator serves internal analog functions. UART0, USB Serial/JTAG and the system timer are enabled.

The saved pin controller reserves GPIO 26–32 for flash, 33–34 for USB Serial/JTAG and 58–59 for UART0. Preserve both recovery consoles. Compare the report’s reserved ranges with the exact RC1 device tree, board schematic and current line owners before considering any pin test. A missing reservation does not establish that a pin is free. The interrupt table alone cannot confirm GPIO edge events.


### Reproduce the Wi-Fi state comparison

Run from Windows with the board connected. Stop the previous benchmark server first.

```powershell
Set-Location "$HOME\Downloads"
$Board = Read-Host "Current S31 IPv4 address"
python .\s31-state.py $Board
```

Run the two printed commands **on local serial only**. This experiment temporarily disconnects the board and brings the interface down. It attempts to reconnect without changing saved credentials. Leave other workloads and board position unchanged. It does not change the current transmit rate. The preceding IRQ script ended at 6 Mbps.

Each phase has a 15-second quiet sample followed by a separate fixed workload of two concurrent SHA-256 jobs. Lower job time is better. The two jobs share a cached input. Their time includes shell and system overhead. They are a practical comparison of available processing capacity.

### Results from the first state test

On 2026-12-27 the board reported power save **off**. With almost no payload traffic, connecting to this AP coincided with a large and reversible slowdown in the same two-job workload. The three-decimal interface readings were 0.002–0.003 Mbps RX when connected and 0.000 Mbps TX in all four phases. Counts below come from the quiet intervals. The separate workload ran immediately after each interval.

| Phase | Station state | Quiet seconds | CPU work seconds | CPU0 / CPU1 busy | MAC IRQ/s | All intr/s | Switches/s |
|---|---|---:|---:|---:|---:|---:|---:|
| Link1 | Associated | 15.76 | 3.28 | 49.7% / 26.1% | 193.3 | 206.2 | 305.1 |
| Detached | Disconnected, interface up | 15.49 | 1.90 | 8.9% / 3.3% | 26.4 | 37.4 | 62.1 |
| Down | wlan0 administratively down | 15.43 | 1.79 | 2.5% / 2.8% | 0.0 | 2.3 | 13.0 |
| Link2 | Reassociated | 15.57 | 3.46 | 49.2% / 26.9% | 180.5 | 193.3 | 283.0 |

| Quiet phase | CPU0 / CPU1 hardware IRQ time | Wi-Fi power IRQ/s | CPU0 / CPU1 SCHED softirq/s | CPU0 / CPU1 NET_RX softirq/s |
|---|---:|---:|---:|---:|
| Link1 | 31.6% / 17.1% | 7.0 | 98.1 / 86.4 | 0 / 3.0 |
| Detached | 4.0% / 1.3% | 0 | 9.2 / 7.7 | 0 / 4.5 |
| Down | 1.2% / 1.0% | 0 | 4.7 / 4.1 | 0 / 0 |
| Link2 | 30.2% / 17.7% | 6.2 | 97.4 / 95.7 | 0 / 3.7 |

- **Connected average** — 3.37 s for the workload, 38.0% mean quiet CPU utilization across both cores and 186.9 MAC IRQ/s. Both radio sources ran on CPU0. The workload took 1.88 times as long as with the interface down.
- **Detached** — 6.1% mean quiet utilization. Disconnecting saved 1.47 s of the 1.58 s connected-to-down difference, or roughly 93%. Bringing the interface down saved only a further 0.11 s in this run. There is only one sample in each of these two states.
- **Interpretation** — CPU accounting alone cannot explain the wall-clock difference. Association-related activity is the first place to investigate. These measurements cannot identify a specific handler, power policy, beacon behavior, AP traffic pattern or firmware bug. No conclusion yet about other boards or networks. The workload timing does not by itself measure CPU occupancy.

**Recovery issue found in the original helper** — Local reason 3 (`DEAUTH_LEAVING`) was intentional. The board rejoined the AP and showed the same IPv4 address. The final routing table contained only the local subnet. A default route had been observed earlier in the session, but the original script did not capture routes immediately before the test. The time and cause of removal remain unknown. Reassociation alone is insufficient to confirm routed connectivity.

On serial, check `ip route` and `ping -c 3 1.1.1.1`. If the default is absent, restore it through the normal network service or temporarily run `ip route add default via GATEWAY_IP dev wlan0` using the gateway previously verified for this WLAN. Replace the placeholder with the real address. Avoid replacing a valid route. Confirm the new table and test again.

The revised `s31-state.py` records the pre-test network state and tries to restore a missing simple default route only when the original gateway was unambiguous and both the AP and IPv4 address still match. It leaves an existing default untouched. This behavior was tested with simulated interfaces. It has not been tested on the S31. Download the new client from the revised server before repeating this experiment.

If the script is interrupted, check `ip link`, then run the following on serial as needed.

```sh
ip link set wlan0 up
wpa_cli -i wlan0 reconnect
sleep 5
wpa_cli -i wlan0 status
ip -4 addr show wlan0
ip route
```

If the supplicant is missing or the address does not return, follow section 3. Check the current IP before running the next PC server.

### If connectivity disappears while a route is present

**2026-12-27, after the state comparison and before the power-save test.** The operator saw the route in place but reported loss of Wi-Fi connectivity. Rebooting restored service. No live station, neighbor or driver snapshot was captured during the failure. The earlier missing default route and this later outage were observed at different times. The cause remains open.

If this recurs, use serial to collect the following before rebooting, restarting networking or changing any settings. If a benchmark is still running, note the phase where the failure occurred. Avoid injecting extra traffic into a healthy timing sample.

```sh
cat /proc/uptime
iw dev wlan0 link
wpa_cli -i wlan0 status | grep -E '^(wpa_state|ip_address)='
iw dev wlan0 get power_save
ip -4 addr show wlan0
ip route
ip neigh show dev wlan0
iw dev wlan0 station dump
dmesg | grep -Ei 'wlan0|softmac|TX BA|retirement|restart|timeout|deauth' | tail -40
```

Once the timing test has ended, try `ping -c 3 1.1.1.1` and then recheck `ip neigh show dev wlan0`. Compare station retry and failure counters before and after the probe. A route alone cannot confirm association, neighbor resolution or frame delivery. Redact identifying details before sharing logs.

### Power-save probe — unsupported on the tested image

**2026-12-27 result** — After reboot the downloaded client passed its checksum check. The initial `iw dev wlan0 set power_save on` probe returned `command failed: Not supported (-95)`. The final readback was `off`. No Off1, On1, On2 or Off2 workload ran. This rules out the standard runtime toggle on this build. It leaves both the potential performance benefit and the chip's capabilities unanswered. The outage above occurred before this probe.

**For retesting a changed build only**, run `python .\s31-ps.py $Board` in PowerShell using the same server procedure. Stop the old server first. On serial, run the two freshly printed commands. The test expects power save initially off. It probes support and checks readback before running Off1, On1, On2 and Off2 against the same AP. It uses the same quiet intervals and CPU workload. There is no deliberate disconnect or interface shutdown. Use serial in case the experimental driver loses the link.

A driver rejection or a setting that immediately reads back off is a useful result. Save the exact error and the final readback. Do not assume that `iw dev wlan0 get power_save` reporting off proves the driver can enable it. Even a positive readback needs confirmation from the counters and job times. Check for continued association and a usable route after the test. If interrupted, restore the starting state with `iw dev wlan0 set power_save off` and check `iw dev wlan0 get power_save`.

### Reproduce the local source check

In Linux mac80211, the power management setter can return `-EOPNOTSUPP` when the driver does not advertise `SUPPORTS_PS`. The pinned tree contains this guard at lines 3615–3616. Advertising support without implementing the necessary behavior would be unsafe for connectivity. Inspect receive filtering separately. Broad filter flags can be legitimate during scanning and the callback alone does not establish which frames the hardware forwards while associated.

```bash
(
  set -e
  cd ~/dev/esp32/s31/esp32-s31-p4-linux
  KDIR=out-s31-no-amsdu/build/linux-8b172cef95d42f954ff96d1ad4db2aeb6420fad8
  DRIVER="$KDIR/drivers/net/wireless/espressif/esp32s31_softmac.c"
  test -s "$DRIVER" || { echo "Check the build directory"; exit 1; }
  grep -n -A 22 'static int ieee80211_set_power_mgmt(' "$KDIR/net/mac80211/cfg.c" || true
  grep -nE 'SUPPORTS(_DYNAMIC)?_PS|CONF_(CHANGE_)?PS|PS_NULLFUNC_STACK|BEACON_FILTER|FIF_|[Pp]romisc|[Pp]ower_save' "$DRIVER" || echo "No matching driver flags"
  grep -n -A 30 'sm_filter(' "$DRIVER" || true
)
```

### What the patched source actually shows

The following line numbers are for the local six-patch tree. They can move in a different build.

| Location | What we learned |
|---|---|
| `net/mac80211/cfg.c:3612–3616` | The setter returns `-EOPNOTSUPP` for a non-station interface or missing `SUPPORTS_PS`. This board was in managed station mode. The S31 SoftMAC search found no power-save capability or configuration handler matching the search terms. The missing capability is the best-supported explanation for -95. |
| `esp32s31_softmac.c:1939–1948` | `sm_filter()` masks the requested flags to `FIF_ALLMULTI`, `FIF_BCN_PRBRESP_PROMISC` and `FIF_OTHER_BSS`, stores the result under a lock, then calls `sm_queue_filter_locked()`. An input of zero remains zero. Seeing all three names in the mask does not mean any are active. |
| `esp32s31_softmac.c:1949–1969` | Software scan start sets `scanning`, queues a filter update and flushes the work. Scan completion clears the state and queues another update. The comment explicitly retains selected AP beacons for connection monitoring. |
| `esp32s31_softmac.c:1426, 1432, 1915` | Other checks reference the filter flags. The isolated grep lines do not show the full conditions or what reaches the radio. |

**Decision** — Leave the capability flags and beacon handling alone. Setting `SUPPORTS_PS` by itself cannot implement station sleep and wake behavior. Dropping associated AP beacons could interfere with monitoring. An interrupt can cover several kinds of MAC work. Counting MAC interrupts alone cannot establish a frame type or a frame count.

### Receive path traced in the uploaded sources

Source snapshot `s31-rx-20261227-204343.tar.gz`, 24 files. All line numbers below refer to the six-patch tree before the experiment. `sm` below means `drivers/net/wireless/espressif/esp32s31_softmac.c`. Platform files are in `drivers/platform/`.

| Question | Finding |
|---|---|
| Does the driver try to filter in hardware? | Yes. `sm` lines 169–179 and 1633–1641 request native receiver-address filtering, RX error rejection, BSSID filtering and borrowed RX views on start. |
| When does it request the selected AP filter? | `sm_filter_io()` at 1903–1933 requires a running, associated, non-scanning station, a valid BSSID and neither `FIF_OTHER_BSS` nor `FIF_BCN_PRBRESP_PROMISC`. `FIF_ALLMULTI` alone does not disable this test. The worker submits coexistence state and a separate `S31_WIFI_SOFTMAC_BSSID_FILTER` command (operation 18). |
| Does the filter flag prove hardware state? | No. `esp32s31-radio-smode.c` at 4023–4091 submits the control via a shared buffer. The Wi-Fi wrapper passes no reply buffer. The driver's cached value is the field from the last successful command. We cannot see the firmware's register writes or exact pre-interrupt drop behavior in this archive. |
| What does Linux reject? | `sm_aux()`, around 1416–1439, discards unrelated unicast, group data from other transmitters when an AP is selected, and certain foreign beacons or probe responses. The selected AP's beacons and its group traffic can pass. These tests run after entry to the Linux callback and before the ring copy. They cannot prevent an IRQ already taken. |
| Does reception copy data? | At about 1502–1508, the producer retains its capture lock, releases the shared lock and copies into an skb via `s31_sm_rx_copy()`. Borrowed storage has a limited lifetime. The copy helper header and firmware were absent. Removing this copy would need a new ownership design. |
| How are the cores involved? | Radio hardware IRQs are routed to hart 0. `s31_radio_hardirq()` at 1614 in the smode file attempts the guarded direct ISR in `esp32s31-radio-rtos.c` at 1020. Unsafe contexts take a deferred path. The SoftMAC selects CPU1 for NAPI. `sm_schedule_rx_locked()` at 376 can submit an asynchronous cross-CPU call when scheduling is necessary. Existing work and a completion token limit duplicate calls. A function-call IPI count alone cannot isolate this path. |

**Most useful new lead** — `sm_auto_idle_poll` defaults to true. `sm_bss_changed()` at 2057–2059 feeds association and running state into `sm_set_idle_poll()` at 127–133. That calls `cpu_idle_poll_ctrl()` on transitions. Disconnect, stop and removal release the request. The comment mentions CPU0 interrupt wake behavior, so wake latency or reliability might depend on it.

In upstream Linux the idle polling request is shared across CPUs. It can keep the idle loop polling when a CPU would otherwise be able to sleep. The exact fork's `kernel/sched/idle.c` was outside the source archive. This control is distinct from 802.11 station power save. In particular it does not implement `iw ... set power_save on`. Polling is an idle-loop behavior, so it does not automatically explain slowdowns during two busy jobs. Test both quiet activity and actual job time.

### Experiment 0007 — isolate the CPU polling request

**Status** — The patched helper ran all four phases on the N32R32. On-board measurements are below. Preserve the six-patch image. The original policy stays enabled at boot. No changes to radio firmware, filter logic, IRQ affinity, TX rates, aggregation or credentials.

`s31-idle-poll.patch` is a project-level patch. It creates `0007-s31-idle-poll.patch` beside 0001–0006 and installs `/usr/bin/s31-poll-test` through the overlay. The driver's mutex serializes the runtime setting with link transitions. Repeated requests do not take extra references. The script compares both settings in a single boot.

**WSL** — Start on a branch containing the six earlier patches. Use a fresh output directory. Replace the download path with your local copy. The outer patch contains an embedded unified diff with space-only context lines. Preserve them as supplied.

```bash
(
  set -eo pipefail
  cd ~/dev/esp32/s31/esp32-s31-p4-linux
  export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
  P=/mnt/c/Users/YOUR_WINDOWS_USER/Downloads/s31-idle-poll.patch
  git apply --check --whitespace=nowarn "$P"
  git apply --whitespace=nowarn "$P"
  make TARGET=esp32s31 OUT_ROOT="$PWD/out-s31-poll" image 2>&1 | tee build-poll.log
)
```

If compilation stops after the patch applied, rerun only the build command with the clean PATH. Do not apply the patch twice. Verify the output before flashing the matching Waveshare image with the previously successful method.

```bash
KDIR=out-s31-poll/build/linux-8b172cef95d42f954ff96d1ad4db2aeb6420fad8
grep -nE 'cpu_idle_force_poll|cpu_idle_poll_ctrl' "$KDIR/kernel/sched/idle.c"
grep -n 'module_param_cb(auto_idle_poll' "$KDIR/drivers/net/wireless/espressif/esp32s31_softmac.c"
ls -l out-s31-poll/target/usr/bin/s31-poll-test
```

**S31 serial console** — Confirm association and routing first. Section 3 covers bringing up the interface after a full flash. Leave other activity quiet. Prefer a known reachable IPv4 target. The gateway in this lab ignored ping. The script also works without an argument if no reliable ICMP target exists, in which case it omits the delivery check.

```sh
wpa_cli -i wlan0 status
ip route
cat /sys/module/*/parameters/auto_idle_poll
cat /sys/module/*/parameters/idle_poll_active
s31-poll-test 1.1.1.1
```

Expect both settings to read `Y` when associated before testing. The four phases are Y1, N1, N2, Y2. Each uses a four-second settling period, a separate 15-second quiet sample, then the same two parallel SHA-256 jobs as the state test. Optional pings happen *after* the CPU timing. The script checks AP identity, polling state and rate settings at boundaries. The script attempts to restore Y on exit. It cannot recover a completely hung board. If the setting is stuck off, use the portable command below from serial. Reboot if unresponsive.

```sh
p=$(echo /sys/module/*/parameters/auto_idle_poll)
[ -w "$p" ] && echo Y > "$p"
```

| Observation | Meaning |
|---|---|
| `auto_idle_poll` / `idle_poll_active` | Requested test policy and this driver's own currently held reference. N does not guarantee a particular CPU sleep state. |
| `bssid_filter_last` / `bssid_filter_updates` | Last successful command value, cleared at stop, and successful commands including repeats. A change during a quiet window is worth investigating. |
| `last_filter_flags` | Raw masked mac80211 flags sampled at the filter worker. This is a snapshot. A zero mask can accompany a successful BSSID-enable command. |
| `rx_view_hits` | Borrowed receive views entering running SoftMAC before its software checks. This existing counter may include rejected frames and excludes non-view traffic. Do not subtract views from MAC interrupts to infer a dropped-frame count. |

To remove the two unmodified experiment files from a test checkout, use `git apply --reverse --check --whitespace=nowarn "$P"` followed by `git apply --reverse --whitespace=nowarn "$P"` from the repository root after setting P again. That does not change an already flashed board. Keep the earlier image for rollback.

### Polling results on the N32R32, 2026-12-27

**Keep `auto_idle_poll=Y` for now.** The board stayed associated through all four phase checks. The driver reported `Final policy Y, driver request Y`. The poll-off phases had lower reported quiet CPU use, yet both took longer to finish the same two-job workload. This weakens the hypothesis that forcing CPU idle polling explains the connected workload penalty. It also gives no evidence that N improves compute throughput on this setup.

The command was `s31-poll-test 1.1.1.1` with legacy mode Y and a 6 Mbps TX rate. Y means the driver requests CPU idle polling. N releases its request while staying associated. These settings are independent of 802.11 power saving. Each row combines **three separate time windows**. First the script sampled quiet counters, then it timed the parallel SHA-256 jobs, then it ran five pings. The quiet CPU percentages do not describe CPU use during the jobs.

| Phase | Quiet s | Work s | CPU0 busy | CPU1 busy | Ping replies | Mean RTT, ms |
|---|---:|---:|---:|---:|---:|---:|
| Y1 | 15.61 | 3.05 | 47.1% | 17.8% | 4/5 | 80.467 |
| N1 | 15.75 | 3.33 | 38.8% | 10.8% | 5/5 | 52.380 |
| N2 | 15.80 | 3.46 | 36.3% | 9.3% | 5/5 | 53.498 |
| Y2 | 15.65 | 3.21 | 44.7% | 25.7% | 5/5 | 50.166 |

| Phase | MAC IRQ/s | RX views/s | All IRQ/s | SCHED softirq/s | Switches/s | RX / TX B/s | Filter updates |
|---|---:|---:|---:|---:|---:|---:|---:|
| Y1 | 193.3 | 2.6 | 206.7 | 165.0 | 290.4 | 341 / 6 | 0 |
| N1 | 191.6 | 5.0 | 224.5 | 60.8 | 251.9 | 343 / 6 | 1 |
| N2 | 181.8 | 3.4 | 210.9 | 54.4 | 238.0 | 366 / 0 | 1 |
| Y2 | 184.0 | 3.8 | 196.2 | 194.6 | 272.0 | 357 / 0 | 1 |

| Mean across the two phases per policy | Y | N |
|---|---:|---:|
| Work, seconds | 3.130 | 3.395 |
| Quiet busy, both cores averaged | 33.8% | 23.8% |
| MAC IRQ/s | 188.65 | 186.70 |
| RX views/s | 3.2 | 4.2 |
| SCHED softirq/s | 179.8 | 57.6 |
| Total IRQ/s | 201.45 | 217.70 |

**Interpretation**

- N added 0.265 seconds to the mean job time, about **8.5% longer**. Quiet CPU use fell by about 10.0 percentage points. The SCHED softirq rate fell about 68%, while MAC IRQ rate differed by only about 1%. These are simple means from two trials per policy. No energy consumption or CPU utilization during the jobs was measured.
- MAC activity remained close to 190 interrupts/s. Few borrowed RX views reached the SoftMAC relative to the interrupt count. The counters observe different events. They do not identify what fired the interrupts or establish a dropped-frame count. In particular they do not show that Linux was processing 190 beacons/s.
- All four samples showed `bssid_filter_last=Y` and `last_filter_flags=0` at both boundaries. This is consistent with the selected AP filter being requested. A successful update can repeat the same command. The samples cannot exclude intermediate changes or verify hardware registers.
- Y had 9/10 replies and N had 10/10. One missed internet ping is too little evidence to rank reliability. The test only requires that the ping command succeed, which can include partial loss.
- The previous detached result of 1.90 s and interface-down result of 1.79 s came from a different run. Neither connected policy approached those times. Keep the six-patch recovery image and preserve the diagnostic switch for comparisons.

### Reproduce the access point comparison

Use the same image, board position, power source and forced 6 Mbps TX rate. Compare the original WLAN, a quiet **2.4 GHz phone hotspot** with the S31 as its only client, then the original WLAN again. Keep the hotspot awake. Use the board's normal Wi-Fi setup to switch, preserving the home credentials. Use serial and wait for the intended AP to associate each time. The tests need no server or internet connection. Omit the ping argument on **all three** runs for consistency.

```sh
wpa_cli -i wlan0 status | grep '^wpa_state='
iw dev wlan0 link | grep -E 'freq:|signal:|dtim period:|beacon int:'
s31-poll-test
```

Confirm `COMPLETED` and the expected AP locally. Record frequency, signal, DTIM and beacon interval when available. Use Y1 and Y2 as the primary comparison between networks and retain the N rows as controls. Confirm the home route after switching back.

### Home WLAN, phone hotspot and home WLAN again, 2026-12-27

**The same jobs finished about 30% sooner on the phone hotspot.** Even the slowest hotspot trial (2.29 s) beat the fastest home trial (2.77 s). The change appeared under both polling policies. Across the eight home phases the average time was 3.116 s. The four hotspot phases averaged 2.175 s. That is 0.941 s saved per pair of jobs. The earlier interface-down time of 1.79 s is a separate reference.

Each network used one no-ping run of `s31-poll-test` with legacy TX enabled at 6 Mbps. The helper restored Y/Y after every run. These are local compute tests. No internet connectivity or transfer speed was measured here.

| Run | MHz | Signal | DTIM | Beacon int. | Work Y, s | Work N, s | All work, s | Quiet MAC IRQ/s | Quiet views/s | Quiet RX B/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Home 1 | 2462 | −50 dBm | 1 | 100 | 3.235 | 3.265 | 3.250 | 189.45 | 4.48 | 408.5 |
| Phone | 2412 | −16 dBm | 2 | 100 | 2.185 | 2.165 | 2.175 | 34.15 | 6.40 | 0 |
| Home 2 | 2462 | −44 dBm | 1 | 100 | 2.960 | 3.005 | 2.983 | 178.80 | 5.18 | 431.0 |

Each phase has equal weight. Signal is the link reading before the run. The helper checks the BSSID within a run. The output does not identify whether both home runs used the same physical AP.

**What changed**

- Quiet MAC interrupts fell from 184.1/s at home to 34.2/s on the hotspot, down 81.5%. Quiet CPU busy time averaged across both cores fell from 29.7% to 16.4%. CPU0 showed the largest change. These quiet samples precede the jobs, so the measurements do not establish how much time those interrupts took during computation.
- Borrowed RX views rose from 4.83/s to 6.40/s on the hotspot, even though the interface reported 0 B/s received there. These counters observe different parts of the receive path. Neither a drop count nor the number of beacons follows from their ratio.
- Polling off reduced reported quiet busy time on every network. Home work averaged 3.098 s with Y and 3.135 s with N. On the phone it averaged 2.185 s with Y and 2.165 s with N. The earlier 8.5% slowdown did not repeat at that size. Keep the existing Y default while testing. Neither policy consistently wins on elapsed time.
- The second home run drifted from 3.15 to 2.77 s. Only one hotspot visit was tested. Channel, AP, signal strength, DTIM, background traffic and potentially other settings changed together. There is no basis yet to single out the router, channel, DTIM, interference, multicast or a driver fault.

**Phase log**

Work and quiet are seconds. CPU columns are percent busy during quiet. MAC, views, IRQ, SCHED and context switches are per second during quiet. RX and TX are bytes per second. Updates count successful BSSID filter commands during the sample. All phases reported Y → Y and flags 0 → 0 at the sample boundaries.

| Phase | Work | Quiet | CPU0 | CPU1 | MAC | Views | IRQ | SCHED | Ctxt | RX | TX | Updates |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Home 1 Y1 | 3.24 | 15.66 | 45.9 | 27.1 | 190.0 | 4.3 | 205.3 | 190.7 | 272.8 | 384 | 0 | 1 |
| Home 1 N1 | 3.18 | 15.80 | 37.0 | 10.1 | 184.6 | 4.7 | 216.0 | 56.2 | 241.8 | 431 | 0 | 0 |
| Home 1 N2 | 3.35 | 15.72 | 38.2 | 10.5 | 188.4 | 3.9 | 221.9 | 58.5 | 249.1 | 439 | 0 | 0 |
| Home 1 Y2 | 3.23 | 15.62 | 47.0 | 27.1 | 194.8 | 5.0 | 210.3 | 185.3 | 272.6 | 380 | 0 | 0 |
| Phone Y1 | 2.29 | 15.47 | 23.6 | 22.4 | 29.3 | 6.7 | 47.8 | 193.0 | 95.7 | 0 | 0 | 0 |
| Phone N1 | 2.12 | 15.60 | 12.1 | 7.5 | 36.5 | 6.4 | 63.3 | 28.6 | 107.7 | 0 | 0 | 0 |
| Phone N2 | 2.21 | 15.56 | 12.8 | 6.2 | 35.9 | 6.0 | 60.9 | 25.8 | 103.6 | 0 | 0 | 0 |
| Phone Y2 | 2.08 | 15.54 | 23.7 | 22.7 | 34.9 | 6.5 | 53.2 | 193.8 | 102.4 | 0 | 0 | 0 |
| Home 2 Y1 | 3.15 | 15.78 | 45.8 | 27.5 | 182.3 | 5.3 | 196.7 | 193.1 | 277.0 | 459 | 0 | 2 |
| Home 2 N1 | 3.11 | 15.75 | 36.1 | 11.2 | 170.9 | 6.3 | 203.5 | 59.2 | 240.5 | 467 | 0 | 2 |
| Home 2 N2 | 2.90 | 15.71 | 36.2 | 11.7 | 182.8 | 4.8 | 214.1 | 56.8 | 251.0 | 400 | 6 | 0 |
| Home 2 Y2 | 2.77 | 15.55 | 45.5 | 18.2 | 179.2 | 4.3 | 192.3 | 167.4 | 259.7 | 398 | 0 | 0 |

### Reproduce the interrupt measurements during the jobs

Keep the board fixed. Repeat home, phone, home on serial with the test below. Move the **phone** farther away so its signal is close to the home reading (roughly −45 to −50 dBm). Keep the hotspot on 2412 MHz for this first control if possible. Record the frequency and signal each time. Check locally that the same home BSSID is used on both visits. No AP configuration change is needed for this step.

The ready-made `s31-work.sh` has SHA-256 `58260b5164f90578852bdef3bdb8156b96c267bdc4b7bf89431a84b1c5432c57`. If you already copied it to `/tmp/s31-work.sh`, skip the preparation block. Otherwise, you can create it on the board without a network transfer.

**Prepare once on the S31.** The following creates a temporary copy from the 0007 helper. It preserves the settling and quiet wait, moves the two counter snapshots to just outside the job timer and adds per-core IRQ and softirq time. The installed helper stays intact. Host checks covered shell syntax, simulated phases, failure handling and known counter deltas. The board completed all 12 phases below.

```sh
sed -e '/^    snap > /d' \
    -e '/^    read -r t0 /i\    snap > "$tmp/a"' \
    -e '/^    read -r t1 /a\    snap > "$tmp/b"' \
    -e 's/| quiet /| sample /' \
    -e '/^        for(j=2;/i\        hard[$1]+=sign*$7; soft[$1]+=sign*$8' \
    -e '/^        printf "  per second/i\        printf "  IRQ CPU0/1 %.1f%% / %.1f%% | softirq CPU0/1 %.1f%% / %.1f%%\\n",100*hard["cpu0"]/total["cpu0"],100*hard["cpu1"]/total["cpu1"],100*soft["cpu0"]/total["cpu0"],100*soft["cpu1"]/total["cpu1"]' \
    "$(command -v s31-poll-test)" > /tmp/s31-work.sh &&
sh -n /tmp/s31-work.sh
```

**Run on each network** after confirming association. Recreate the temporary file after a reboot.

```sh
iw dev wlan0 link | grep -E 'freq:|signal:|dtim period:|beacon int:'
sh /tmp/s31-work.sh
```

Check for `sample` beside the work time and an `IRQ CPU0/1` line. The sample includes some counter read overhead, so expect it to be slightly longer than the jobs. If it still says `quiet` or lacks the new line, discard the result and check the installed script version. Keep the comparison within this new series. Check `ip route` on returning home.

### Workload results at similar signal strength, 2026-12-28

**The phone still finished the two jobs 0.865 s sooner.** At −44 dBm, the phone signal fell between the home readings of −40 and −47 dBm. The earlier −16 dBm signal was unnecessary for the hotspot advantage. The slowest phone phase (2.32 s) still beat the fastest home phase (2.91 s). This test does not establish how much signal strength matters in other conditions.

The 0007 image ran `sh /tmp/s31-work.sh` over serial, with legacy mode Y at 6 Mbps and no ping argument. Each run restored polling policy Y and driver request Y. The jobs used local data. No internet service, DHCP lease or throughput test was needed to time them.

| Visit | MHz | Signal | DTIM | Work (s) | MAC IRQ/s | CPU0 hard IRQ | CPU1 hard IRQ | Context switches/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Home 1 | 2462 | −40 dBm | 1 | 3.2125 | 165.8 | 33.7% | 24.5% | 248.5 |
| Phone | 2412 | −44 dBm | 2 | 2.2625 | 23.95 | 26.3% | 25.1% | 124.4 |
| Home 2 | 2462 | −47 dBm | 1 | 3.0425 | 144.83 | 32.0% | 24.9% | 232.4 |
| Both home visits | 2462 | — | 1 | 3.1275 | 155.31 | 32.8% | 24.7% | 240.5 |

The rows average the printed phase measurements with equal weight. Additional decimal places show the arithmetic. Job times were recorded to 0.01 s. Every visit reported a beacon interval of 100. Signal was sampled before each run. The two home BSSIDs were not printed.

**What the counters tell us**

- Elapsed time fell 27.7% on the phone. MAC IRQ rate fell 84.6% and context switches fell 48.3%. The home MAC rate was about 6.5 times the phone rate.
- CPU0 hard IRQ share fell 6.5 percentage points. CPU1 hard IRQ share rose about 0.4 points. Averaging both cores, hard IRQ share fell from 28.75% to 25.69%, while softirq share stayed near 4% (3.96% and 4.03%). The MAC counter is specific to radio source 120. CPU time is for all interrupt sources. Dividing total IRQ time by MAC events would give a misleading handler cost. The sample lasted 0.32–0.46 s longer than the jobs. Neither timing window isolates radio service time.
- The two home visits averaged 3.018 s with polling enabled and 3.238 s with it disabled. On the phone the corresponding times were 2.300 and 2.225 s. Keep the default Y for the next test. The phone advantage persisted under both settings.
- The phone showed 6.7 borrowed views/s versus 4.04 at home. Home interface RX averaged 336 B/s and phone RX rounded to zero. The views and interrupt counts do not identify the underlying traffic. No new filter patch is justified by this alone.
- Channel, access point, DTIM, local traffic and possibly the radio configuration still differ. The first and second home readings help establish that the pattern returned. This comparison cannot establish whether the cause is channel activity, AP behavior or a driver cost triggered by either.

**Phase log**

The CPU columns are percentages of each core's sampled time. Hard IRQ and softirq are included in busy time.

| Phase | Work s | Sample s | Busy 0 | Busy 1 | Hard IRQ 0 | Hard IRQ 1 | Softirq 0 | Softirq 1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Home 1 Y1 | 3.02 | 3.47 | 88.4 | 99.1 | 37.5 | 19.8 | 4.0 | 4.4 |
| Home 1 N1 | 3.32 | 3.77 | 86.0 | 98.4 | 31.5 | 25.8 | 3.7 | 5.4 |
| Home 1 N2 | 3.47 | 3.93 | 84.2 | 100.0 | 32.7 | 25.2 | 3.8 | 3.6 |
| Home 1 Y2 | 3.04 | 3.47 | 88.0 | 98.6 | 33.2 | 27.1 | 3.7 | 3.7 |
| Phone Y1 | 2.32 | 2.64 | 92.4 | 90.0 | 28.2 | 26.6 | 3.1 | 4.2 |
| Phone N1 | 2.17 | 2.56 | 95.7 | 92.9 | 23.3 | 28.3 | 4.0 | 4.3 |
| Phone N2 | 2.28 | 2.74 | 89.1 | 92.6 | 25.6 | 21.1 | 3.8 | 4.8 |
| Phone Y2 | 2.28 | 2.67 | 89.7 | 94.3 | 28.1 | 24.3 | 3.4 | 4.6 |
| Home 2 Y1 | 2.91 | 3.31 | 87.5 | 99.7 | 31.0 | 26.6 | 3.8 | 4.0 |
| Home 2 N1 | 2.93 | 3.33 | 87.4 | 97.0 | 28.8 | 27.0 | 3.4 | 4.2 |
| Home 2 N2 | 3.23 | 3.68 | 86.6 | 99.7 | 30.7 | 25.3 | 4.0 | 4.4 |
| Home 2 Y2 | 3.10 | 3.52 | 86.1 | 98.9 | 37.3 | 20.5 | 3.6 | 3.7 |

Event columns are per second. Updates are successful BSSID filter commands within the sample. All phases reported Y → Y, filter flags 0 → 0 and TX 0 B/s.

| Phase | MAC | Views | All IRQ | SCHED | Context switches | RX B/s | Updates |
|---|---:|---:|---:|---:|---:|---:|---:|
| Home 1 Y1 | 164.6 | 7.5 | 188.2 | 66.9 | 239.2 | 618 | 0 |
| Home 1 N1 | 159.2 | 6.9 | 197.9 | 59.4 | 236.1 | 866 | 0 |
| Home 1 N2 | 184.0 | 2.0 | 220.3 | 62.5 | 275.2 | 237 | 0 |
| Home 1 Y2 | 155.4 | 3.5 | 176.1 | 63.3 | 243.5 | 274 | 1 |
| Phone Y1 | 23.4 | 6.8 | 56.0 | 56.7 | 124.4 | 0 | 1 |
| Phone N1 | 20.3 | 7.0 | 50.7 | 56.1 | 118.9 | 0 | 0 |
| Phone N2 | 23.7 | 6.6 | 70.8 | 60.6 | 120.8 | 0 | 1 |
| Phone Y2 | 28.4 | 6.4 | 58.7 | 59.8 | 133.5 | 0 | 1 |
| Home 2 Y1 | 138.0 | 3.6 | 156.4 | 61.4 | 233.0 | 134 | 1 |
| Home 2 N1 | 125.0 | 3.3 | 156.2 | 60.6 | 216.2 | 154 | 1 |
| Home 2 N2 | 160.6 | 3.5 | 198.9 | 59.2 | 237.2 | 262 | 1 |
| Home 2 Y2 | 155.7 | 2.0 | 179.3 | 70.7 | 243.2 | 141 | 0 |

### Reproduce the channel test on one access point

Use an AP with manual 2.4 GHz channel selection. The phone is easiest if it supports this. Otherwise use a spare configurable AP or a spare Arduino-compatible Wi-Fi ESP32. Leave the Linux board, its build and the home router unchanged. The **two boards have different roles** in the optional ESP32 setup.

1. For the spare ESP32 option, open `S31ChannelAP.ino` in Arduino IDE. Replace the blank `kPassword` with a temporary 12–63 character ASCII password. Upload only to a spare board whose firmware you are willing to replace. The sketch creates an isolated Wi-Fi network for one client, with no internet uplink. The [Arduino-ESP32 SoftAP API](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/wifi.html#softap) accepts the channel as the third argument. Host C++ tests with simulated Wi-Fi and serial calls covered channel changes, password length and start/stop errors. The spare ESP32-S3 in this lab uses an external antenna. Attach it before starting the AP. The S31 connected and obtained an IP address with the antenna attached.
2. Leave the spare board's serial monitor open at 115200. It starts on A (channel 1). Use the Linux board's normal Wi-Fi setup to join `S31-Channel-Test`. Retain the home settings. Position the spare to give a similar signal, then leave both boards fixed. Stop any signal monitoring loop before timing.
3. Run the commands below on the **Linux S31**. Save the results. Send B (channel 11) on the **spare board** and repeat after the S31 rejoins. Then send A and repeat. Switching channels briefly disconnects the client. Confirm the intended AP locally and verify 2412 → 2462 → 2412 MHz. Abort a phase if association, channel or rate is wrong. Keep channel width and DTIM fixed if configurable. If the board has rebooted, regenerate the temporary helper first.

```sh
wpa_cli -i wlan0 status | grep '^wpa_state='
iw dev wlan0 link | grep -E 'freq:|signal:|dtim period:|beacon int:'
```

Once the station says `COMPLETED` on the expected frequency, run the same command each time.

```sh
sh /tmp/s31-work.sh
```

If both the MAC rate and elapsed time rise on channel 11 and fall again on channel 1, repeat the sequence to test whether the effect follows the channel. Nearby network activity is one possible explanation. If both channels stay fast, compare the spare AP and home AP on channel 11. If interrupt counts change without a similar timing change, profile radio service time and kernel workers before changing the driver. Restore the home Wi-Fi, check `ip route` and confirm the final policy and driver request are both Y.

### Troubleshooting a missing test SSID, 2026-12-28

The spare board printed `S31-Channel-Test` and `Requested channel 1`. The S31 user could not find it in a scan. That startup message follows success from both Wi-Fi setup calls. The sketch prints its requested channel variable. It has no independent measurement of the channel or beacon reception. The [SoftAP arguments](https://docs.espressif.com/projects/arduino-esp32/en/latest/libraries/wifi.html) request a visible SSID and one client.

1. Turn off the phone hotspot for this check. Open the phone's Wi-Fi list beside the S31. Look for `S31-Channel-Test` without joining so the single client slot stays available. Keep the AP powered and allow a few seconds after switching channels.
2. On the Linux S31, exit the configuration menu and use serial. Bring the interface up if needed. The [iw scan command](https://kernel.googlesource.com/pub/scm/linux/kernel/git/jberg/iw/+/refs/heads/master/scan.c) can probe a specific SSID and frequency directly. Keep any errors visible.

```sh
ip link set wlan0 up
iw dev wlan0 link
iw dev wlan0 scan freq 2412 ssid S31-Channel-Test | grep -F 'SSID: S31-Channel-Test'
```

3. If absent, send `B` on the spare board, wait a few seconds and refresh the phone list. On Linux, try channel 11. If still absent, scan all supported frequencies for the name.

```sh
iw dev wlan0 scan freq 2462 ssid S31-Channel-Test | grep -F 'SSID: S31-Channel-Test'
iw dev wlan0 scan ssid S31-Channel-Test | grep -F 'SSID: S31-Channel-Test'
```

- A busy error means the scan did not complete. Wait for any other scan to finish and repeat. If the build rejects the options, run `iw dev wlan0 scan | grep 'SSID:'` and save the error separately.
- A match in the raw scan alongside a missing menu entry warrants checking the menu refresh and supplicant scan results. Scan results can contain cached entries. Confirm actual frequency after joining with `iw dev wlan0 link`.
- If only the phone sees the network, check whether the S31 sees other APs and whether it remains associated with the home AP. If neither sees it, check the spare board model, antenna requirements, power and reset logs before changing the Linux image.
**Resolution** — The spare ESP32-S3 had no antenna attached. After attaching the external antenna, the user confirmed the Linux S31 was connected with an IP address. The missing antenna is the likely explanation for the earlier scan failure on this board. The IP value, measured frequency and signal strength were not recorded at this step.

Return the spare AP to A before timing. After each channel change, verify the SSID, frequency and WPA state on the S31. The isolated AP has no internet uplink. No public ping is needed.

```sh
wpa_cli -i wlan0 status | grep -E '^(ssid|freq|wpa_state|ip_address)='
iw dev wlan0 link | grep -E 'SSID:|freq:|signal:|dtim period:|beacon int:'
ip -4 addr show dev wlan0
```

Run `sh /tmp/s31-work.sh` only after confirming `S31-Channel-Test`, `COMPLETED` and the expected frequency. Keep both boards and the external antenna fixed across the three runs.

### If the helper says “Connect wlan0 before testing”

On 2026-12-28, the filtered link command printed nothing after a previously reported IP address. The helper reads the third field of the line beginning with `Connected to` in the raw `iw` output. It found no BSSID and exited before changing polling or collecting data. The earlier grep hides `Not connected.` and cannot explain why the link disappeared.

Keep the spare AP on one channel. Use `?` on its serial console to check the requested channel. On the Linux board, capture the state before restarting anything.

```sh
iw dev wlan0 link
ip link show wlan0
wpa_cli -i wlan0 status
wpa_cli -i wlan0 list_networks
dmesg | grep -iE 'wlan0|deauth|disassoc|softmac' | tail -20
```

If the interface is administratively down (no UP inside the angle brackets), run `ip link set wlan0 up`. If the supplicant responds and the saved test network exists, use `wpa_cli -i wlan0 select_network N` with its numeric ID in place of N. Selection disables other profiles in the running supplicant. Avoid saving that temporary selection. After testing, select the original network and restore any other previously enabled profiles. If the control socket is missing, check `ps | grep '[w]pa_supplicant'` and use the network startup instructions in section 3 if there is no running supplicant. Confirm the AP name, frequency and WPA state before restarting the test.

### ESP32-S3 channel comparison, 2026-12-28

**First A completed.** The S31 reported `S31-Channel-Test` at 2412 MHz (channel 1), −54 dBm, DTIM 1 and beacon interval 100. A full copy of the output confirmed the final line. The two messages describe a single run. The earlier failed link check produced no timing measurements.

| Visit | MHz | Work (s) | MAC IRQ/s | Context switches/s | Final policy / request |
|---|---:|---:|---:|---:|---|
| First A | 2412 | 2.115 | 17.05 | 98.1 | Y / Y |
| B | 2462 | 3.325 | 181.15 | 268.3 | Y / Y |
| Return A | 2412 | 2.1575 | 17.575 | 103.6 | Y / Y |

**First A phase log** — `sh /tmp/s31-work.sh`, legacy Y at 6 Mbps, no ping target. Elapsed times are seconds. CPU columns are percentages of the sample per core.

| Phase | Work | Sample | Busy 0 | Busy 1 | Hard IRQ 0 | Hard IRQ 1 | Softirq 0 | Softirq 1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Y1 | 2.07 | 2.39 | 96.2 | 92.4 | 26.8 | 28.4 | 2.9 | 3.8 |
| N1 | 2.08 | 2.48 | 97.6 | 88.4 | 25.6 | 26.6 | 3.7 | 4.6 |
| N2 | 2.17 | 2.54 | 94.0 | 96.0 | 24.1 | 24.9 | 4.0 | 4.3 |
| Y2 | 2.14 | 2.49 | 95.5 | 96.7 | 22.3 | 24.8 | 3.2 | 4.5 |

| Phase | MAC/s | Views/s | All IRQ/s | SCHED/s | Context switches/s |
|---|---:|---:|---:|---:|---:|
| Y1 | 17.1 | 5.0 | 38.4 | 50.5 | 93.5 |
| N1 | 12.9 | 5.2 | 45.1 | 55.9 | 88.1 |
| N2 | 14.9 | 5.5 | 44.4 | 51.5 | 95.5 |
| Y2 | 23.3 | 6.4 | 46.6 | 47.4 | 115.3 |

All four phases showed the BSSID command enabled at both boundaries, flags 0 → 0, zero updates and RX/TX 0/0 B/s. Mean work was 2.105 s with polling enabled and 2.125 s with it disabled. The difference of 0.020 s is small compared with the full 2.07–2.17 s range. Keep the original policy.

The first A mean was 32.4% shorter than the earlier home mean (3.1275 s), with 89.0% fewer MAC interrupts per second. Both reported DTIM 1 and beacon interval 100, so those settings alone do not explain the gap. The phone averaged 2.2625 s on channel 1. The devices and conditions differed across these runs.

**B phase log** — The same ESP32-S3 test AP was now at 2462 MHz (channel 11). The pre-run signal was −36 dBm. The SSID, DTIM 1, beacon interval 100, legacy 6 Mbps setting and workload were unchanged. All four phases completed and the driver restored Y/Y.

| Phase | Work | Sample | Busy 0 | Busy 1 | Hard IRQ 0 | Hard IRQ 1 | Softirq 0 | Softirq 1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Y1 | 3.23 | 3.71 | 87.7 | 99.5 | 35.1 | 26.8 | 3.4 | 3.5 |
| N1 | 3.37 | 3.85 | 86.1 | 98.4 | 33.0 | 26.1 | 3.6 | 3.4 |
| N2 | 3.40 | 3.88 | 88.5 | 99.0 | 33.5 | 25.3 | 3.4 | 3.9 |
| Y2 | 3.30 | 3.76 | 88.1 | 99.5 | 34.3 | 26.5 | 4.0 | 2.9 |

| Phase | MAC/s | Views/s | All IRQ/s | SCHED/s | Context switches/s |
|---|---:|---:|---:|---:|---:|
| Y1 | 187.3 | 1.6 | 200.5 | 64.6 | 265.1 |
| N1 | 185.5 | 2.1 | 217.4 | 64.6 | 262.3 |
| N2 | 169.1 | 2.1 | 200.3 | 54.4 | 272.7 |
| Y2 | 182.7 | 1.9 | 195.7 | 65.0 | 273.0 |

**What changed from A to B**

- Mean work rose from 2.115 to 3.325 s, an extra 1.210 s (57.2% longer). Even the fastest B phase (3.23 s) took over a second longer than the slowest A phase (2.17 s). Work on B averaged 3.265 s with polling on and 3.385 s with polling off.
- Mean MAC interrupt rate rose 10.62-fold, from 17.05 to 181.15/s. Context switches rose 2.73-fold, from 98.1 to 268.275/s. The share of time in hard IRQs on CPU0 rose from 24.7% to 34.0%. CPU1 averaged 26.2% on both channels. These CPU percentages cover all interrupt sources.
- Mean borrowed RX views fell from 5.525 to 1.925/s. Both runs reported RX/TX 0/0 B/s, BSSID command Y → Y, flags 0 → 0 and no filter updates throughout the sampled phases. The interface byte counters cannot measure all radio activity.
- The slower run happened on the spare AP with a signal reading 18 dB stronger. The S31 did not have to join the home AP to reproduce the slowdown. Nearby traffic on channel 11, channel-dependent radio behavior and changes over time are still possible. This does not prove congestion, a particular traffic source or a driver defect.

**Return A phase log** — The S31 rejoined `S31-Channel-Test` at 2412 MHz. Link signal was −39 dBm. The next station reading was −34 dBm with −39 dBm signal average and −38 dBm beacon average. DTIM remained 1, beacon interval 100, and the reported link rates were 6 Mbps in both directions. The same workload ran with forced legacy TX at 6 Mbps. The helper restored Y/Y.

| Phase | Work | Sample | Busy 0 | Busy 1 | Hard IRQ 0 | Hard IRQ 1 | Softirq 0 | Softirq 1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Y1 | 2.09 | 2.46 | 94.7 | 96.3 | 23.0 | 30.0 | 3.3 | 4.1 |
| N1 | 2.26 | 2.63 | 93.4 | 91.9 | 26.4 | 24.6 | 3.9 | 4.6 |
| N2 | 2.18 | 2.58 | 94.5 | 87.6 | 25.6 | 20.1 | 3.1 | 5.2 |
| Y2 | 2.10 | 2.40 | 97.0 | 94.1 | 23.8 | 24.8 | 3.4 | 4.2 |

| Phase | MAC/s | Views/s | All IRQ/s | SCHED/s | Context switches/s |
|---|---:|---:|---:|---:|---:|
| Y1 | 17.9 | 6.5 | 42.7 | 50.4 | 92.7 |
| N1 | 16.0 | 6.8 | 44.5 | 59.3 | 113.3 |
| N2 | 20.1 | 5.0 | 59.6 | 64.2 | 106.0 |
| Y2 | 16.3 | 7.5 | 43.3 | 47.9 | 102.5 |

All four phases reported BSSID command Y → Y, flags 0 → 0, zero updates and RX/TX 0/0 B/s. Mean work was 2.095 s with polling on and 2.220 s with polling off. The pre-run link byte totals were cumulative. They are consistent with zero interface traffic in the measured windows.

**What the full A → B → A sequence shows**

- The two channel 1 means were only 0.0425 s apart (2.0%). The fastest channel 11 phase took 3.23 s, compared with 2.26 s for the slowest channel 1 phase. The pattern held with polling on and off. These are repeated phases within three visits, including only one visit to channel 11.
- Averaging all eight channel 1 phases gives 2.13625 s, 17.3125 MAC interrupts/s and 100.8625 context switches/s. The four channel 11 phases averaged 3.325 s, 181.15 MAC interrupts/s and 268.275 context switches/s. That is **1.189 s extra per job pair (55.6% longer) and 10.46 times the MAC interrupt rate**. The additional decimal places show the arithmetic on reported values.
- CPU0 hardware IRQ time was 24.7% on each A visit and 34.0% on B. This includes all hardware interrupts. Counting MAC interrupts cannot tell us how much time the radio handler took. The share of CPU time spent in kernel workers and the amount of other radio traffic remain unmeasured.
- The return to channel 1 at −39 dBm largely removes the original 18 dB signal difference from the comparison with B at −36 dBm. Signal readings are snapshots. The slowdown followed the selected channel in this location. The home AP was not the associated AP during any of these runs. Other transmissions, radio behavior at that frequency and changes over time remain possible explanations. Do not infer that every channel 11 installation will run slowly.

### Optional follow-up — vary nearby traffic while holding channel 1 fixed

Keep the S31 connected to the ESP32-S3 at 2412 MHz. Keep the boards, antenna and TX policy fixed. Use a separate 2.4 GHz AP you control on the same channel, such as the phone hotspot if it still uses channel 1. Verify its actual channel on its own client. Use a different client for the traffic. Leave the second AP and client connected throughout all three runs. The S31 must stay on `S31-Channel-Test`.

1. With the second network quiet, run the checks below. This gives a baseline with its beacons present.
2. Start a sustained local file transfer on the second network between the client and another device on that network. Verify data is flowing, then keep it going throughout the next full run. A local transfer avoids mobile data use. The S31 should neither send nor receive the file.
3. Stop the transfer, keep the second AP and client connected, and repeat. Check channel, signal, workload time, MAC interrupts/s and context switches/s on each visit. Keep network scans out of the timed windows.

```sh
iw dev wlan0 link
iw dev wlan0 station dump | grep signal
```

After confirming the test SSID and 2412 MHz each time, run `sh /tmp/s31-work.sh`. If the extra traffic raises both job time and MAC interrupts and both recover afterward, unrelated same-channel traffic can reproduce the effect on channel 1. That would be a reason to instrument the radio interrupt and deferred processing paths. If the rates stay flat, check the second network's actual traffic and channel, then repeat the original channel comparison in a different location or at a quieter time. A negative result alone cannot establish a channel-specific firmware defect.

### Experiment 0008 — reduce overhead after a handled MAC interrupt

**Status, 2026-12-28.** The extra traffic test was deferred. The laptop is on the phone's 5 GHz hotspot with existing activity, so its transfers would not create the intended 2412 MHz load. The measured 1 → 11 → 1 performance difference is enough to justify an optimization experiment. Nearby traffic remains an unverified hypothesis. The first 0008 board run on channel 11 is recorded below.

**Candidate** — `s31-mac-fast.patch` adds an inner kernel patch and a new executable `s31-mac-test` to the board overlay. Apply it at the project root with 0001 through 0007 present. It touches `drivers/platform/esp32s31-radio-smode.c`. Leave the ESP32-S3 AP sketch and SoftMAC patches unchanged.

- In the original code, a successfully handled interrupt can take the queue lock inside `s31_radio_dispatch_irq_notify(false)` just to confirm the dispatcher is running. In that state the function returns true without waking it. The change checks the published dispatcher state without that lock only for a handled, non-shared MAC interrupt (hardware source 120) in the ready, running state. The check never follows a worker or wait-queue pointer.
- The interrupt still runs. Acknowledgment, masking, deferred callbacks and actual wake operations retain their original logic. No filtering or coalescing is added. Do not expect MAC events per second to drop. The goal is a smaller cost per handled event. The extra checks can also cost more than the lock. The experiment may produce no useful gain.
- The module switches `mac_irq_fast` and `mac_irq_stats` default to N. The new helper holds CPU idle polling at Y, enables timing for both paths and compares the shortcut in N → Y → Y → N order. It attempts to restore both switches to N on exit. Off means the original locked notification path in this instrumented kernel, not an identical binary to 0007.

**WSL build** — Use the same checkout that built 0007. Keep that working image for rollback. If the 0007 patch file is missing, first restore the existing polling changes from the branch or section 8. Use a fresh output folder so Buildroot picks up the new patch.

```bash
(
  set -eo pipefail
  cd ~/dev/esp32/s31/esp32-s31-p4-linux
  export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
  P=/mnt/c/Users/YOUR_WINDOWS_USER/Downloads/s31-mac-fast.patch
  REV=8b172cef95d42f954ff96d1ad4db2aeb6420fad8
  DIR=buildroot-external/board/esp32-s31/wifi-patches/linux/$REV
  test -s "$DIR/0007-s31-idle-poll.patch" || { echo "Missing 0007"; exit 1; }
  git apply --check --whitespace=nowarn "$P"
  git apply --whitespace=nowarn "$P"
  OUT="$PWD/out-s31-mac8-$(date +%Y%m%d-%H%M%S)"
  echo "Output directory $OUT"
  make TARGET=esp32s31 OUT_ROOT="$OUT" image 2>&1 | tee "$OUT.log"
  grep -n 's31_mac_skip_notify' "$OUT/build/linux-$REV/drivers/platform/esp32s31-radio-smode.c"
  test -x "$OUT/target/usr/bin/s31-mac-test"
)
```

The outer patch SHA-256 is `8f59e4aeddc86e923a424b1f007ca46f8512b8d80131fd15082d0ed79e028342`. If make fails after application, retry only the build with the same OUT directory and clean PATH. Do not apply the patch again. Use the existing flash workflow for the matching N32R32 Waveshare Zero image. Check for an actual build success before flashing.

**Board comparison** — Put the spare AP on B. Reconnect the S31 to `S31-Channel-Test` and confirm 2462 MHz. The helper requires legacy mode Y, rate 6, active polling Y and a local serial terminal. It never switches networks. No laptop traffic or internet is required. Keep the boards fixed.

```sh
iw dev wlan0 link
cat /sys/module/*/parameters/mac_irq_fast
cat /sys/module/*/parameters/mac_irq_stats
s31-mac-test
```

Each phase runs three pairs of concurrent SHA-256 jobs. Compare the N and Y means within the same 0008 boot. The new windows span three pairs each, so avoid treating the earlier 0007 sample as a direct control. Confirm the final line reads `Final fast=N stats=N`.

| Output | Interpretation |
|---|---|
| MAC entries/s | Non-shared source 120 entries attempting direct service per second. Similar rates make the comparison more useful. |
| direct, deferred, fast | Counts over the window. Fast should be zero in N and positive in Y. Deferred entries retain the original path. |
| call | Mean microseconds around the direct ISR call, including attempts which defer. Excludes later service of those deferred callbacks. |
| tail | Mean microseconds from return through the pending, masking and notification decision. This is the part targeted. |
| worker/s | Runs of the radio control worker for all causes. It does not count all firmware task executions. |
| views/s | Borrowed receive views reaching SoftMAC. These events need not correspond one-to-one to MAC entries. |

The time probes have overhead. Each duration is rounded down to 64 ns units and the helper uses unsigned 32-bit deltas. Counter reads are sequential. Use the readings for comparisons. A useful upper bound on CPU time recoverable from this tail alone is the original **tail microseconds × MAC entries per second / 10,000** as a percentage of one core. For example, a hypothetical 10 µs tail at 180/s is only 0.18% of one core. Treat work time and link stability as the deciding measurements. Keep the shortcut off if it has no repeatable benefit. If the call dominates, inspect firmware service time and worker wake sources next.

**Rollback and validation** — If a run aborts, check the two switches. Reboot to restore their defaults if needed. To remove the patch from an otherwise unchanged checkout, set P again and run `git apply --reverse --check --whitespace=nowarn "$P"` followed by `git apply --reverse --whitespace=nowarn "$P"`. For a binary rollback, reflash the known working image. Before adopting any setting, repeat under load and check handshake, DHCP, two-way transfers, reconnect and radio stop/start.

The outer patch and nested kernel patch applied and reversed against the staged 0007 files and uploaded pinned source without fuzz. A host C harness compared 65,536 combinations of simulated IRQ state for notification decisions, pending flags, masking and wake/queue behavior. A shell simulation exercised both paths, a counter wrap, a changed link, missing fast hits and a termination signal. Those simulations do not exercise concurrent teardown, hardware, real-time effects, target compilation or the full kernel.

### Experiment 0008 results on channel 11, 2026-12-28

**Decision — keep the shortcut off.** The lock shortcut reduced the measured time after the ISR call. The CPU workload showed no speedup. The helper confirmed `Final fast=N stats=N`. Leave both switches at their defaults outside the comparison. Keep the instrumented image for the channel 1 run.

The ESP32-S3 test AP was on 2462 MHz with the S31 at forced 6 Mbps and idle polling Y. Timing stayed enabled for both modes. N and Y here refer only to `mac_irq_fast`. All four phases reported zero deferrals and 0.0 radio control worker runs/s.

| Phase | Signal dBm | Job pairs (s) | Window s | MAC/s | Direct | Fast | Views/s | Call µs | Tail µs |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| N1 | −32 | 3.07, 3.08, 2.98 | 9.37 | 191.8 | 1797 | 0 | 2.9 | 457.55 | 36.52 |
| Y1 | −32 | 3.18, 2.97, 3.01 | 9.37 | 188.4 | 1765 | 1766 | 1.6 | 451.92 | 22.61 |
| Y2 | −32 | 2.96, 2.99, 3.21 | 9.36 | 183.0 | 1713 | 1706 | 1.5 | 458.79 | 23.44 |
| N2 | −33 | 3.01, 2.89, 2.99 | 9.12 | 185.9 | 1695 | 0 | 2.1 | 453.51 | 37.63 |

| Pooled result | Off (N) | On (Y) |
|---|---:|---:|
| Mean elapsed time per pair, six pairs per mode | 3.003 s | 3.053 s |
| Direct calls / sample seconds | 3492 / 18.49 | 3478 / 18.73 |
| MAC entries/s | 188.86 | 185.69 |
| Mean direct call | 455.59 µs | 455.30 µs |
| Mean tail | 37.06 µs | 23.02 µs |
| Direct call time as a share of one core | 8.60% | 8.45% |
| Tail time as a share of one core | 0.70% | 0.43% |

**Interpretation**

- The six raw job pair times in each mode give a 50 ms longer mean with the shortcut enabled (1.7%). N1 and N2 alone differed by 80 ms. This single run gives no convincing evidence of either an application gain or a regression.
- Call and tail averages weight each phase by its direct count. The tail fell by 14.04 µs per entry (37.9%). At the pooled rate of 6,970 entries over 37.22 s, that saves about 2.63 ms per second, or **0.26 percentage points of one core** at equal traffic. The measured difference of 0.27 points also reflects the slightly different entry rates.
- The direct call averaged 455.45 µs, equivalent to approximately 8.53% of one core across the four windows. The call includes the Linux checks and firmware callback inside `s31_linux_blob_run_direct_isr()`. It excludes other interrupt entry and exit costs, later task activity and the handler tail. The measurements do not establish which internal operation is expensive. There is little reason to optimize the deferred path or the counted control worker for this workload. Other radio tasks were not counted.
- **Counter caveat** — Y1 shows one more fast hit than direct entry, even though a fast hit requires a direct result. The helper samples `mac_direct` and `mac_fast_hits` in separate sysfs reads while IRQs continue. Different sample boundaries can produce such deltas. The Y2 shortfall of seven could also include ineligible direct calls. Treat coverage as approximate. No exact miss count can be inferred. A future driver can expose a single coherent snapshot before using exact per-call ratios.

**Next comparison with the same image** — Send A on the spare ESP32-S3. Wait for the Linux S31 to rejoin `S31-Channel-Test`. Verify 2412 MHz before running the helper again. Keep placement, rate and polling unchanged.

```sh
iw dev wlan0 link
iw dev wlan0 station dump | grep signal
```

Once connected on 2412 MHz, run `s31-mac-test`. Compare MAC entries/s and mean call time with these 0008 results, especially in the N phases. The earlier 0007 return to channel 1 did not measure direct call duration. If call time stays near 455 µs while entries fall sharply, prioritize investigating the frequency and sources of interrupts. If call time also falls sharply, separate wrapper time from firmware callback time. Do not mask interrupts or suppress required acknowledgments based on these counts alone.

### Before the 0008 channel 1 run · 2026-12-28

The S31 printed `wlan0: regulatory prevented using AP config, downgraded`. [Linux mac80211](https://gbmc.googlesource.com/linux/%2B/7e16ae558a87ac9099b6a93a43f19b42d809fd78/net/mac80211/mlme.c#948) logs this when the selected channel width or Wi-Fi operating mode differs from what the AP advertised after regulatory checks. The message gives no before/after values. A 40 to 20 MHz fallback is plausible given the earlier HT20 report. The line alone says nothing about WPA security, the forced 6 Mbps data rate or the cause of the MAC interrupt load. The earlier regulatory database warning is a clue only.

On the S31, record the effective width from the channel line and confirm the link before timing.

```sh
iw dev wlan0 info
iw dev wlan0 link
iw reg get
```

Proceed with `s31-mac-test` once connected to `S31-Channel-Test` at 2412 MHz. Capture the width at 2462 MHz on the next pass too. If the widths differ, the comparison changes two variables. Keep the regulatory settings unchanged during the comparison.

### Experiment 0008 results on channel 1, 2026-12-28

The helper confirmed 2412 MHz, forced 6 Mbps, polling Y and three pairs per phase. In every phase the deferred count was zero and the control worker rate was 0.0/s. The helper finished with `fast=N stats=N`. Channel widths and the current regulatory domain were absent from the pasted results.

| Phase | Signal dBm | Job pairs (s) | Window s | MAC/s | Direct | Fast | Views/s | Call µs | Tail µs |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| N1 | −27 | 1.98, 1.98, 1.92 | 6.06 | 17.2 | 104 | 0 | 6.1 | 462.44 | 42.98 |
| Y1 | −27 | 1.87, 1.99, 2.03 | 6.06 | 17.3 | 105 | 105 | 5.4 | 462.60 | 28.04 |
| Y2 | −26 | 2.13, 2.04, 2.04 | 6.39 | 20.3 | 130 | 130 | 6.6 | 476.70 | 30.58 |
| N2 | −27 | 2.00, 1.93, 2.01 | 6.13 | 19.1 | 117 | 0 | 7.0 | 460.57 | 42.40 |

| Channel 1 measure | Off (N) | On (Y) |
|---|---:|---:|
| Mean time per pair, six pairs per mode | 1.970 s | 2.017 s |
| Direct calls / sample seconds | 221 / 12.19 | 235 / 12.45 |
| MAC entries/s | 18.13 | 18.88 |
| Direct call | 461.45 µs | 470.40 µs |
| Tail | 42.67 µs | 29.45 µs |

The shortcut saved approximately 13.23 µs per entry (31%). At the pooled channel 1 rate this saves about 0.24 ms each second. The six-pair mean rose by 47 ms. The small samples do not establish a regression. Neither channel showed an application speedup. **Keep the shortcut disabled.**

### Comparing both channels on 0008

| All four phases per channel | 1 (2412 MHz) | 11 (2462 MHz) |
|---|---:|---:|
| Job time, average of 12 pairs | 1.993 s | 3.028 s |
| Direct entries / seconds | 456 / 24.64 | 6970 / 37.22 |
| MAC entries/s | 18.51 | 187.26 |
| Call per entry | 466.06 µs | 455.45 µs |
| Call plus tail as a share of one core | 0.93% | 9.09% |
| Approximate call plus tail CPU time per pair | 19 ms | 282 ms |
| Borrowed RX views/s | 6.28 | 2.02 |

The channel 11 run took **1.035 s longer per pair**. It had 10.12 times the MAC entry rate and slightly shorter individual calls. With the shortcut off alone the pattern persists (18.13 versus 188.86 entries/s). The borrowed view counter went in the opposite direction. Neither counter identifies the interrupt cause or counts every received frame.

Calculation uses total entries divided by total window time. Weight call and tail by direct counts, and views/s by window time. Divide accumulated call and tail time by 12 for the per-pair estimate. These windows include some work outside the timed jobs. The extra **263 ms of measured CPU time** and the additional **1.035 s of elapsed time** have different meanings on a two-core system. Subtracting them cannot isolate a missing amount of CPU time. The measured code excludes other interrupt handling, scheduling and later work. The channel comparison also leaves surrounding traffic, signal level and the effective channel widths uncontrolled. Keep the firmware and interrupt handling unchanged while measuring where the board spends time.

### CPU time per job pair

**Next test on image 0008.** Run on the S31 serial console while attached to the spare S3. No PC server or internet is needed. Copy the whole block below once to store the helper in RAM. If the terminal drops characters, slow the paste. Check for an OK checksum before running it.

```sh
cat > /tmp/s31-cpu-split.sh <<'END_S31_CPU'
#!/bin/sh
# Run with sh, on the S31 serial console. Read-only except for a temporary block.
set -eu
export LC_ALL=C
die() { echo "$*" >&2; exit 1; }
link() {
    iw dev wlan0 link | awk '
        /^Connected to / {b=$3}
        $1=="freq:" {f=int($2)}
        $1=="SSID:" {s=$2}
        END {if(b && s=="S31-Channel-Test" && (f==2412 || f==2462)) print b,f}'
}
expect() {
    set -- "$1" "$2" /sys/module/*/parameters/"$1"
    [ "$#" = 3 ] && [ -r "$3" ] && read -r v < "$3" && [ "$v" = "$2" ] ||
        die "Need $1=$2 on image 0008"
}
check() {
    [ -n "$base" ] && [ "$(link)" = "$base" ] || die 'Check the S31-Channel-Test link'
    expect mac_irq_fast N
    expect mac_irq_stats N
    expect auto_idle_poll Y
    expect idle_poll_active Y
    expect data_6m Y
    expect legacy_mbps 6
}
snap() {
    mac=
    while read -r irq c0 c1 ctl src rest; do
        case "$ctl/$src/$rest" in
            esp-intmtx/120/*esp32s31-radio*) mac="$c0 $c1"; break ;;
        esac
    done < /proc/interrupts
    [ -n "$mac" ] || die 'Missing S31 MAC source 120 in /proc/interrupts'
    read -r all < /proc/stat
    read -r proc < "/proc/$$/stat"
    read -r now rest < /proc/uptime
    echo "$all"
    echo "self ${proc##*) }"
    echo "sample $now $mac"
}
base=$(link)
check
iw dev wlan0 info | grep 'channel ' || :
iw dev wlan0 link | grep 'signal:' || :
block=$(mktemp /tmp/s31cpu.XXXXXX)
trap 'rm -f "$block" "$block.a" "$block.b"' 0
trap 'exit 130' HUP INT TERM
dd if=/dev/zero of="$block" bs=16384 count=128 2>/dev/null
work() { sha256sum "$block" "$block" >/dev/null; }
work
echo "S31 CPU split | ${base##* } MHz | 6 Mbps | polling Y | four pairs"
sleep 4
snap > "$block.a"
for n in 1 2 3 4; do
    work &
    job=$!
    work
    wait "$job"
done
snap > "$block.b"
check
awk '
NR==FNR {for(i=2;i<=NF;i++) a[$1,i]=$i; next}
{for(i=2;i<=NF;i++) d[$1,i]=$i-a[$1,i]}
END {
    t=d["sample",2]; mac=d["sample",3]+d["sample",4]
    # self replaces PID and (comm), so original fields 14..17 become 13..16.
    u=d["self",13]+d["self",15]; s=d["self",14]+d["self",16]
    if(t<=0 || mac<=0 || u+s<=0 || d["cpu",7]<0 || d["cpu",8]<0) {
        print "Discard sample. Check time, MAC and process counters."; exit 1
    }
    printf "Window %.2fs | %.3fs/pair incl overhead | MAC %.1f/s\n",t,t/4,mac/t
    printf "Ticks/pair across both CPUs | jobs+shell user %.1f sys %.1f\n",u/4,s/4
    printf "All tasks + interrupts, ticks/pair | user+nice %.1f sys %.1f IRQ %.1f softIRQ %.1f idle %.1f\n",
        (d["cpu",2]+d["cpu",3])/4,d["cpu",4]/4,d["cpu",7]/4,d["cpu",8]/4,d["cpu",5]/4
}' "$block.a" "$block.b"
END_S31_CPU
echo '1425e8bfa0614d1081696c6aea82ad8c3e4316d619dd1b76aab07b832a9a3903  /tmp/s31-cpu-split.sh' | sha256sum -c -
```

Start on channel 1. Send B on the S3 for channel 11, then A to return to channel 1. After each association settles, run this on the S31 and save the output. Keep the boards still. The script refuses unexpected link or patch settings and leaves all driver settings unchanged.

```sh
sh /tmp/s31-cpu-split.sh
```

Compare the three runs with one another. The timing window includes a little measurement overhead. Each run uses four pairs with the same 2 MiB block and two passes per job as the 0008 workload. This time both MAC switches stay off. The MAC count comes from hardware source 120 in `/proc/interrupts`. The script reports ticks per pair so it needs no assumption about the conversion to seconds.

- If CPU ticks for the jobs stay similar while elapsed time rises, check whether other system or interrupt work grows on channel 11. If idle time rises, check imbalance or waiting as well.
- If user ticks per pair rise substantially too, the same computation is using more accounted CPU time. Investigate memory contention, cache effects and accounting before changing the driver.
- The jobs plus shell are included in the system-wide counters. Never add the two rows together. These are broad accounting categories. They cannot attribute a particular interrupt to a particular frame.

The script uses [process CPU counters](https://man7.org/linux/man-pages/man5/proc_pid_stat.5.html) for the shell and its reaped children and [system-wide CPU counters](https://man7.org/linux/man-pages/man5/proc_stat.5.html) for both cores. Tested on a host with simulated link, patch settings and interrupts. The first hardware run completed on the N32R32.

#### First channel 1 baseline · 2026-12-28

The S31 reported 2412 MHz, **20 MHz width**, center 2412 MHz and −26 dBm. The earlier regulatory message did not report the AP’s original width. The observed 20 MHz setting alone cannot establish that the AP requested 40 MHz.

The helper ran four pairs in 8.47 s with 6 Mbps TX, polling Y and both 0008 MAC switches off. The reported mean including overhead was **2.117 s/pair**, with **19.6 MAC interrupts/s**.

| Scope | User ticks/pair | System | Hard IRQ | Soft IRQ | Idle |
|---|---:|---:|---:|---:|---:|
| Jobs and shell | 191.5 | 92.8 | — | — | — |
| Whole board, both cores (user includes nice) | 190.5 | 101.8 | 103.2 | 13.0 | 12.5 |

The displayed board categories sum to 421.0 ticks/pair, close to 423.5 expected at 100 ticks/s per core over the reported window. The two sets of counters use separate reads and can differ slightly, including the one-tick user discrepancy. Treat them as approximate. Hard IRQ represents 24.5% of the displayed board total. This covers all hardware interrupt sources. Compare the absolute tick counts per pair as well as percentages when elapsed time changes. The jobs and shell used 284.3 ticks/pair combined.

#### Channel 11 CPU sample · 2026-12-28

The S31 reported 2462 MHz, 20 MHz width, center 2462 MHz and −24 dBm. The test kept 6 Mbps TX, polling Y and both MAC switches off. The four pairs took 12.72 s. Both channels had the same observed width, so a difference in channel width cannot explain this comparison. The earlier regulatory message remains inconclusive.

| Measure | A1 · channel 1 | B · channel 11 | Change |
|---|---:|---:|---:|
| Elapsed seconds/pair including overhead | 2.117 | 3.180 | +50.2% |
| MAC interrupts/s | 19.6 | 185.7 | 9.47× |
| Jobs and shell, user ticks/pair | 191.5 | 213.8 | +22.3 |
| Jobs and shell, system ticks/pair | 92.8 | 124.2 | +31.4 |
| Jobs and shell combined | 284.3 | 338.0 | +18.9% |
| All CPUs, user + nice ticks/pair | 190.5 | 205.2 | +14.7 |
| All CPUs, system ticks/pair | 101.8 | 172.8 | +71.0 |
| All CPUs, hard IRQ ticks/pair | 103.2 | 182.2 | +79.0 |
| All CPUs, soft IRQ ticks/pair | 13.0 | 20.2 | +7.2 |
| All CPUs, idle ticks/pair | 12.5 | 38.2 | +25.7 |

**Interpretation.** The workload used 11.6% more reported user ticks, with a larger rise in system ticks. System time and hard interrupts showed the largest board-wide increases per pair. Longer windows also accumulate more interrupts. Dividing by the actual window length, hard IRQ time across both cores rose from 48.7 to 57.3 ticks/s, much less than the rise in MAC event frequency. The IRQ total includes every hardware source. No single cause is established.

**Accounting check.** The board columns sum to 618.6 ticks/pair versus an estimated 636 at 100 ticks/s per core. The process user count exceeds board user plus nice by 8.6 ticks/pair. Separate snapshots, accounting differences and omitted categories limit exact comparisons. Do not subtract these scopes to estimate other tasks or assign an exact fraction of the slowdown to the radio. Repeat on channel 1 before choosing a driver change.

#### Return to channel 1 · 2026-12-28

The S31 reported 2412 MHz, 20 MHz width, center 2412 MHz and −18 dBm. Each visit ran four job pairs, polling Y, forced 6 Mbps, both MAC switches off.

| Measure | A1 · ch 1 | B · ch 11 | A2 · ch 1 |
|---|---:|---:|---:|
| Window (s) | 8.47 | 12.72 | 8.43 |
| Seconds/pair reported | 2.117 | 3.180 | 2.108 |
| MAC interrupts/s | 19.6 | 185.7 | 13.9 |
| Jobs + shell user ticks/pair | 191.5 | 213.8 | 199.5 |
| Jobs + shell system ticks/pair | 92.8 | 124.2 | 86.5 |
| All cores user + nice ticks/pair | 190.5 | 205.2 | 197.8 |
| All cores system ticks/pair | 101.8 | 172.8 | 96.8 |
| All cores hard IRQ ticks/pair | 103.2 | 182.2 | 98.8 |
| All cores soft IRQ ticks/pair | 13.0 | 20.2 | 13.5 |
| All cores idle ticks/pair | 12.5 | 38.2 | 12.2 |

The two channel 1 job times differed by just 9 ms (0.4%). Compared with their average, channel 11 took 50.5% longer and saw about 11.1 times as many MAC interrupts/s. Jobs plus shell used 18.5% more measured CPU ticks per pair. The two measurements cover different quantities and cannot be subtracted to attribute lost time.

Accounting for the longer run, all-core hard IRQ ticks/s rose from 47.8 to 57.3, system ticks/s from 47.0 to 54.3, and idle ticks/s from 5.8 to 12.0. Soft IRQ ticks/s were close (6.3 and 6.4). Extra idle time could occur when one job finishes first. The totals do not identify which core was idle or establish why. Signal strength varied between visits. The results show a repeatable channel-associated difference in this setup, with the source of the MAC activity still open.

### Per-core comparison

Run the following **once on the S31 serial console**, starting on channel 1. It creates `/tmp/s31-cores.sh` from the original `/tmp/s31-cpu-split.sh`, keeps the original intact and runs the first sample. If the board has rebooted, restore the previous script first or use the standalone `s31-cores.sh` file. The kernel and radio settings are unchanged.

```sh
sed '
/^    read -r all /c\
    { read -r all; read -r x; read -r y; } < /proc/stat\
    echo "$x"; echo "$y"
/^    printf "Window/i\
    print "Ticks/pair  user+nice  sys  IRQ  softIRQ  idle  wait  MAC/s"\
    for(j=0;j<2;j++) {\
        k="cpu" j; if(!((k,2) in a)) exit 1\
        print k,(d[k,2]+d[k,3])/4,d[k,4]/4,d[k,7]/4,d[k,8]/4,d[k,5]/4,d[k,6]/4,d["sample",j+3]/t\
    }
' /tmp/s31-cpu-split.sh > /tmp/s31-cores.sh &&
sh -n /tmp/s31-cores.sh && sh /tmp/s31-cores.sh
```

Send B on the S3. After the S31 reconnects on 2462 MHz, run the following on the S31. Then send A on the S3, wait for 2412 MHz and run it again.

```sh
sh /tmp/s31-cores.sh
```

Keep board positions fixed and save all three outputs. Each CPU row reports all tasks on that core. The first six numbers are ticks per pair. The last is MAC interrupts/s on that CPU. Compare idle and IRQ time on each core, both per pair and divided by seconds per pair. These counters cannot identify which core ran each job or prove lock contention. The helper has passed host shell tests with simulated radio state and a known two-core sample. Board results follow.

#### Per-core results · 2026-12-28

All visits used image 0008, polling Y, forced 6 Mbps, 20 MHz channels, four job pairs and the isolated S3 AP. The script printed the prior CPU split heading and the new CPU0 and CPU1 rows.

| Visit | MHz | dBm | Window s | s/pair | Jobs user / sys | Board user+nice / sys / IRQ / softIRQ / idle |
|---|---:|---:|---:|---:|---|---|
| A1 | 2412 | −19 | 8.55 | 2.137 | 192.2 / 96.8 | 191.5 / 105.5 / 100.2 / 13.2 / 14.2 |
| B | 2462 | −25 | 12.56 | 3.140 | 209.5 / 127.8 | 203.0 / 171.0 / 180.2 / 20.2 / 37.8 |
| A2 | 2412 | −21 | 8.36 | 2.090 | 201.0 / 82.2 | 201.5 / 89.0 / 99.0 / 12.5 / 13.0 |

CPU columns are ticks per pair. MAC is events per second. I/O wait was zero throughout.

| Visit | Core | User + nice | System | Hard IRQ | Soft IRQ | Idle | MAC/s |
|---|---|---:|---:|---:|---:|---:|---:|
| A1 | CPU0 | 97 | 58.75 | 47.75 | 6 | 3.5 | 15.2047 |
| A1 | CPU1 | 94.25 | 46.75 | 52.75 | 7.25 | 10.75 | 0 |
| B | CPU0 | 53.75 | 82.25 | 116.25 | 10.25 | 36 | 185.111 |
| B | CPU1 | 149 | 88.75 | 63.75 | 10 | 2 | 0 |
| A2 | CPU0 | 101.25 | 50.25 | 47.25 | 5.75 | 3.5 | 14.8325 |
| A2 | CPU1 | 100.25 | 38.75 | 51.75 | 6.5 | 9.25 | 0 |

Channel 11 took 48.6% longer per pair than the pooled channel 1 baseline. Divide total measured ticks by total window seconds to compare CPU time rates. CPU0 user + nice went from 46.9 to 17.1 ticks/s, hard IRQ from 22.5 to 37.0 and idle from 1.7 to 11.5. CPU1 user + nice stayed near 46.0 to 47.5 ticks/s, while its idle rate fell from 4.7 to 0.6. CPU1 accounted for 73.5% of channel 11 user ticks. We originally suspected lost user time on CPU1. CPU0 shows the clear decline instead.

The channel 11 CPU0 row sums to 298.5 ticks/pair compared with roughly 314 expected at 100 ticks/s. Treat the rates as estimates. The rows include all tasks, and the data cannot establish individual job placement, migration or finish time. The measured MAC interrupts all ran on CPU0. The local source explicitly sets CPU0 affinity for owned radio IRQs in `s31_radio_apply_irq_priority()` and binds managed radio tasks to CPU0. Leave those assignments alone.

### Batching and CPU affinity

**Decision.** Try a workload change on the slower channel now. For applications where AP placement is under our control, channel 1 has also consistently worked better in this location. The comparison does not establish a universal preferred channel.

Use `s31-batch.sh` on the same image. Send B on the S3 and wait for 2462 MHz. The script checks the test SSID and the previously used settings. It uses a temporary 2 MiB file and changes no persistent setting. It runs the sequence forward and backward. Each trial processes the same 16 independent 2 MiB inputs, totaling 32 MiB. Printed elapsed times cover the entire trial.

| Mode | Change |
|---|---|
| pairs | Baseline, four rounds with two simultaneous workers each hashing two inputs. Wait after each round. |
| batch | Two workers each hash eight inputs. One final wait, fewer process launches. Linux chooses placement. |
| equal | Optional. Same batch with one worker on CPU0 and the other on CPU1. |
| split | Optional. CPU0 hashes four inputs and CPU1 hashes twelve. This is a candidate ratio inspired by the observed distribution. |

The optional modes run only if both [taskset](https://busybox.net/downloads/BusyBox.html) mask probes succeed. Only test child processes get an affinity mask. The two workers are the left and right columns. A positive left-minus-right gap means the left worker finished later. Only in equal and split does left mean CPU0. Gap measurements include shell wakeup and sampling delays. Compare elapsed time at similar MAC rates. Batching also reduces measurement overhead. Verify any small gain under a real application before adopting it. This experiment targets compute throughput with Wi-Fi connected. It does not change radio behavior or measure network throughput.

**Transfer over USB serial.** Download the script to Windows Downloads. In PowerShell run the following to copy the install and run commands. Paste once at the S31 shell prompt. Press Enter if necessary. The checksum must pass before the test starts.

```powershell
$body = (Get-Content -Raw "$HOME\Downloads\s31-batch.sh" -ErrorAction Stop).Replace("`r","").TrimEnd()
$hash = '48440c10e23a19f7c48e9d78c54f2c67aca164d8e69a3afb15077b661499ea30'
Set-Clipboard -Value "cat > /tmp/s31-batch.sh <<'S31END'`n$body`nS31END`necho '$hash  /tmp/s31-batch.sh' | sha256sum -c - && sh /tmp/s31-batch.sh`n"
```

Repeat manually with `sh /tmp/s31-batch.sh`. There is no need to restore CPU settings after the child processes exit. Host tests with simulated radio state and affinity commands checked both mode sequences and work counts under sh and bash. The board later verified the script checksum and ran all four modes.

#### Experiment 0009 results · 2026-12-28

This was a userspace experiment on kernel image 0008. The S31 stayed on 2462 MHz, 20 MHz width, center 2462 MHz, with an initial signal of −25 dBm. The script checked polling Y, 6 Mbps legacy TX and both MAC switches off. Both affinity probes succeeded.

| Order | Mode | Elapsed s | MAC/s | Sum of absolute finish gaps s | Left minus right s |
|---|---|---:|---:|---:|---:|
| 1 | pairs | 13.28 | 178.9 | 3.02 | +0.36 |
| 2 | batch | 11.06 | 184.8 | 2.78 | +2.78 |
| 3 | equal | 13.05 | 192.4 | 4.52 | +4.52 |
| 4 | split | 11.71 | 191.9 | 3.28 | −3.28 |
| 5 | split | 11.54 | 180.1 | 3.97 | −3.97 |
| 6 | equal | 13.03 | 199.8 | 4.65 | +4.65 |
| 7 | batch | 11.47 | 195.8 | 2.91 | −2.91 |
| 8 | pairs | 13.81 | 194.9 | 3.34 | +1.78 |

| Mode | Mean seconds per 32 MiB | Elapsed time saved vs pairs |
|---|---:|---:|
| Four pairs | 13.545 | baseline |
| Two unpinned batches | 11.265 | 16.8% |
| Pinned 8 + 8 | 13.040 | 3.7% |
| Pinned 4 + 12 | 11.625 | 14.2% |

**Use unpinned batching for now.** Both unpinned batch trials finished faster than any other trial, though their mean lead over 4 + 12 was only 0.360 s. Batching saved 2.280 seconds per 32 MiB on average. It changes process launches, wait points and measurement overhead together. This result concerns independent CPU jobs while connected to Wi-Fi. It says nothing about a gain in network throughput. No kernel change was made.

#### Intermediate splits

With eight inputs each, CPU0 finished 4.585 s later on average. With four on CPU0 and twelve on CPU1, CPU0 finished 3.625 s earlier. A straight line between these points crosses zero at 4 + 4 × 3.625 / (3.625 + 4.585) ≈ 5.77 inputs on CPU0. Test six on CPU0 and ten on CPU1 alongside two neighboring splits. Finishing together is a clue. Use total elapsed time to choose a winner.

Keep the S3 on B. Paste this on the S31 while the verified original script remains in /tmp. It creates a separate file and runs it.

```sh
sed '
s/pairs batch equal split split equal batch pairs/batch 6-10 5-11 7-9 7-9 5-11 6-10 batch/
s/^        split).*/        5-11|6-10|7-9) m=1; p=2; left=${mode%-*}; right=${mode#*-} ;;/
' /tmp/s31-batch.sh > /tmp/s31-balance.sh &&
sh -n /tmp/s31-balance.sh && sh /tmp/s31-balance.sh
```

The first and last trials should be unpinned batch controls. Each numbered label is the input count on CPU0 followed by CPU1. Compare the mean times at similar MAC rates. Keep unpinned batching if a more complex split shows no repeatable advantage. If the header only lists pairs and batch, the affinity probes failed. The edit passed sh and bash tests on a host with simulated link state, radio interrupts and affinity commands. The tests checked both argument counts and masks. Board results for these intermediate splits are pending.

### Earlier performance checkpoint

**Lab findings** — WPA2, DHCP, routed IPv4 and verified two-way transfers work on the N32R32 with the six Wi-Fi patches. Use **6 Mbps** as the recovery setting and **12 Mbps** for performance testing. Keep the MTU at **1500**. The CPU workload averaged 3.37 s while connected, 1.90 s detached and 1.79 s with wlan0 down. **Check the default route after reconnecting.** The running image rejected Wi-Fi power save with error -95. The station power-save capability appears absent. The driver also requests CPU idle polling on association. Keep `auto_idle_poll=Y` for now. At similar signal strength, the two jobs averaged **3.13 s at home and 2.26 s on the hotspot**. The MAC interrupt rate dropped by 84.6% on the hotspot. The S31 connected and obtained an IP address after the external antenna was attached to the spare ESP32-S3 AP. The first channel 1 run averaged **2.115 s and 17.05 MAC interrupts/s**. On channel 11 the same AP averaged **3.325 s and 181.15 MAC interrupts/s**. Returning to channel 1 restored **2.158 s and 17.58 MAC interrupts/s**. Use channel 1 as the local baseline. Experiment 0008 shortened the interrupt tail on both channels without improving job time. Channel 11 saw 10.12 times as many MAC entries per second and took 51.9% longer per pair. Keep both MAC switches off. The [CPU time comparison](#cpu-time-per-job-pair) measured 2.117 → 3.180 → 2.108 s/pair on channels 1 → 11 → 1. All used 20 MHz. On channel 11, CPU0 recorded 64% fewer user ticks per second while CPU1 stayed near baseline. [Unpinned batching](#batching-and-cpu-affinity) cut elapsed time by 16.8% versus four pairs on channel 11. [Intermediate splits](#intermediate-splits) are the last planned CPU experiment for now.

### Decisions and open work

- **2026-12-26 to 2026-12-27** — Captured the basic-rate handshake and data fixes, separated A-MPDU from A-MSDU, verified the hardware registration gate, and established the 6 and 12 Mbps reference points.
- **2026-12-27** — Added the load and interrupt measurements, corrected the initial sampling interpretation and recorded the generated kernel config. The Wi-Fi state comparison reproduced the connected slowdown after rejoining. Found a missing default route at the end and revised the recovery helper.
- **2026-12-27** — Connectivity failed despite a reported route. Reboot restored service. The subsequent power-save probe was rejected with -95. No timed comparison ran.
- **2026-12-27** — Reviewed the pinned mac80211 guard and `sm_filter()` callback. The flag mask alone cannot establish active receive settings. No code changes made.
- **2026-12-27** — Traced receive and IRQ handling in the uploaded source snapshot. Prepared reversible polling experiment 0007. Exact patch application, reversal and host simulations passed. The first board results follow in the next entry.
- **2026-12-27** — Completed Y/N/N/Y with the 6 Mbps policy. Quiet CPU use fell with N, but the jobs took longer. Keep Y. The MAC interrupt rate was nearly unchanged.
- **2026-12-27** — Completed home, hotspot, home. The jobs took 30.2% less time on the hotspot. Quiet MAC activity also dropped. The new test above moves the sample to the workload itself.
- **2026-12-28** — The hotspot advantage persisted at −44 dBm. The radio interrupt count changed far more than the share of CPU time in hardware interrupts. Keep polling enabled for the next comparison.
- **2026-12-28** — The spare ESP32 reported a channel 1 startup. The S31 scan initially missed the SSID.
- **2026-12-28** — Connected to the spare ESP32-S3 AP with an IP address after attaching its external antenna.
- **2026-12-28** — First workload attempt had no readable BSSID. No timing data. Cause open.
- **2026-12-28** — First A completed at 2412 MHz on the ESP32-S3. The helper restored Y/Y.
- **2026-12-28** — B completed at 2462 MHz. MAC interrupt rate rose 10.62-fold and elapsed time increased by 57.2%. The helper restored Y/Y.
- **2026-12-28** — Completed the ESP32-S3 channel sequence. Timing and MAC interrupt rate recovered on returning to channel 1. The cause remains open.
- **2026-12-28** — Deferred the laptop test and prepared the reversible MAC interrupt optimization with a timed comparison.
- **2026-12-28** — Ran 0008 on channel 11. The shortcut saved about 14 µs per MAC entry. The workload showed no improvement. Both switches returned to N.
- **2026-12-28** — Completed the channel 1 comparison on 0008. Both switches restored to N. Keep 0008 as a diagnostic. Defer a new kernel patch.
- **2026-12-28** — 0009B started. Close the CPU tuning series after this run. No additional split tests are planned.
- **2026-12-28** — Verified the N32R32 write, booted the previous filesystem under the new kernel, confirmed the persist mount and matched an 8 KiB upper-flash sample. The WSL size trial left 244 KiB of estimated space below the boundary when Python was excluded from the boot filesystem.
- **2026-12-28** — The only configured SSID was the test AP. The home WLAN appeared in scans and the board subsequently reconnected. No new driver change was reported.
- **2026-12-29** — WSL verified the split package with 244 KiB spare in core and 2,184 KiB spare in Python. Prepared a deployment helper with pinned inputs and tested rollback on simulated flash.
- **2026-12-29** — N32R32 split boot succeeded. Partition sizes matched. Python 3.14.6 launched. Wi-Fi reported DISCONNECTED on the first status check.
- **2026-12-29** — Home profile 0 was temporarily disabled. The supplicant accepted reconnect and still reported DISCONNECTED after 15 seconds.
- **2026-12-29** — Selecting profile 0 cleared the hold. WPA2 completed and the board reported an IPv4 lease. Repeated beacon loss events followed with no disconnect shown.
- **2026-12-29** — [REDACTED] reported successful routed connectivity, Wi-Fi after reboot and password SSH login from Windows on the split N32R32 build. Preserve this version as the working reference.
- **2026-12-29** — [REDACTED] confirmed that saving the firmware, committing, tagging and pushing RC1 worked.
- **2026-12-29** — The full blank check passed. JFFS2 retained the test marker after unmount and remount with 10.1 MiB available.
- **2026-12-29** — Automatic JFFS2 mount at /mnt confirmed. Python imported json and read the saved marker after reboot. Startup felt slow. The board had 21.1 MiB available before the Python test.
- **2026-12-29** — Verified password SSH upload, on-board checksum and remote Python watch mode on the N32R32. See “Run sensor.py on the S31” for measurements.
- **2026-12-29** — Added `OWNERS_MANUAL.md` and a native CPU and RAM monitor, `s31mon.c`. A host GCC build passed the five-sample run. A Linux loopback SSH test with a simulated storage mount verified upload, replacement, restoring execute permission with chmod and running the host binary.
- **2026-12-29** — [First native monitor run on the N32R32](#first-native-monitor-run-on-the-n32r32) passed over SSH. The default command printed five samples and returned to PowerShell.
- **2026-12-29** — Packaged S31 Telemetry 0.1 in `s31-dashboard.zip` for the N32R32. The owner’s manual covers deployment, one-viewer HTTP access and the JSON API. Host GCC, HTTP cache, JSON parsing, synthetic nl80211 attributes and SSH lifecycle checks passed with test paths and a Linux host binary. JavaScript controls were exercised in a simulated DOM. The standalone preview contains synthetic values. Live S31 deployment, browser rendering and sensor coverage remain pending.
- **2026-12-29** — First hardware export from S31 Telemetry 0.1, `s31-3495787.json`. The schema 1 snapshot from Linux 6.18.0 on the Waveshare N32R32 contained CPU, RAM, all three storage mounts, station, driver and process data. No temperature source was available. Uptime was 58m 15s and association time was 56m 11s.
  - The 5.469-second interval showed 41.0% total busy, 53.4% on CPU0 and 30.5% on CPU1. Hard IRQ and softirq accounted for 25.4 and 6.0 percentage points respectively. MAC events accounted for 218 of 236 interrupts/s. Counts alone cannot attribute time to one interrupt source.
  - Available memory was 21,828 KiB (21.3 MiB). Free space on /mnt was 10.08 MiB. Peak server RSS was 532 KiB, cumulative server CPU time was 2,270 ms and collection wall time was 308 ms. A single sample cannot establish the dashboard’s CPU share. The owner’s manual now includes a two-snapshot check.
  - Channel 11, −61 dBm, TX/RX PHY 12/77.4 Mbps, MTU 1500. EAPOL basic and legacy mode enabled, TX A-MSDU disabled. Station totals were 89 TX retries and zero TX failures. No new retries or failures in this interval. Beacon-loss events rose by two to 831. Interface drops were 329 RX and 11 TX, with zero interface errors. Neither count is a measured end-to-end packet loss rate.
- **2026-12-29** — [REDACTED] measured **0.10%** for the original dashboard process across both cores using two `/api/status` snapshots about 60 seconds apart. Browser refresh activity was not recorded. The figure excludes separate interrupt handling and does not measure Control Center.
- **2026-12-29** — Packaged `s31-control.zip`, the offline preview and `S31-TODO.md`. Host checks passed for app management, retry policies, file edits, HTTP access controls and simulated hardware reports. The emulated host executable was 40,048 bytes. Record the RV32 size separately.
- **Next** — Run the [Control Center check](#first-control-center-run), then [export the hardware inventory](#check-the-live-hardware-inventory). Keep the 12 Mbps profile and verify the clock before relying on calendar timestamps.
- **Before an upstream PR** — Rebuild from the committed files in fresh output, record the exact flash procedure and hashes, check cold boot and reconnect, test more than one AP and board, and distinguish the functional fixes from diagnostics and performance tradeoffs. No upstream acceptance is assumed.
- **Later** — Confirm the three other boards' memory variants before using them as cluster nodes. No multi-node performance claims yet.

### Append a new entry here

Copy this block for each later test. Update the checkpoint at the top when the evidence changes a decision. Keep superseded measurements with a note explaining why.

```text
Date and test
Question and one variable changed
Board and memory variant
Project commit, kernel revision, output folder, image checksum
Flash or reboot method, if applicable
AP band, channel and signal without identifying details
TX rate, MTU, aggregation flags and driver counters
Exact commands or helper filename and version
Verified bytes, elapsed times, retries, failures and CPU measurements
Observations
Interpretation and remaining uncertainty
Decision, rollback and next test
```

## 9. Sources and files

- [Buildroot configuration and overlays](https://buildroot.buildroot.org/downloads/manual/manual.html), [Dropbear server options](https://manpages.debian.org/bookworm/dropbear-bin/dropbear.8.en.html), [BusyBox mkpasswd source](https://sources.debian.org/src/busybox/1:1.37.0-6/loginutils/cryptpw.c/) and [upstream Makefile](https://github.com/GrieferPig/esp32-s31-p4-linux/blob/main/Makefile). Verify the versions in the local checkout.


The measurements and local revisions above come from the board console, WSL build output, Windows benchmark logs and patch contents from this session. Local results are scoped to that checkout.

- [Upstream project and source build quick start](https://github.com/GrieferPig/esp32-s31-p4-linux)
- [Pinned Linux driver source path](https://github.com/GrieferPig/linux-esp32-s31/blob/8b172cef95d42f954ff96d1ad4db2aeb6420fad8/drivers/net/wireless/espressif/esp32s31_softmac.c) — the local Buildroot patches apply on top.
- [ESP32-S31 interrupt source numbers](https://docs.rs/esp32s31/latest/esp32s31/enum.Interrupt.html) — look for `MODEM_WIFI_MAC` and `MODEM_WIFI_PWR`.
- [Linux proc filesystem](https://docs.kernel.org/filesystems/proc.html), [tickless idle](https://docs.kernel.org/timers/no_hz.html) and [CPU idle management](https://docs.kernel.org/admin-guide/pm/cpuidle.html).
- [Upstream Linux idle loop and polling control](https://codebrowser.dev/linux/linux/kernel/sched/idle.c.html) for comparison with the pinned fork.
- [Linux mac80211 power management source](https://codebrowser.dev/linux/linux/net/mac80211/cfg.c.html) and [mac80211 filter flags](https://docs.kernel.org/driver-api/80211/mac80211.html) for comparison with the local tree.
- [Linux wireless power-save commands](https://wireless.docs.kernel.org/en/latest/en/users/documentation/iw.html) and [driver requirements for dynamic power save](https://wireless.docs.kernel.org/en/latest/en/users/documentation/dynamic-power-save.html).
- [WPA supplicant control interface](https://w1.fi/wpa_supplicant/devel/ctrl_iface_page.html).
- [Waveshare ESP-IDF station example](https://github.com/waveshareteam/ESP32-S31-Zero/tree/main/examples/esp-idf/08_wifi_sta) and [annoyedmilk's S31 Linux project](https://github.com/annoyedmilk/esp32-s31-linux) were comparison points. The measurements in this guide use the patched GrieferPig build.
