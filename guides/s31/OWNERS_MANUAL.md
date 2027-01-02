# ESP32-S31-Zero owner’s manual

**Waveshare N32R32 · Linux 6.18 · RC1 · 2 January 2027**

For the 32 MiB flash / 32 MiB PSRAM board running `s31-n32r32-v0.1.0-rc1` with split Python storage. The examples assume a working installation. The three 16 MB boards need a separate layout check before deployment.

[Connect](#connect) · [Wi-Fi](#wi-fi) · [Network time](#network-time) · [Status tools](#status-tools) · [Upload and run](#upload-and-run) · [Storage](#storage) · [Recovery](#recovery) · [Native C](#native-c) · [TinyStories](#tinystories-and-story-lab) · [Web dashboard](#web-dashboard) · [Control Center](#control-center) · [Boot setup](#start-ntp-and-control-center-at-boot) · [Python boot test](#test-a-python-app-at-boot) · [Rack monitor](#rack-monitor) · [Wi-Fi commands](#wi-fi-rack-commands) · [Hardware discovery](#hardware-discovery)

**Public edition.** Use your board’s current address and replace `YOUR_WINDOWS_USER` with your own Windows profile folder. The `192.0.2.x` addresses are examples. Use [apps/s31-control](../../apps/s31-control/) for Control Center and [apps/s31-dashboard](../../apps/s31-dashboard/) for the read-only dashboard. Run each build from its own folder. See [the field guide](NOOB_S31_LINUX.md) and [hardware checklist](S31-TODO.md).

## Quick reference

At the **S31 shell**, run these four commands for a fast health check. They leave your settings alone.

```sh
s31-status
iw dev wlan0 info
s31-ssh status
df -h /mnt
```

| I want to… | Run on the S31 | What to look for |
|---|---|---|
| Get the current IP | `ip -4 addr show wlan0` | The address after `inet`. Leave off `/24` when connecting. |
| See the channel | `iw dev wlan0 info` | A line like `channel 11 (2462 MHz), width: 20 MHz` |
| See the AP and signal | `iw dev wlan0 link` | SSID, AP address, signal in dBm, RX and TX rates |
| Check authentication | `wpa_cli -i wlan0 status` | `wpa_state=COMPLETED` |
| Find the gateway | `ip route` | `default via … dev wlan0` |
| Check [network time](#network-time) | `date -u` | Current UTC date and time after Wi-Fi connects |
| Check SSH | `s31-ssh status` | `SSH running` and the server fingerprint |
| Check both cores after installing the [native monitor](#native-c) | `/mnt/apps/s31mon` | Five readings of CPU and available RAM |
| See usable RAM | `free -h` | The `available` column |
| Check application storage | `df -h /mnt` | The filesystem should be `mtd:storage` |
| See recent kernel messages | `dmesg \| tail -30` | Recent disconnects, restarts or filesystem errors |
| Stop a foreground program | **Ctrl+C** | The shell prompt returns |

**If SSH is down**, plug in USB and use the [serial recovery steps](#recovery). Do this before changing network settings.

## Connect

### Know which prompt you have

| Label in this manual | Where to type |
|---|---|
| **S31** | The Linux shell on the board, over USB serial or SSH. The root prompt is usually `#`. |
| **Serial only** | The S31 shell through USB. It stays accessible when the network disconnects. |
| **PowerShell** | A Windows terminal on the PC. Start here to connect or upload. |
| **WSL** | The Debian shell on the PC. Used for compiling C programs. |

Commands omit the prompt. If you see `>` inside interactive `wpa_cli`, type `quit` to return to Linux.

### USB serial

1. Connect a USB data cable and open the board’s COM port in a serial terminal. This board used **COM4, 115200 baud, 8N1, no flow control**. The port number can change.
2. Power up or tap RESET once if needed. Leave BOOT released for normal startup. A quiet pause after the JFFS2 message is common. One measured boot took about 62 seconds to reach login. Press Enter after waiting.
3. Log in as `root`. Use the configured password if prompted. Run `s31-status` and note the current IPv4 address. Run `s31-ssh status` to see the host fingerprint.

### Windows SSH

**PowerShell** · Set these variables once per window. Replace the example address if DHCP gave the board another one. The Python path is the existing Windows tools environment. Only uploads need it.

```powershell
Set-Location "$HOME\Downloads"
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
ssh "root@$Board"
```

Compare the first SSH fingerprint with `s31-ssh status` over serial before accepting. At the password prompt, typing is invisible. Run `exit` to return to PowerShell. For a single check without opening an interactive shell, use `ssh "root@$Board" "s31-status"`.

### Set or change the password

**Serial only** · Skip this if your password already works. Run `s31-ssh password`, enter a unique password twice and wait for the saved message. Then run `reboot`. The new password applies to both SSH and local root login after boot.

| Serial command | Effect |
|---|---|
| `s31-ssh disable` | Stops new logins and stays disabled across reboots. Credentials remain. |
| `s31-ssh enable` | Enables SSH using saved credentials. Check `s31-ssh status` afterward. |
| `s31-ssh key` | Optional. Replaces the enrolled client key with one Ed25519 **public** key. Password access can coexist. |

This image has no factory SSH password. Keep root SSH on a trusted LAN. Never paste a private key or password into a diagnostic log.

## Wi-Fi

### Which channel am I using?

**S31** · The first command shows the active channel and channel width. The second identifies the access point. A network with multiple access points can have the same SSID on several channels.

```sh
iw dev wlan0 info | grep channel
iw dev wlan0 link
```

| Sample reading | Meaning |
|---|---|
| `2412 MHz` / `2437 MHz` / `2462 MHz` | 2.4 GHz channels 1 / 6 / 11 respectively |
| `signal: -59 dBm` | Received strength. −45 dBm is stronger than −70 dBm. |
| `Connected to …` | The BSSID identifies the particular AP radio. |
| `tx bitrate: 12.0 MBit/s` | Outbound radio rate. File transfers will be slower. RX can use a higher rate. |
| `dtim period: 1` / `beacon int: 100` | AP timing values. Use the `channel` line for the channel number. |

The AP sets the channel in station mode. `s31-rate` changes transmit speed. On this setup, CPU load was higher on channel 11 than on channel 1. That observation depends on the local radio environment.

### See nearby networks and saved profiles

**S31** · Use the first command alone for saved profiles. The scan refreshes the nearby AP list and may briefly interrupt traffic.

```sh
wpa_cli -i wlan0 list_networks
wpa_cli -i wlan0 scan
sleep 5
wpa_cli -i wlan0 scan_results
```

The results show BSSID, frequency, signal, security flags and SSID. A saved network can be out of range. If a scan is already running, wait and read the results again.

**Serial only** · To join a new network, open `esp32-config`, choose Wi-Fi setup, select a 2.4 GHz SSID, enter its passphrase and save. Give it time to connect. Check `wpa_cli -i wlan0 status`, `ip -4 addr show wlan0` and `ip route`. Saved settings survived a normal reboot on this board. A reflash may change them.

### Check link quality

**S31** · Read these twice, before and after a transfer.

```sh
iw dev wlan0 station dump | grep -E 'authorized:|tx packets:|tx retries:|tx failed:|beacon loss:|signal|bitrate'
```

Compare changes in retries and failures while connected to the same AP. A rising retry count can explain slow uploads even when short pings succeed. Counters may reset on reconnection.

## Network time

**Enable NTP once.** On the RC1 N32R32, the built-in client starts automatically on subsequent boots when enabled. Both dashboards and the PC can be off. The board may briefly show January 1970 while it waits for Wi-Fi, DNS and a time server. Wait for a correct date before relying on log timestamps. Earlier log entries keep their original dates.

### Enable and check the clock

**S31** · With Wi-Fi connected, run the first command once if NTP is disabled. It saves the setting and starts the service. The RC1 default server is `pool.ntp.org`.

```sh
esp32-config nonint do_ntp enable
```

After a reboot or firmware update, give Wi-Fi and DHCP time to connect. Check the following before changing anything.

```sh
cat /etc/default/ntpd
cat /etc/ntp.conf
pidof ntpd
date -u
```

Look for `ENABLED=1`, a server line and a process ID. Compare the UTC time with a trusted clock. A PID alone only confirms the client is running. If the date is correct, you are done. On the tested N32R32, NTP started at reboot while Wi-Fi was down. After the saved Wi-Fi profile was reselected, the clock synchronized automatically without a service restart.

**Check local time** · Run `date` on the S31. Both `date -u` and the Windows boot helper deliberately show UTC, even with a local timezone configured. For example, 02:34 UTC on December 31 is 8:34 PM CST on December 30. If the local display already shows the right time, leave it alone.

To set US Central time once, run these commands on the S31.

```sh
esp32-config timezone America/Chicago
date
date -u
```

RC1 saves the timezone under `/persist/etc`. The region uses CST in winter and CDT in summer. Leave NTP enabled.

### Reboots and reflashing

RC1 links `/etc/default/ntpd` and `/etc/ntp.conf` to their counterparts under `/persist/etc`. The boot script `/etc/init.d/S47ntpd` reads the saved enable flag. The timezone also uses persistent files.

| What changed? | What to do |
|---|---|
| Reboot, reset or power cycle | Leave NTP enabled. The board reacquires the time after the network comes up. |
| Compatible RC1 update that skips `/persist` | Run the checks above. You should not need to enable it again. The checked split installer verifies that `/persist` survives its writes. |
| Full image, whole-chip erase, reformatted `/persist` or changed flash layout | Settings may be replaced or lost. Verify the layout and mount, restore Wi-Fi if needed, then check the NTP flag, server and timezone. Re-enable NTP if disabled. |

**Before flashing**, keep a private backup. On this specific RC1 layout, `/persist` occupies 520 KiB from `0x20E000` through `0x28FFFF` inclusive. Check the actual write ranges, including any padding. A “no erase” option can still allow the tool to erase and overwrite sectors covered by a binary. A single full image written at offset zero can cover this partition. See [Espressif’s flash write guidance](https://docs.espressif.com/projects/esptool/en/latest/esp32/esptool/basic-commands.html). Other board layouts can differ.

### If the clock stays in 1970

1. Confirm that `df -h /persist` shows the persistent filesystem and that `/etc/default/ntpd` contains `ENABLED=1`.
2. Check `ip route` and `cat /etc/resolv.conf`. A server name needs DNS. The network must allow NTP requests to UDP port 123 and the replies.
3. After the network and DNS are ready, allow several minutes and recheck `date -u`. If the clock is still wrong, inspect `grep -i ntpd /var/log/messages | tail -20`. The client can synchronize without logging a message. If needed, run `esp32-config apply ntp` once to restart the enabled client and check the time again.

## Status tools

**S31** · Run `ls /usr/bin/s31-*` to see the image-specific helpers installed on this board. Run `command -v htop nano curl iperf3` to check optional tools.

| Command | What it tells you |
|---|---|
| `s31-status` | Uptime, IPv4 and routes, WPA state, signal, TX rate, driver settings, SSH PID-file hint, space on `/persist` and `/tmp`, flash partitions and RAM |
| `s31-ssh status` | Checks the Dropbear process and shows the host key fingerprint if present. A PID file alone can be stale. |
| `cat /proc/uptime` | First number is seconds since boot. The second combines idle time across cores. |
| `date` | Current board clock. Check it before trusting timestamps or diagnosing certificate failures. |
| `htop` | Live process view if installed. Press `q` to exit. For a quick list use `ps`. |
| `cat /proc/mtd` | Flash partition labels and sizes in hex. Use `df -h` for free space. |
| `uname -a` and `cat /proc/cpuinfo` | Kernel build and CPU details |

**Reading the daily Wi-Fi settings** · `data_6m=Y` enables the legacy-rate policy. The actual setting is `legacy_mbps=12`. `tx_amsdu_advertised=0` means TX A-MSDU aggregation is disabled. Keep MTU 1500 for the tested profile.

**Serial only** · These controls change the link. Choose one action at a time.

| Command | When to use it |
|---|---|
| `s31-rate 6` | Save and apply the conservative 6 Mbps fallback when uploads stall. |
| `s31-rate 12` | Save and apply the normal 12 Mbps profile. Verify with `s31-status`. |
| `s31-rate-test` | Optional active test if installed. Sends pings to 1.1.1.1 across several rates and can break SSH. It resets the live rate to 6 on exit. Run `s31-rate 12` afterward to return to normal. |

The saved rate lives in `/persist/etc/s31-data-rate`. A radio reload can revert the live rate to the compiled default. Check again after a reload.

## Upload and run

**PowerShell** · Save `s31-put.py` and `sensor.py` in Downloads. Use the [connection setup](#windows-ssh) in this window and return to PowerShell with `exit`. The uploader requires a previously verified SSH host key. It runs on the PC and copies one file at a time.

### Run the existing monitor

If `sensor.py` is already installed, skip the upload. This is the command to use again tomorrow.

```powershell
ssh -t "root@$Board" "python3 /mnt/apps/sensor.py --watch"
```

Stop with **Ctrl+C**. The first reading may take a while. The S31 runs a single Python process for the session. The values are system-wide, including interrupts and other programs. A missing temperature source appears as `--`.

### Install a file for the first time

```powershell
& $py .\s31-put.py .\sensor.py --host $Board --dir apps
```

Wait for `/mnt/apps/sensor.py: OK`. That confirms the final checksum. Only the built-in demo runs automatically. For a one-time reading, run the next command separately.

```powershell
ssh "root@$Board" "python3 /mnt/apps/sensor.py --once --json"
```

### Update a file or keep both versions

**PowerShell** · Pick one command. The first intentionally replaces the installed copy. The second leaves it in place and gives the new copy a different name.

```powershell
& $py .\s31-put.py .\sensor.py --host $Board --dir apps --replace
```

```powershell
& $py .\s31-put.py .\sensor.py --host $Board --dir apps --name sensor-test.py
```

The uploader checks the storage mount and verifies SHA-256 before and after publishing. Allow space for a temporary copy. Use simple names with letters, numbers, dots, hyphens or underscores. The default destination is `scripts`. For help run `& $py .\s31-put.py --help`.

**Optional demo** · `$Board = Read-Host "Current S31 IPv4 address"
& $py .\s31-put.py --host $Board --demo` installs and runs a small greeting. If already installed, rerun it with `ssh "root@$Board" "sh /mnt/scripts/s31-hello.sh"`.

**Keep this manual on the board** · In PowerShell, run `& $py .\s31-put.py .\OWNERS_MANUAL.md --host $Board --dir config`. On the S31, `head -30 /mnt/config/OWNERS_MANUAL.md` shows the quick reference even when Wi-Fi is down. Use `--replace` for later revisions.

### Run programs directly on the S31

| S31 command | Result |
|---|---|
| `python3 --version` | RC1 reported Python 3.14.6. The wrapper mounts Python on demand. |
| `python3 /mnt/apps/sensor.py` | Five readings with a two-second pause between them. Collection adds time. |
| `python3 /mnt/apps/sensor.py --once --json` | One JSON record. Missing readings become `null`. |
| `python3 /mnt/apps/sensor.py --watch` | Continuous monitoring until Ctrl+C |
| `sh /mnt/scripts/s31-hello.sh` | Runs the optional shell demo. Save shell scripts with Unix LF line endings. |

## Storage

**S31** · Check the mount before saving applications. The `/mnt` directory can exist even when storage failed to mount.

```sh
awk '$2=="/mnt" {print}' /proc/mounts
df -h /mnt /persist /tmp
ls -la /mnt
```

Look for `mtd:storage /mnt jffs2 rw,...`. If the first command prints nothing, stop and see [Recovery](#recovery).

| Path | Put here | Lifetime |
|---|---|---|
| `/mnt/apps` | Python programs and native binaries | Persistent |
| `/mnt/control` | [Control Center](#control-center) scripts, files and service preferences. Created on first launch. | Persistent |
| `/mnt/scripts` | Shell scripts, including the uploader demo | Persistent |
| `/mnt/config` | Your application settings | Persistent |
| `/mnt/lib` | Your libraries. Configure the app’s import path as needed. | Persistent |
| `/mnt/www` | Web assets. Copying files here does not start a web server. | Persistent |
| `/persist` | Small system settings, Wi-Fi, SSH, [NTP and timezone](#network-time) | Persistent, 520 KiB total |
| `/tmp` | Small scratch files and short diagnostic logs | RAM-backed, cleared on reboot |
| `/` | Installed system image | Read-only SquashFS |

All directories under `/mnt` share one 10.625 MiB partition. It had about 10.1 MiB free after initialization. Keep high-frequency logs off flash and watch RAM use in `/tmp`. Keep copies of important programs and data on your PC before reflashing.

**Reboot cleanly** · Stop active jobs, then run `sync` followed by `reboot` on the board. SSH will close. After boot, reconnect and check `s31-status` and `df -h /mnt`.

## Recovery

Use the **USB serial console** for network changes. Check one symptom at a time. After each change, allow time for association and DHCP, then repeat the quick checks. Stop once the board works.

### SSH times out before the password prompt

1. **S31** · Run `s31-ssh status` and `ip -4 addr show wlan0`. Update `$Board` in PowerShell if the address changed.
2. **PowerShell** · Run the two checks below. A successful ping alone does not confirm TCP port 22 is reachable.
3. If the TCP test fails, check for a listener on port 22 with `netstat -lnt` on serial, if available. Check the route and firewall between the PC and board. If SSH is disabled and credentials are enrolled, use `s31-ssh enable` on serial. If the key changed, verify the new fingerprint on serial before trusting it.
4. Once direct SSH works, retry the upload. One observed timeout affected both direct SSH and the uploader, then cleared without a confirmed cause.

```powershell
Test-NetConnection -ComputerName $Board -Port 22
ssh -o ConnectTimeout=10 "root@$Board"
```

### Monitor SSH without the web dashboard

**Windows PowerShell** · The current `s31-watch.py` uses ping and SSH by default. Neither dashboard has to be running. Stop an older monitor with **Ctrl+C** and save the current script under its exact name in Downloads. Check the board address first.

```powershell
Set-Location "$HOME\Downloads"
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py .\s31-watch.py $Board --once
```

Expect `PING` and `SSH` results. Remove `--once` to keep monitoring. The monitor checks ping every five seconds, reads the SSH greeting every minute and checks SSH again when ping changes state. It does not sign in. Dropbear may log pre-authentication exits. The log uses the PC clock and appears in the current folder. If the network blocks ping, use `--no-ping --ssh-every 30`.

If the banner says `HTTP every 5 seconds`, the old script is running. Check for a duplicate download such as `s31-watch (1).py`. Only add `--http` when testing the original dashboard on port 8080. With that server stopped, Windows error 10061 on HTTP is expected. A simultaneous `SSH OK greeting_received` means the SSH server answered that probe.

### No Wi-Fi or no IPv4 address

**Serial only** · Start with these read-only checks.

```sh
ip link show wlan0
wpa_cli -i wlan0 status
wpa_cli -i wlan0 list_networks
ip -4 addr show wlan0
ip route
```

| Symptom | Next action |
|---|---|
| No `wlan0` | Run `iw dev` and `dmesg \| grep -i radio`. Confirm Wi-Fi is enabled in `esp32-config`. |
| No `UP` inside the angle brackets | Run `ip link set wlan0 up`. If `UP` is present with `NO-CARRIER`, check association next. |
| Control socket missing | Check `ps \| grep '[w]pa_supplicant'`. If the process is absent, run `/etc/init.d/S40network restart` once. This interrupts networking. |
| `SCANNING` for a long time | Compare saved profiles with scan results. A test hotspot may be the only saved network. Use `esp32-config` if the intended SSID is missing from saved profiles. |
| `DISCONNECTED` | Try `wpa_cli -i wlan0 reconnect`. For a temporary hold, follow the example below. |
| `COMPLETED` with no IPv4 | Check `ps \| grep '[u]dhcpc'`. Allow an existing client to obtain a lease. If none is running, restart `S40network` once using the command above. |
| IP address but no connectivity | Check `ip route` and `ip neigh show dev wlan0`. Try `ping -c 3 1.1.1.1` if internet traffic is allowed. The lab gateway forwarded traffic even when it ignored pings to itself. |
| Numeric addresses work but names fail | Check `cat /etc/resolv.conf` and try `ping -c 1 example.com`. If the name resolves to an IP, DNS worked even if echo replies are blocked. |

**Temporarily disabled profile** · Only use this example if `list_networks` shows the intended network as ID 0. Substitute its actual ID otherwise. Selection disables other profiles in memory. Skip `save_config` for this recovery test.

```sh
wpa_cli -i wlan0 select_network 0
sleep 15
wpa_cli -i wlan0 status
ip -4 addr show wlan0
ip route
```

If the problem repeats, enter `wpa_cli -i wlan0` to watch connection events. Type `quit` to leave. A temporary hold alone does not prove the password is wrong.

### Upload fails or storage is missing

| Message | Action |
|---|---|
| `File exists` | Use `--name` to keep a second copy or `--replace` for a deliberate update. |
| `Missing writable mtd:storage on /mnt` | On serial, check `cat /proc/mtd`, `cat /persist/etc/fstab.extra` and the mount check above. Do not format storage to fix a missing mount. |
| `Missing destination directory` | Confirm the mount first. If only the apps directory is missing, run `mkdir -p /mnt/apps` on the mounted filesystem. |
| Checksum error or write failed | Stop before running the file. Check free space, the link and `dmesg \| tail -30`. Retry only after resolving the failure. |

On this initialized RC1 board the saved mount entry is `mtd:storage /mnt jffs2 rw,nosuid,nodev 0 0`. If the entry exists but boot failed to mount it, capture the kernel messages before changing anything. Partition numbering varies across images. Never use raw flash writes as a routine application install step.

## Native C

**Optional first application** · `s31mon.c` reads CPU counters and available memory directly. It prints five samples or runs with `--watch`. It skips Wi-Fi and temperature probes so it can run without launching other programs. No OS rebuild or flash is required.

### Run the installed monitor

**PowerShell** · With `$Board` set to the current address, run this whenever you want five readings. The program returns to PowerShell automatically.

```powershell
ssh "root@$Board" /mnt/apps/s31mon
```

**S31** · From a serial or SSH shell, run `/mnt/apps/s31mon` directly. Add `--watch` for continuous readings. Press Ctrl+C to stop.

The first hardware run averaged 51.8% busy on CPU0 and 24.8% on CPU1. Average the two columns for overall load across both cores. The result was 38.3% in this run. Divide available KiB by 1,024 for MiB. These are whole-board readings and will vary with network activity. Use `sensor.py` when you also want signal strength or JSON.

### Build in Debian WSL

Save `s31mon.c` in Windows Downloads. Adjust the example paths for your local RC1 build. If needed, change `OUT` to the matching Buildroot output and `DL` to your Windows Downloads directory. Use the Linux cross-compiler from that build.

```bash
(
  set -eu
  OUT="$HOME/dev/esp32/s31/s31-daily-20261228-182859/out-buildroot-esp32s31"
  DL="/mnt/c/Users/YOUR_WINDOWS_USER/Downloads"
  CC="$OUT/host/bin/riscv32-esp-linux-musl-gcc"
  if [ ! -x "$CC" ]; then
    echo "Check OUT and the installed cross-compiler names"
    ls "$OUT"/host/bin/*-gcc
    exit 1
  fi
  "$CC" -dumpmachine
  "$CC" -std=c11 -Os -Wall -Wextra -s "$DL/s31mon.c" -o "$DL/s31mon"
  file "$DL/s31mon"
)
```

Continue only after a successful build with a **32-bit RISC-V Linux ELF** executable. A regular PC compiler produces a different architecture. Use the compiler matching the firmware so the loader and libraries agree.

### Upload from PowerShell

Use the same setup as for the Python monitor. This command uploads the compiled file without the `.c` extension.

```powershell
& $py .\s31-put.py .\s31mon --host $Board --dir apps
if ($LASTEXITCODE -eq 0) {
    ssh "root@$Board" "chmod 700 /mnt/apps/s31mon && /mnt/apps/s31mon"
}
```

The uploader transfers bytes and creates a private file. Repeat `chmod 700` after each binary replacement. To watch continuously, run `ssh -t "root@$Board" "/mnt/apps/s31mon --watch"`. Press Ctrl+C to stop.

**Verified on the N32R32** · The native binary ran over SSH and returned five readings. The Python upload and watch command also passed. Continuous mode for the native binary remains untested on the board.

## TinyStories and Story Lab

[Choose an app](../../apps/README.md) and follow its PowerShell instructions from the repository root. All three run inference on the S31.

- [TinyStories CLI](../../apps/s31-stories/) sends one request over SSH. Expect `generated=40` and `PASS` on the default test. The executable runs from RAM and is normally removed on exit.
- [Story Lab on the PC](../../apps/s31-story-lab/) uses a private browser link and a persistent SSH connection. Press Ctrl+C in the launcher to end it.
- [Story Lab on the S31](../../apps/s31-story-board/) installs `/mnt/apps/s31story` and serves plain HTTP on port 8081 without authentication. Anyone who can reach the port can generate or stop a story. Use a trusted network. Close PowerShell after install. The executable persists, and [automatic startup through Control Center](../../apps/s31-story-board/#optional-control-center-management-and-boot) is optional.

For standalone operation, use [the management commands](../../apps/s31-story-board/#manage-from-powershell) to check status, stop, start or remove the app. The [live metrics](../../apps/s31-story-board/#live-measurements) include CPU, memory and generation timings. The CLI has been tested on hardware. Both web versions await physical validation.

## Web dashboard

The [telemetry dashboard](../../apps/s31-dashboard/) adds a read-only HTTP server to the N32R32. The S31 samples counters and your browser renders the graphs. Application files survive a normal reboot. Start the process again after reboot. This version leaves the boot scripts unchanged.

**Already installed?** [Check the server status](#manage-the-server) before starting another copy. The folder move requires no changes on the S31. The old `scripts/helpers/s31-dashboard/deploy.py` command still works in a full checkout.

### Install from PowerShell

Start at the checkout root on a PC that can SSH to the board. Confirm [storage](../../guides/s31/OWNERS_MANUAL.md#storage) is mounted at `/mnt`. Check `s31-status` for the address. These examples assume Debian WSL with the existing RC1 cross-compiler. If this is the first SSH connection from this PC, verify the fingerprint over USB before accepting it.

```powershell
Set-Location .\apps\s31-dashboard
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
wsl.exe -d Debian -- bash ./build.sh
if ($LASTEXITCODE -eq 0) {
    & $py .\deploy.py $Board
}
```

The build checks the executable architecture and produces the binary and compressed page under `dist`. The installer uses two checksum-verified transfers and a separate SSH launch. Expect up to three password prompts. Wait for `Health check passed`.

On the same PC, run `Start-Process "http://${Board}:8080/"`. The dashboard uses plain HTTP without a login. It binds to the board address and accepts one source IPv4 address, normally the one seen by SSH. Use a trusted LAN. Keep port 8080 private and limit firewall rules to the intended viewer and board. For networks with NAT, other clients may share a source address.

### Read the dashboard

- **Overview** shows both cores, available RAM, uptime, signal, network throughput, storage and kernel activity. Wait for a second sample for rates. Hover over a graph for values. A dash means no reading was available.
- **Diagnostics** shows CPU breakdowns, station and interface counters, memory, scheduler activity, Wi-Fi driver settings, server resource use and raw JSON. Parentheses show increases since the previous server sample.
- **Pause** holds the display. **Save JSON** downloads the latest snapshot. The page keeps up to ten minutes of samples in browser memory. Reloading clears the graphs. Select 10 or 30 seconds for less polling.
- **JSON API** is at `/api/status`. `/health` returns `ok` when the HTTP server answers. The health check cannot establish that every radio counter works.

### Measure the server’s CPU use

The first N32R32 export reported 41% busy across both CPUs, 21.3 MiB available RAM and a 532 KiB peak resident size for the dashboard. The first figure covers the entire board. The sample took 308 ms of elapsed time to collect. The server’s CPU counter is cumulative for the process, so use a change between snapshots to measure its CPU share.

**PowerShell** · From the allowed PC, keep the dashboard visible at the desired refresh interval. Leave the server running continuously during this one-minute check. The two API calls also contribute a little work.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
$url = "http://${Board}:8080/api/status"
$a = Invoke-RestMethod $url -TimeoutSec 10
Start-Sleep -Seconds 60
$b = Invoke-RestMethod $url -TimeoutSec 10
$elapsed = $b.sample_ms - $a.sample_ms
$cpu = $b.server_cpu_ms - $a.server_cpu_ms
if ($elapsed -le 0 -or $cpu -lt 0 -or $null -eq $a.server_cpu_ms -or $null -eq $b.server_cpu_ms) {
    throw 'Counters unavailable or reset. Retry with the same server running.'
}
'Server CPU as a share of both cores = {0:N2}%' -f (100 * $cpu / (2 * $elapsed))
```

This estimates CPU time charged directly to the process. It excludes separate work such as radio interrupts and the PC browser’s rendering. Cached responses can shift the measured interval slightly, so the calculation uses the board’s sample times.

**Measured on the N32R32** · The original dashboard server averaged **0.10% of both cores** during a roughly one-minute check on December 29. The browser refresh setting was not recorded. Measure the Control Center supervisor separately.

### Manage the server

**PowerShell** · Open a new terminal at the checkout root. Check the server over SSH.

```powershell
Set-Location .\apps\s31-dashboard
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py .\deploy.py $Board --action status
```

If you see `Dashboard PID`, open the page on the allowed PC. If you see `Dashboard stopped`, run the start command below. A second start can fail with `bind: Address in use`. If the server is stopped and the port is busy, check the listener on the board with `netstat -lnt` before proceeding.

| Task | PowerShell command |
|---|---|
| Start after reboot | `& $py .\deploy.py $Board --action start` |
| Stop | `& $py .\deploy.py $Board --action stop` |
| Restart | `& $py .\deploy.py $Board --action restart` |
| Switch to a different viewer, using an example IP | `& $py .\deploy.py $Board --action restart --viewer 192.0.2.30` |
| Update both installed files after rebuilding | `& $py .\deploy.py $Board --replace` |
| Read current data | `Invoke-RestMethod "http://$($Board):8080/api/status"` |
| Test the HTTP port from the viewing PC | `Test-NetConnection -ComputerName $Board -Port 8080` |

If the viewer cannot connect, compare its IP with the startup message. Check the route and TCP 8080 separately from SSH on port 22. If Wi-Fi fields are blank, compare `iw dev wlan0 info` and `iw dev wlan0 station dump` on the S31. The kernel can restrict specific readings. See the [dashboard README](../../apps/s31-dashboard/) for the foreground command, API details and tests.

## Control Center

Control Center manages Python and shell scripts through a private PC browser page and an SSH session. It works independently of the optional [web dashboard](#web-dashboard). Leave port 8080 closed when you only use Control Center. See [Monitor SSH without the web dashboard](#monitor-ssh-without-the-web-dashboard).

Use the current supervisor for new installations. On the N32R32 the corrected supervisor slept after the PC disconnected and showed 0% CPU in the observed `top` samples. The included `S31-Control-Preview.html` shows simulated data offline.

### Install Control Center once

Open PowerShell at the root of the checkout. Start each [Control Center](../../apps/s31-control/) command block below at the checkout root unless indicated otherwise. If already installed, skip installation and reconnect. For high idle CPU on an old build, follow the [upgrade instructions](../../apps/s31-control/README.md#update-an-existing-installation-to-fix-high-idle-cpu). Confirm the [storage mount](#storage), [Windows SSH login](#windows-ssh) and current IP. Use the Python environment and Debian WSL compiler from the dashboard setup. Verify the SSH fingerprint over USB before accepting a new key.

**Windows PowerShell**

```powershell
Set-Location .\apps\s31-control
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
wsl.exe -d Debian -- bash ./build.sh
if ($LASTEXITCODE -eq 0) {
    & $py .\control.py $Board --install
}
```

The installer checks the RV32 build, uploads `/mnt/apps/s31cc` and launches it over SSH. Password login may prompt twice. Leave PowerShell open. If the browser does not start, open the complete `127.0.0.1` link printed in that window. It contains a private session token.

### Start or stop a session

**Windows PowerShell** · Open a fresh window at the checkout root after installation, a lost connection or a board restart. Update the IP if DHCP changed it.

```powershell
Set-Location .\apps\s31-control
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py .\control.py $Board
```

| Task | Action |
|---|---|
| Close the PC connection | Press **Ctrl+C** in PowerShell. The supervisor is designed to keep running on the S31. |
| Stop one script | Choose **Applications → Stop**. This also cancels pending retries. |
| Stop all managed jobs and the supervisor | After Ctrl+C, run `& $py .\control.py $Board --shutdown` in the same window. Wait five seconds. |
| Update the supervisor | Shut it down first. Build the updated package in WSL and, only after success, run `& $py .\control.py $Board --install --replace` from its folder. |
| Start a script automatically | Enable **Auto** after testing it. This runs it when the supervisor launches. With [boot setup](#start-ntp-and-control-center-at-boot), the board starts it automatically. Otherwise, connect once after reboot. |
| Retry failed scripts | Enable **Retry** for up to three retries, five seconds apart. A run longer than one minute resets the counter. |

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

Check for `NTP enabled=1` and `User app enabled=1 program=s31-boot`. The helper keeps the configured NTP server and timezone. It enables NTP if needed and schedules the supervisor for the next boot. It leaves running apps alone. On first setup, `Boot attempt this session: none recorded` is expected until reboot. With `Auto policy files: 0`, the supervisor should start without launching any managed scripts.

If setup fails or SSH drops, check status again before rebooting. A partially completed setup may have saved only one service.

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

**Reflashing** · Check the actual write ranges. A compatible update must preserve both `/persist` (boot settings, startup program and mount entry) and `mtd:storage` (the executable, scripts and policies under `/mnt`). Back up both privately before flashing. A no-erase option alone gives no guarantee. Recheck status after updating. If the storage mount is absent, check the storage instructions before reinstalling anything.

**If SSH is unreachable after reboot**, use the USB serial console before launching Control Center.

```sh
cat /run/s31-boot.status
pidof s31cc
pidof ntpd
date -u
wpa_cli -i wlan0 status
wpa_cli -i wlan0 list_networks
```

The first offline boot produced `OK cc1 replied, IP label 0.0.0.0, Python ready` and one supervisor PID. The local supervisor responded even though Wi-Fi had dropped. The NTP process was running but the clock still showed 1970. On this board, selecting the sole temporarily disabled profile once restored the connection. The clock still showed 1970 after the gateway began responding. Check `cat /etc/ntp.conf` and `cat /etc/resolv.conf`. If the server is a hostname, try `ping -c 1 -W 3 pool.ntp.org`, substituting the configured name. An IP in the ping header confirms name resolution even if ping gets no reply. It does not confirm NTP access. Allow several minutes after connectivity returns, then check `date -u` again before deciding whether to restart NTP.

**Troubleshooting** · Check `cat /run/s31-boot.status` over USB or SSH. This record covers the most recent launch attempt during this boot. If it says `Waiting for wlan0 IPv4`, wait another minute. A label of `0.0.0.0` means the supervisor started offline. Once connected, use the actual DHCP address. To refresh the label, shut down and reconnect when it is safe to stop the jobs. If the clock is wrong, see [Network time](#network-time).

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

The helper checks about 20, 60 and 140 seconds after the startup hook begins. It can request up to three retries of profile 0 using the same `select_network 0` operation that recovered this board manually. It requires one temporarily disabled profile, a disconnected supplicant, an enabled interface without carrier and no IPv4 address. An accepted request means the command ran. Look for `WPA completed`, an address and a default route to verify recovery. On the first live recovery test, the log showed `Attempt 1 accepted` followed by `WPA completed`. A healthy boot may show no attempts. The worker exits after its startup checks. The small log in RAM disappears on reboot.

**Manual testing.** A deliberate disconnect can look like a temporary hold. Run `touch /run/s31-wifi.pause` over USB before manually disconnecting during the startup window. This blocks pending retries until reboot. The helper skips explicitly disabled profiles and multiple networks. It does not monitor later outages.

**Rollback.** Run `& $py .\s31-boot.py $Board wifi-off` in `scripts/helpers` to remove retries while keeping Control Center, NTP and any rack monitor enabled. Use the v4 helper with rack startup. The separate `disable-cc` action removes Control Center startup and retries, retaining any rack hook. A compatible update must retain both the settings and storage partitions.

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

The Python heartbeat successfully started after reboot on the tested RC1 N32R32. Expect one supervisor and one Python heartbeat. Record the Python PID **before reconnecting**. Leave **Start** and **Restart** alone when checking the log. PIDs can change or be reused across boots. Compare the post-boot USB reading with the next browser session on that same boot. If the process listing is blank, capture the boot record and run `ps` to check for a shortened command line. Keep the launcher closed while collecting evidence. A PC connection can start a stopped supervisor and its Auto apps.

Run the PowerShell commands again. In **Applications → heartbeat.py → Logs**, verify the PID matches the post-boot USB reading and the count advances. Leave the script running, press Ctrl+C in PowerShell, wait 20 seconds and reconnect. The PID and `started_at` must stay the same across that disconnect and the count should have increased. A second `s31cc` during a PC session can be the relay. Only one heartbeat should run.

**Cleanup** · Clear **Auto**, wait for the saved policy message, then choose **Stop**. Remove the stopped file under **Files** if desired. Save any useful log lines first. The supervisor keeps its last 8 KiB of app output in RAM. The app writes no heartbeat files. A separate cold power-on test can be done with Auto still enabled after a clean shutdown.

### Run the examples

1. In **Files → Upload**, choose `examples\heartbeat.sh`. Under **Applications**, select **Start** and then **Logs**. Expect UID `61031` and an uptime reading every five seconds. Stop if the UID differs.
2. Note the PID. Disconnect and reconnect using the steps above. Verify the PID and increasing uptime, then stop the script.
3. In **Applications → Import ZIP**, choose `examples\memory.zip`. Review the source, select **Install script**, then start `memory.py`. Expect available RAM about every ten seconds. Leave **Auto** off during these tests.

| View | Everyday use |
|---|---|
| Overview and Diagnostics | Inspect CPU, RAM, Wi-Fi and storage. **Save JSON** here exports telemetry. |
| Applications | Create a script or import a ZIP. Stop a running app before editing it. |
| Files | Upload, edit, download, rename or remove individual files under `/mnt/control`. Download a backup before removal. |
| Processes | Wait for two readings. Here 100% represents one core. Overview combines both cores. |
| Logs | Select a script or the kernel. The supervisor keeps the last 8 KiB per script in RAM. Kernel output is limited to 16 KiB. |
| Hardware | Inspect Linux interfaces and export a separate [hardware report](#hardware-discovery). |

**Limits** · Up to 16 script entries, 64 KiB per file and a 256 KiB free-space reserve on writes. Use simple filenames up to 48 characters. The editor saves UTF-8 with LF endings. ZIP packages contain `manifest.json` and one matching `.py` or `.sh` entry at the archive root. See the [Control Center README](../../apps/s31-control/README.md#permissions-and-limits) for the manifest format.

The supervisor runs as root and switches managed scripts to a shared unprivileged account. Run trusted foreground scripts only. They can read other installed scripts, use the network and consume RAM. Keep credentials outside the workspace. Start with one Python process.

### Resolve common problems

| Symptom | Check |
|---|---|
| Missing compiler | Check the RC1 Buildroot output in Debian WSL. Set `OUT` or `S31_CC` to the matching compiler location as described in the package README. |
| Install reports an existing file | Try the reconnect command first. Reserve `--replace` for an intentional update. |
| Browser says offline | Confirm [SSH connectivity](#ssh-times-out-before-the-password-prompt), restart the PC launcher and use its new private URL. |
| A short script already exited | Read its log and exit status. Exit 0 indicates normal completion. |
| File cannot be saved | Stop the script, check free space and reopen the file if another session changed it. Copy unsaved edits somewhere safe first. |

## Rack monitor

Use the [installation and wiring guide](../../apps/s31-rack/) with the XIAO rack firmware. One small static program supplies a watcher, a GPIO6 heartbeat worker and a UDP worker. The workers can restart independently. S95userapp launches monitoring before waiting for DHCP. NTP and Control Center retain their settings. The PC can disconnect. Use the matching v4 boot helper for all subsequent boot changes.

From the repository root, use the following with `$py` and `$Board` set. The first line reads status. Run the second after installation to measure current CPU share and resident memory.

```powershell
& $py .\apps\s31-rack\deploy.py $Board status
& $py .\apps\s31-rack\deploy.py $Board measure
```

For a session-only stop, use `stop`. Use `start` or `restart` to resume. Use `uninstall` to remove monitoring and its startup entry. On the S31, check `cat /run/s31-rack.boot` after boot and `/mnt/apps/s31-rack/s31-rack status` for live process IDs. A fresh physical heartbeat with stale UDP points to the network or sender. Fresh UDP with stale heartbeat points to the wire or heartbeat worker. Verify actual receipt with `node 1` on the XIAO.

The rack config and executables are under `/mnt/apps/s31-rack`. The startup program and userapp setting are under `/persist`. Preserve both partitions across reflashes. Check both workers, the previous Control Center and NTP after the first real reboot. The first N32R32 passed the reboot test. In a [61.74-second sample](../../apps/s31-rack/README.md#first-hardware-results), the watcher and both workers used 0.421% of dual-core CPU capacity and 60 KiB summed RSS. Shared pages can appear in more than one process.

## Wi-Fi rack commands

Install the [optional command build](../../apps/s31-rack/README.md#optional-wi-fi-commands) once over SSH on an already monitored S31. The existing rack startup hook loads it on reboot. Setup and removal briefly restart the rack workers. The GPIO wire stays one-way and UDP 31331 keeps sending metrics. The command service accepts authenticated TCP 31332 requests from the configured XIAO and one management PC. Messages are visible to network observers. Keep it on a trusted LAN.

```bash
CMD=apps/s31-rack/command.py
python3 "$CMD" "$BOARD" setup
python3 "$CMD" "$BOARD" caps
python3 "$CMD" "$BOARD" status
python3 "$CMD" "$BOARD" apps
```

`caps` reports which commands are available. The local Control Center supervisor supplies the script list and receives script actions. The web page can stay closed. Without that supervisor you still have `ping`, `caps` and `status`. The [protocol and test vector](../../apps/s31-rack/SC01.md) describe the future display client.

Setup replaces the allowlist. Omit it for read-only access. To enable one reviewed script, use `setup --allow-app heartbeat.py`. Check `apps` for `control=true` before sending `start heartbeat.py --confirm heartbeat.py`. Stop and restart use the same confirmation. Recheck state after every write, especially if the connection dropped. Permission follows a filename, so review any replacement script.

Keep the per-board PC key in `~/.s31-rack` private. Protect backups of `/mnt/apps/s31-rack/command.conf` as credentials. If a flash changes either partition, check the hook and storage before restoring the service. Use `deploy.py` with the board address and `status` over SSH to inspect the listener. Run `python3 "$CMD" "$BOARD" disable` before changing rack configuration or uninstalling. This restores plain monitoring, removes the board policy and leaves the PC key alone.

## OLED status monitor

Use the [OLED instructions](../../apps/s31-oled/) to run a short CPU, RAM and uptime display from WSL, Linux or PowerShell. The tested panel uses a 128×64 layout on bus 0 at `0x3c`, SDA GPIO4 and SCL GPIO5. The I²C0 overlay is temporary. After reboot recheck the pins and restore the overlay before running the demo. Closing Control Center does not affect the OLED. The demo turns the display off after 15 frames and leaves the overlay active.

The [first live monitor run](../../apps/s31-oled/README.md#first-hardware-run) completed all 15 updates. The first full draw took 314.7 ms. The other 14 transfers ranged from 32.6 to 144.9 ms and averaged 67.8 ms. These timings exclude the two-second pause between frames.

In a separate test, one Python process wrote six complete striped frames at an average of 294.5 ms each. Keep messages at 31 bytes or fewer for now, including the control byte. Longer writes sometimes time out. A dark panel after a successful write can also mean a prior command switched it off. The monitor sets the addressing mode and turns the panel on after drawing its first frame.

The [optional OLED benchmark](../../apps/s31-oled/README.md#compare-100-and-400-khz) temporarily removes and recreates the unsaved I²C0 overlay to compare 100 and 400 kHz on GPIO4 and GPIO5. Stop all users of this dedicated bus first. The test attempts to return to 100 kHz and switches off the display. If disconnected, [check the current speed](../../apps/s31-oled/README.md#if-interrupted) before continuing. Avoid repeated runs because RC1 warns of memory leakage when overlays are removed.

## Hardware discovery

Open **Hardware → Refresh → Export report** to download `s31-hardware-*.json`. This reads GPIO, I²C, SPI, UART, PWM, ADC, timer and interrupt metadata. It leaves pins and bus devices untouched.

**Windows PowerShell** · To collect the inventory independently, start at the checkout root with a working SSH login. This also works without installing the supervisor. Substitute the board’s current IP.

```powershell
Set-Location .\apps\s31-control
$Board = Read-Host "Current S31 IPv4 address"
& "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe" .\discovery.py $Board
```

The standalone command saves the report in the current PC folder. Check the model, kernel, active console and `complete` flag. The flag confirms that the script reached its end. Expand **Raw Linux evidence** to compare paths, device-tree status and reserved GPIO ranges. A device path alone cannot establish that a header pin is available. See `NOOB_S31_LINUX.md` for the source comparison and `S31-TODO.md` for the next checks.

---

For firmware history, image layout, recovery experiments and performance measurements, see `NOOB_S31_LINUX.md`. Keep passwords, private keys and flash backups out of shared logs.
