# S31 rack monitor

On a Waveshare ESP32-S31-Zero N32R32 running RC1 Linux, send two independent signs of life to a XIAO ESP32-S3. One Linux process toggles GPIO6 every second. A second sends a small UDP report about every three seconds. The PC can disconnect after installation. No dashboard, Python runtime on the board, active browser, screen or LEDs are required.

## First hardware results

On 1 January 2027, slot 1 reached HEALTHY on a Waveshare N32R32 and recovered automatically after a Linux reboot with the XIAO still powered. At the pre-reboot check the receiver counted 495 accepted edges and 165 accepted packets, with zero rejected edges, dropped packets or sequence gaps.

| Linux process | Share of dual-core CPU over 61.74 seconds | Resident memory |
|---|---:|---:|
| Watcher | 0.097% | 20 KiB |
| Heartbeat | 0.081% | 20 KiB |
| Telemetry | 0.243% | 20 KiB |
| **Combined** | **0.421%** | **60 KiB** |

The RSS sum can count shared pages more than once. This sample covers the three processes. The XIAO displayed 36% CPU for the entire board. Cold power recovery, exact startup timing and a 24-hour run remain open. Check storage and pin routing separately on other boards.

## Before installation

1. Use the production XIAO firmware with UDP port 31331 bound. Set the slot's allowed peer to the **S31's IPv4 address**. Reserve both addresses in DHCP. The install command takes the **XIAO's address** as the destination. Use a trusted network. The packets are unauthenticated and contain no commands.
2. The four S3 inputs in rack order are D0/GPIO1, D1/GPIO2, D3/GPIO4 and D7/GPIO44. Each S31 uses its own GPIO6, wired to just its assigned input. The slot number in software selects the UDP record only. Use a common ground. The tested monitor used INPUT_PULLDOWN to keep unused inputs quiet.
3. Check `gpioinfo | grep -E 'line +6:'` and `esp32-overlay status` on the S31. Reserve GPIO6 exclusively for heartbeat. A one-second toggle starts automatically on every enabled boot. Do not connect an actuator, reset input, or another output to this pin.
4. The bench connection used 3.3 V logic and a series resistor. Keep both boards powered while directly connected. Disconnect the signal before removing either supply. For independent power switching use a suitable buffer, for example an NPN stage with a 10 kΩ base resistor from GPIO6, 100 kΩ base to emitter, grounded emitter and 10 kΩ collector pull-up to XIAO 3.3 V. The collector feeds the XIAO input. Verify transistor pinout and configure that input without the internal pull-down when using the external pull-up. Both edge directions work. Keep separate supply rails apart.
5. Let both timed bench runs end before installing. The installer checks for remaining temporary senders. Keep the USB console available for the first reboot.

References for board routing and the driver API are [Waveshare](https://docs.waveshare.com/ESP32-S31-Zero), [Seeed](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/) and [Linux GPIO v2](https://docs.kernel.org/userspace-api/gpio/chardev.html).

## Install from the checkout

Use the same shell where SSH already knows the verified board key. Run at the root of the [development checkout](../README.md#get-the-apps). The launcher uses Python 3.9+ and OpenSSH on your PC. It loads [s31-boot.py v4](../../scripts/helpers/s31-boot.py) from this checkout. Keep the two directories together.

### Windows PowerShell

```powershell
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$Board = Read-Host 'S31 IPv4'
$S3 = Read-Host 'XIAO receiver IPv4'
$Rack = '.\apps\s31-rack\deploy.py'
& $py $Rack $Board install --s3 $S3 --slot 1
```

### Linux or WSL

```bash
read -rp 'S31 IPv4: ' BOARD
read -rp 'XIAO receiver IPv4: ' S3
python3 apps/s31-rack/deploy.py "$BOARD" install --s3 "$S3" --slot 1
```

Choose the actual slot from 1 to 4. Repeat with a different board and slot for each verified node. Repeating install on the same version restarts both workers and lets you change the receiver or slot. A different or incomplete installation is refused. Inspect it first. Use its matching checkout to uninstall a previous version before upgrading.

The upload checks the ELF and its SHA-256, transfers it through SSH, verifies staged files on the board and starts the workers. It then saves the managed startup hook and syncs storage. It never reboots, formats storage or edits network or NTP settings. The expected final line starts with **Rack running and enabled**. A local process check cannot confirm remote delivery.

## Verify and operate

Use `node 1` and `stats` on the XIAO. Expect increasing edges, accepted packets, sequence numbers and fresh ages, followed by HEALTHY under normal load. Close the PC terminal and verify that the counters still advance. With the receiver online, these are the expected steady states after startup grace.

| Wired heartbeat | UDP report | Interpretation |
|---|---|---|
| Fresh | Fresh | HEALTHY, BUSY or DEGRADED, according to metrics |
| Fresh | Missing for 15 seconds | NETWORK_ISSUE. Inspect the sender, peer IP and Wi-Fi |
| No edge for 6 seconds | Fresh | MONITORING_ISSUE. Check the heartbeat worker, pin and wire |
| Stale | Stale | UNRESPONSIVE. Neither signal is current |

From the same PowerShell window run any one command as needed.

```powershell
& $py $Rack $Board status
& $py $Rack $Board measure
& $py $Rack $Board stop
& $py $Rack $Board start
& $py $Rack $Board restart
```

In WSL replace everything before the action with `python3 apps/s31-rack/deploy.py "$BOARD"`. On the S31 itself, use `/mnt/apps/s31-rack/s31-rack status` or substitute the other actions. Stop applies to this session. The next enabled boot starts monitoring again.

**Measure** waits 60 seconds, reads process ticks from /proc and estimates CPU share of the dual-core board at 100 USER_HZ. It also prints each process's resident memory and its sum. Shared pages can be counted multiple times. A zero CPU reading can be below the clock resolution. This estimate excludes costs charged elsewhere, including radio interrupts. The XIAO's cpu_pct is whole-board utilization. Compare both on a quiet board.

**First reboot.** After verifying live operation and when other work is saved, issue `sync` then `reboot` on the S31. Keep the XIAO powered. Without launching anything from the PC, check that heartbeat returns even if DHCP is slow, then verify the first new UDP session. On the S31 check the following.

```sh
cat /run/s31-rack.boot
/mnt/apps/s31-rack/s31-rack status
cat /run/s31-boot.status
pidof s31cc
pidof ntpd
date -u
```

The last four checks relate to optional pre-existing services. Time can take longer to sync than Wi-Fi. To review both boot options from the PC, run `python3 scripts/helpers/s31-boot.py "$BOARD" status` in WSL. Saved settings and apps require both /persist and /mnt to survive a reflash. A no-erase flash alone does not guarantee this. Check the image layout and back up both partitions first.

## Remove or recover

For permanent removal use the matching checkout.

```powershell
& $py $Rack $Board uninstall
```

This removes the rack hook and its three installed files, stops its workers and preserves managed Control Center and Wi-Fi startup. A standalone installation returns to disabled stock startup. NTP is left alone. If SSH fails, use the USB console to issue `/mnt/apps/s31-rack/s31-rack stop`. In an emergency `esp32-config nonint do_startup disable` followed by `sync` disables the **shared** user app on the next boot, including any Control Center and Wi-Fi retry hook. Restore the intended setup after inspection.

If deployment was interrupted, run status and inspect the two startup files under /persist and the app directory before rebooting. The first install stages the app in a private directory before renaming it into place. If interrupted, it can leave a hidden .rack-install.* folder under /mnt/apps. Only remove a remnant after confirming no setup is active. The boot settings are saved separately. Do not overwrite a custom startup program. For a failed first worker check the installer stops the watcher and leaves new boot settings unapplied. Use status to inspect the last exit codes. If installation was partial, preserve the affected directory for inspection before retrying.

## Implementation and diagnostics

- The persistent files are `s31-rack.bin`, `s31-rack` and `s31-rack.conf` in `/mnt/apps/s31-rack`. The config is one line containing receiver IPv4 and slot separated by a space. Runtime records and the latest boot receipt live under /run. There are no periodic writes to flash.
- S95userapp dispatches a known managed hook. If Control Center is present, the rack starts in parallel before its IPv4 wait. The alternative standalone hook needs no Control Center. An unknown startup script or configuration blocks installation. Use v4 of the boot helper for later Wi-Fi or Control Center changes.
- A small root watcher owns the singleton lock and can relaunch workers independently. GPIO is acquired before dropping privileges. Workers run as UID/GID 61031. The watcher checks every two seconds and waits roughly six more seconds after detecting an exit before retrying. It does not detect hangs or restart itself. Use status and restart if the watcher exits. The controller can still flag stale evidence.
- The worker records track process ID, starts, exits and last exit code. Codes 10–12 indicate GPIO open, busy or request failure. Codes 13–15 cover heartbeat setup, sleep and output. Codes 21–23 cover sender setup, socket replacement and sleep. Code 30 means fork failed. A signal exit is 128 plus signal number. The watcher stops only its own children.
- UDP v1 sends slot, 16-character session ID, sequence, uptime_s and optional CPU and memory fields. The first report omits CPU. Each sender launch generates a new session. If a send fails, the worker recreates its socket and continues sampling. There is no retry backlog. Only the receiver's accepted count confirms delivery.

## Build and test

The supplied static executable targets RV32IMAC ILP32. In this folder on Linux with Zig 0.14.1 and QEMU user mode installed, run the following as an ordinary user on a machine without /dev/gpiochip0. Tests use UDP loopback port 31331 and must run sequentially.

```bash
export ZIG="$(command -v zig)"
sh build.sh
sha256sum -c SHA256SUMS
python3 test.py
S31_LONG_TEST=1 python3 test_install.py
```

Alternatively set S31_CC to the RC1 cross compiler and unset ZIG for the build. This alternate compiler path has not been tested. The integration test uses the actual executable for a missing-GPIO check, then builds a separate copy with a simulated heartbeat in a temporary directory. It checks transfer, rejection of a corrupted upload, independent worker recovery, offline boot ordering, service controls and rollback. The optional long test exercises the measurement command. Emulated memory and CPU readings do not predict physical overhead.
