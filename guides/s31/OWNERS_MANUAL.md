# ESP32-S31-Zero owner’s manual

**Waveshare N32R32 · Linux 6.18 · RC1 · 29 December 2026**

For the 32 MiB flash / 32 MiB PSRAM board running `s31-n32r32-v0.1.0-rc1` with split Python storage. The examples assume a working installation. The three 16 MB boards need a separate layout check before deployment.

[Connect](#connect) · [Wi-Fi](#wi-fi) · [Status tools](#status-tools) · [Upload and run](#upload-and-run) · [Storage](#storage) · [Recovery](#recovery) · [Native C](#native-c) · [Web dashboard](#web-dashboard) · [Control Center](#control-center) · [Hardware discovery](#hardware-discovery)

**Public edition.** Use your board’s current address and replace `YOUR_WINDOWS_USER` with your own Windows profile folder. The `192.0.2.x` addresses are examples. For the repository versions of the dashboard and Control Center, use their folders under `scripts/helpers/` in place of extracted ZIPs. Run each build from its own folder. See [the field guide](NOOB_S31_LINUX.md) and [hardware checklist](S31-TODO.md).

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
| `/persist` | Small system settings, Wi-Fi and SSH state | Persistent, 520 KiB total |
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

## Web dashboard

The `s31-dashboard.zip` package adds a read-only HTTP server to the N32R32. The S31 samples counters and your browser renders the graphs. Application files survive a normal reboot. Start the process again after reboot. This version leaves the boot scripts unchanged.

### Install from PowerShell

Save `s31-dashboard.zip` in Windows Downloads. Use a PC that can already SSH to the board. Check `s31-status` for the address. These examples assume Debian WSL with the existing RC1 cross-compiler. If this is the first SSH connection from this PC, verify the fingerprint over USB before accepting it.

```powershell
Set-Location "$HOME\Downloads"
Expand-Archive .\s31-dashboard.zip -DestinationPath .
Set-Location .\s31-dashboard
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
wsl.exe -d Debian -- bash ./build.sh
if ($LASTEXITCODE -eq 0) {
    & $py .\deploy.py $Board
}
```

The archive already contains the `s31-dashboard` directory. Extract it once. The build checks the executable architecture and produces the binary and compressed page under `dist`. The installer uses two checksum-verified transfers and a separate SSH launch. Expect up to three password prompts. Wait for `Health check passed`.

Open **http://192.0.2.18:8080/** from the same PC. Substitute the current IP if needed. The dashboard uses plain HTTP without a login. It binds to the board address and accepts one source IPv4 address, normally the one seen by SSH. Use a trusted LAN. Keep port 8080 private and limit firewall rules to the intended viewer and board. For networks with NAT, other clients may share a source address.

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

**PowerShell** · Reopen the package folder and set the same `$Board` and `$py` values in a new terminal. Choose one action. Each uses SSH.

```powershell
Set-Location "$HOME\Downloads\s31-dashboard"
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py .\deploy.py $Board --action status
```

| Task | PowerShell command |
|---|---|
| Start after reboot | `& $py .\deploy.py $Board --action start` |
| Stop | `& $py .\deploy.py $Board --action stop` |
| Restart | `& $py .\deploy.py $Board --action restart` |
| Switch to a different viewer, using an example IP | `& $py .\deploy.py $Board --action restart --viewer 192.0.2.30` |
| Update both installed files after rebuilding | `& $py .\deploy.py $Board --replace` |
| Read current data | `Invoke-RestMethod "http://$($Board):8080/api/status"` |
| Test the HTTP port from the viewing PC | `Test-NetConnection -ComputerName $Board -Port 8080` |

If the viewer cannot connect, compare its IP with the startup message. Check the route and TCP 8080 separately from SSH on port 22. If Wi-Fi fields are blank, compare `iw dev wlan0 info` and `iw dev wlan0 station dump` on the S31. The kernel can restrict specific readings. See the package README for the foreground command, API details and tests.

## Control Center

Use `s31-control.zip` to manage Python and shell scripts from Windows. Keep the [web dashboard](#web-dashboard) for read-only monitoring at port 8080. Control Center uses a private PC browser page and an SSH session. It leaves the dashboard, Wi-Fi settings and boot scripts alone.

**Developer build** · Host tests passed with an emulated socket transport and simulated UI elements. The first RV32 build, browser session, privilege check and reconnect on the physical N32R32 remain open in `S31-TODO.md`. The included `S31-Control-Preview.html` shows simulated data offline.

### Install Control Center once

Save the ZIP in Downloads. Confirm the [storage mount](#storage), [Windows SSH login](#windows-ssh) and current IP. Use the Python environment and Debian WSL compiler from the dashboard setup. Verify the SSH fingerprint over USB before accepting a new key.

**Windows PowerShell**

```powershell
Set-Location "$HOME\Downloads"
Expand-Archive .\s31-control.zip -DestinationPath .
Set-Location .\s31-control
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
wsl.exe -d Debian -- bash ./build.sh
if ($LASTEXITCODE -eq 0) {
    & $py .\control.py $Board --install
}
```

The archive includes its folder. The installer checks the RV32 build, uploads `/mnt/apps/s31cc` and launches it over SSH. Password login may prompt twice. Leave PowerShell open. If the browser does not start, open the complete `127.0.0.1` link printed in that window. It contains a private session token.

### Start or stop a session

**Windows PowerShell** · Use this after installation, a lost connection or a board restart. Update the IP if DHCP changed it.

```powershell
Set-Location "$HOME\Downloads\s31-control"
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
| Start a script automatically | Enable **Auto** after testing it. This runs it when the supervisor launches. After a reboot, connect once to start the supervisor. |
| Retry failed scripts | Enable **Retry** for up to three retries, five seconds apart. A run longer than one minute resets the counter. |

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

**Limits** · Up to 16 script entries, 64 KiB per file and a 256 KiB free-space reserve on writes. Use simple filenames up to 48 characters. The editor saves UTF-8 with LF endings. ZIP packages contain `manifest.json` and one matching `.py` or `.sh` entry at the archive root. See the package README for the manifest format.

The supervisor runs as root and switches managed scripts to a shared unprivileged account. Run trusted foreground scripts only. They can read other installed scripts, use the network and consume RAM. Keep credentials outside the workspace. Start with one Python process.

### Resolve common problems

| Symptom | Check |
|---|---|
| Missing compiler | Check the RC1 Buildroot output in Debian WSL. Set `OUT` or `S31_CC` to the matching compiler location as described in the package README. |
| Install reports an existing file | Try the reconnect command first. Reserve `--replace` for an intentional update. |
| Browser says offline | Confirm [SSH connectivity](#ssh-times-out-before-the-password-prompt), restart the PC launcher and use its new private URL. |
| A short script already exited | Read its log and exit status. Exit 0 indicates normal completion. |
| File cannot be saved | Stop the script, check free space and reopen the file if another session changed it. Copy unsaved edits somewhere safe first. |

## Hardware discovery

Open **Hardware → Refresh → Export report** to download `s31-hardware-*.json`. This reads GPIO, I²C, SPI, UART, PWM, ADC, timer and interrupt metadata. It leaves pins and bus devices untouched.

**Windows PowerShell** · To collect the inventory independently, use the extracted package and a working SSH login. This also works without installing the supervisor. Substitute the board’s current IP.

```powershell
Set-Location "$HOME\Downloads\s31-control"
$Board = Read-Host "Current S31 IPv4 address"
& "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe" .\discovery.py $Board
```

The standalone command saves the report in the current PC folder. Check the model, kernel, active console and `complete` flag. The flag confirms that the script reached its end. Expand **Raw Linux evidence** to compare paths, device-tree status and reserved GPIO ranges. A device path alone cannot establish that a header pin is available. See `NOOB_S31_LINUX.md` for the source comparison and `S31-TODO.md` for the next checks.

---

For firmware history, image layout, recovery experiments and performance measurements, see `NOOB_S31_LINUX.md`. Keep passwords, private keys and flash backups out of shared logs.

