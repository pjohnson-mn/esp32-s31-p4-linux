# S31 rack monitor

On a Waveshare ESP32-S31-Zero N32R32 running RC1 Linux, send two independent signs of life to a XIAO ESP32-S3. One Linux process toggles GPIO6 every second. A second sends a small UDP report about every three seconds. The PC can disconnect after installation. No dashboard, Python runtime on the board, active browser, screen or LEDs are required.

For PC or future XIAO control see [Optional Wi-Fi commands](#optional-wi-fi-commands). The default install keeps the command port closed.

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

## Optional Wi-Fi commands

Add the [SC01 protocol](SC01.md) to an **already installed, working rack monitor**. This is an optional native service in the rack executable. You do not upload it as a Control Center script. The GPIO line stays one-way. The S3 can keep running its current firmware while you test from the PC.

**What changes.** Setup uses verified SSH to install the command-enabled build and a private `command.conf` in the existing rack directory. Setup and disable each restart monitoring briefly and start a new UDP session. The existing startup hook, NTP, Wi-Fi, app files and Control Center policies stay in place. No reboot or flash image is required. The hook will use the installed build on subsequent boots.

Use a trusted network and stable IPv4 addresses. The service binds to the specified S31 address on TCP 31332. It accepts only the configured XIAO and one PC source address. Both must authenticate. Messages are readable on the network. Do not expose this port publicly.

### First test from WSL

From the checkout root with BOARD already set, use the same environment that has your verified SSH host key.

```bash
CMD=apps/s31-rack/command.py
python3 apps/s31-rack/deploy.py "$BOARD" status
python3 "$CMD" "$BOARD" setup
python3 "$CMD" "$BOARD" ping
python3 "$CMD" "$BOARD" status
python3 "$CMD" "$BOARD" apps
```

### First test from PowerShell

With $py and $Board set as above, run these instead.

```powershell
$Cmd = '.\apps\s31-rack\command.py'
& $py .\apps\s31-rack\deploy.py $Board status
& $py $Cmd $Board setup
& $py $Cmd $Board ping
& $py $Cmd $Board status
& $py $Cmd $Board apps
```

Setup defaults to **read-only**. It calls `caps` over TCP and prints the result. Check the slot number. Expect `ping`, `caps` and `status` even with Control Center offline. With `cc=true` expect `apps` too. Verify `pong`, uptime and RAM, then confirm that listed scripts have `control=false`. An empty array is valid. Check that the XIAO returns to HEALTHY after setup. The PC can disconnect.

### Permit one app

Only do this when ready to control a known script. This example assumes `heartbeat.py` appears in `apps`. That example Python script is separate from the native GPIO heartbeat. Use a stopped, expendable test app and check its state after each change.

```bash
python3 "$CMD" "$BOARD" setup --allow-app heartbeat.py
python3 "$CMD" "$BOARD" apps
python3 "$CMD" "$BOARD" start heartbeat.py --confirm heartbeat.py
python3 "$CMD" "$BOARD" apps
```

Substitute `restart` or `stop` when appropriate. In PowerShell use `& $py $Cmd $Board` followed by the same arguments. The CLI requires the exact filename twice for a write. `accepted=true` means Control Center acknowledged the request. Verify the resulting state separately. If a response is lost, check `apps` before considering another action.

Repeat `--allow-app` for up to 16 filenames. Each setup **replaces** the full list. Review scripts before granting access. Authorization follows the name even if the file changes. Discovery is live, so a newly uploaded script can appear immediately. The service offers no command for installing scripts, changing policies, rebooting Linux or running arbitrary shell input.

### Keys and recovery

- Setup creates a random key at `~/.s31-rack/<board-ip>.key` on the PC. Keep it private and out of the checkout. On Windows restrict its ACL to your user. A WSL home and a Windows profile have separate keys. Keep using the original shell or point `--key-file` at the protected original key. Never post the key, a setup payload or the board's `command.conf`.
- The default PC address comes from the SSH connection as seen by the S31. Override with `setup --pc CLIENT_IPV4` if needed. Use the source IP of the TCP client, accounting for any NAT. Reissue the complete allowlist when changing it.
- If TCP verification fails after upload, the new build may still be installed. Inspect `python3 apps/s31-rack/deploy.py "$BOARD" status`, the board IP, port, firewall, key and PC source. A delayed DHCP lease can cause bind retries. For `cc=false` inspect `pidof s31cc` and `cat /run/s31-boot.status` on the S31. The browser can stay closed.
- To restore read-only operation, run `setup` with no allowed apps. To remove the listener and board policy, run `python3 "$CMD" "$BOARD" disable` or `& $py $Cmd $Board disable`. This uses SSH and works without the PC command key. It restores the monitoring-only build. Do this before a rack reinstall or uninstall. To rotate a lost key, disable first, then set up a fresh key and update authorized clients.
- The listener runs as UID/GID 61032 and communicates with a root broker over a private socket pair. The broker enforces the action policy and checks the local Control Center peer at `/tmp/s31-control.sock`. The watcher restarts the pair independently. The command record under `/run/s31-rack` tracks the broker. Code 32 indicates policy parsing failed. Code 47 can indicate a bind failure. Code 42 can also occur when the listener exits.
- The old three-process measurement excludes the listener and broker. The CPU and RSS figures above apply only to the monitoring build. Hardware validation of this option is pending.

## Remove or recover

Disable optional Wi-Fi commands first. For permanent removal use the matching checkout.

```powershell
& $py $Rack $Board uninstall
```

This removes the rack hook and its three installed files, stops its workers and preserves managed Control Center and Wi-Fi startup. A standalone installation returns to disabled stock startup. NTP is left alone. If SSH fails, use the USB console to issue `/mnt/apps/s31-rack/s31-rack stop`. In an emergency `esp32-config nonint do_startup disable` followed by `sync` disables the **shared** user app on the next boot, including any Control Center and Wi-Fi retry hook. Restore the intended setup after inspection.

If deployment was interrupted, run status and inspect the two startup files under /persist and the app directory before rebooting. The first install stages the app in a private directory before renaming it into place. If interrupted, it can leave a hidden .rack-install.* folder under /mnt/apps. Only remove a remnant after confirming no setup is active. The boot settings are saved separately. Do not overwrite a custom startup program. For a failed first worker check the installer stops the watcher and leaves new boot settings unapplied. Use status to inspect the last exit codes. If installation was partial, preserve the affected directory for inspection before retrying.

## Implementation and diagnostics

- The persistent files are `s31-rack.bin`, `s31-rack` and `s31-rack.conf` in `/mnt/apps/s31-rack`. The config is one line containing receiver IPv4 and slot separated by a space. Runtime records and the latest boot receipt live under /run. There are no periodic writes to flash.
- S95userapp dispatches a known managed hook. If Control Center is present, the rack starts in parallel before its IPv4 wait. The alternative standalone hook needs no Control Center. An unknown startup script or configuration blocks installation. Use v4 of the boot helper for later Wi-Fi or Control Center changes.
- A small root watcher owns the singleton lock and can relaunch workers independently. GPIO is acquired before dropping privileges. The heartbeat and telemetry workers run as UID/GID 61031. The watcher checks every two seconds and waits roughly six more seconds after detecting an exit before retrying. It does not detect hangs or restart itself. Use status and restart if the watcher exits. The controller can still flag stale evidence.
- The worker records track process ID, starts, exits and last exit code. Codes 10–12 indicate GPIO open, busy or request failure. Codes 13–15 cover heartbeat setup, sleep and output. Codes 21–23 cover sender setup, socket replacement and sleep. Code 30 means fork failed. A signal exit is 128 plus signal number. The watcher stops only its own children.
- UDP v1 sends slot, 16-character session ID, sequence, uptime_s and optional CPU and memory fields. The first report omits CPU. Each sender launch generates a new session. If a send fails, the worker recreates its socket and continues sampling. There is no retry backlog. Only the receiver's accepted count confirms delivery.

## Build and test

The supplied static executable targets RV32IMAC ILP32. In this folder on Linux with Zig 0.14.1 and QEMU user mode installed, run the following as an ordinary user on a machine without /dev/gpiochip0. Tests use UDP loopback port 31331 and TCP loopback port 31332. Run sequentially on a host without an active S31 Control Center socket. The optional command tests also use the host C compiler and the neighboring s31-control sources.

```bash
export ZIG="$(command -v zig)"
sh build.sh
sha256sum -c SHA256SUMS
python3 test.py
sh build-command.sh
sha256sum -c COMMAND.sha256
python3 test_command.py
S31_COMMAND_TEST=1 S31_LONG_TEST=1 python3 test_install.py
```

For the monitoring-only build you can alternatively set S31_CC to the RC1 cross compiler and unset ZIG for the build. This alternate compiler path has not been tested. The integration test uses the actual executable for a missing-GPIO check, then builds a separate copy with a simulated heartbeat in a temporary directory. It checks transfer, rejection of a corrupted upload, independent worker recovery, offline boot ordering, service controls and rollback. The optional long test exercises the measurement command. Emulated memory and CPU readings do not predict physical overhead.

The command build uses Zig 0.14.1's standard library for HMAC-SHA-256 and constant-time tag comparison. See [the license](ZIG-LICENSE). The test runs the supplied RV32 program through QEMU on TCP loopback, including rejection of a replay and an incorrect key. A test-only build substitutes a connected socket pair for the filesystem connection to a host build of Control Center. The latter exercises real cc1 messages, discovery and script actions. The real board socket, privilege drop from root, Wi-Fi behavior and overhead still need a physical test.
