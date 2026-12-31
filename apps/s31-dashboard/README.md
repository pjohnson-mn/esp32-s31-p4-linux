# S31 Telemetry · 0.1

[All apps](../README.md) · [Owner’s manual](../../guides/s31/OWNERS_MANUAL.md#web-dashboard) · [Control Center](../s31-control/)

Native Linux dashboard for the Waveshare ESP32-S31-Zero N32R32, RC1 split image. Open [S31-preview.html](S31-preview.html) locally for an offline demo with simulated readings.

## Web dashboard

This app adds a read-only HTTP server to the N32R32. The S31 samples counters and your browser renders the graphs. Application files survive a normal reboot. Start the process again after reboot. This version leaves the boot scripts unchanged.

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

If the viewer cannot connect, compare its IP with the startup message. Check the route and TCP 8080 separately from SSH on port 22. If Wi-Fi fields are blank, compare `iw dev wlan0 info` and `iw dev wlan0 station dump` on the S31. The kernel can restrict specific readings. See [installation behavior](#installation-behavior) for the foreground command.

## Build details

The default compiler is `~/dev/esp32/s31/s31-daily-20261228-182859/out-buildroot-esp32s31/host/bin/riscv32-esp-linux-musl-gcc`. Override `OUT` with the matching output directory or set `S31_CC` to the full path of the same Linux cross-compiler. From Debian WSL in `apps/s31-dashboard`, run `bash build.sh`. The build needs GCC, gzip, Python 3 and sha256sum on the host. The S31 needs no added packages. The server uses libc and Linux APIs. No desktop binary is shipped.

| File | Purpose |
|---|---|
| `s31dash.c` | Fixed-route HTTP listener, address check, privilege drop and daemon mode |
| `metrics.h` | procfs, sysfs and filesystem readers, JSON and sampling cache |
| `radio.h` | Read-only nl80211 interface and station queries without calling iw |
| `index.html` | Complete browser client with inline styles, JS and SVG charts |
| `build.sh` | Cross-compile and gzip the page. Run with Bash. |
| `deploy.py` and `s31-put.py` | Windows lifecycle helper and SSH uploader |
| `smoke.py` and `test-radio.c` | Optional host checks |
| `S31-preview.html` | Standalone simulated UI for a desktop browser. Excluded from the board build. |

## Installation behavior

The board needs the initialized `mtd:storage` JFFS2 mount at `/mnt` with `apps` and `www`. Only `/mnt/apps/s31dash` and `/mnt/www/s31.html.gz` are uploaded. No partition, password, WLAN, SSH daemon or startup settings are changed. Disk space must cover the incoming file as well as its previous copy during updates. A new install refuses existing filenames. Confirm those paths contain only this package before using `--replace`. Each upload is staged individually. If interrupted midway, correct the transfer problem and rerun `--replace` with the complete build.

The launch command uses `chmod 700` on the binary. The process loads the page and opens selected sensor and driver files before dropping root to numeric UID/GID 65534. It exits on a failed privilege change. The server accepts a maximum of four request slots, caps request headers at 3 KiB and bounds the compressed page at 32 KiB. No shell execution, filesystem browser, credentials, access point names, client MAC addresses, persistent logs or remote controls are exposed by the HTTP API. The dashboard reveals system details including board IP, hostname and kernel build. Review exported snapshots before sharing.

For a visible foreground launch, stop any running copy and enter this on serial or in an interactive SSH shell. Substitute the board and viewer IPv4 addresses in that order. Press Ctrl+C to end it.

```sh
/mnt/apps/s31dash 192.0.2.18 192.0.2.30
```

If SSH did not supply its client address, run `--action start --viewer 192.0.2.30` from the package installer with the actual client address. If the board lease changes, connect to the new address and restart the service. Use the literal IPv4 URL including port 8080. The server checks the Host header. The compressed page is served to browsers with Content-Encoding gzip. For curl use `curl --compressed` to fetch the page or get the plain JSON endpoint directly.

## API reference

GET and HEAD are supported. The JSON schema is version 1. The service takes one sample at startup and refreshes on API demand at most once every three seconds across all viewers. The reported interval can include time with no viewers. First or unavailable measurements may be null or absent. System counters can reset on reboot and radio counters on reassociation. The browser polls serially, pauses automatically on hidden tabs and retries after transport errors.

| Field | Units and interpretation |
|---|---|
| `sample_ms`, `interval_ms`, `collect_ms` | Monotonic sample time, time since previous sample and collection duration in milliseconds. No wall clock required. |
| `cpu.all`, `cpu.cpu0`, `cpu.cpu1` | Percentage of measured ticks. Busy excludes idle and I/O wait. IRQ and softirq are included in busy. |
| `memory_kib` | Kernel memory counters in KiB. MemAvailable estimates usable RAM. |
| `net` | wlan0 traffic totals, interface errors and drops, MTU, carrier. `rx_Bps` and `tx_Bps` are bytes per second. Viewing the dashboard generates traffic. |
| `radio` | Current station, channel, frequency, signal in dBm, PHY rates in 100 kbps units, packets, retries, TX failures and beacon counters. Divide rates by 10 for Mbps. Deltas require comparable station samples. |
| `driver` | RC1 rate policy, A-MSDU state, legacy and EAPOL submission counters. A submitted frame may still fail. |
| `irq_s`, `ctxt_s` | Interrupts and context switches per second. `mac_irq_s` uses the observed S31 source 120. `radio_irq_s` counts the remaining S31 radio sources. NET_RX and NET_TX are softirq events per second. |
| `storage` | JFFS2 mounts and tmpfs total and available bytes. Cached up to 30 seconds. |
| `temp_mc`, `temp_source` | First readable thermal, hwmon or IIO processed temperature input in millidegrees Celsius and its path. The baseline had no temperature sensor exposed. |
| `server_cpu_ms`, `server_peak_kib` | Server process CPU time and peak resident memory from getrusage. Availability depends on the kernel. |

## Host verification

From the project directory on a Linux machine with TCP port 8080 free, run these optional tests. The host output goes under `host-test` and never enters the upload directory.

```bash
bash build.sh --host
python3 smoke.py
gcc -std=c11 -Wall -Wextra -Werror test-radio.c -o host-test/test-radio
./host-test/test-radio
```

For a live local check, run `./host-test/s31dash` and open http://127.0.0.1:8080/. A PC without wlan0 will show gaps. The separate offline preview uses simulated data and never contacts a board.

The host build passed HTTP, JSON, cache and radio parser checks. The SSH workflow passed with a Linux host binary and a simulated storage mount on loopback. JS logic ran under Node with a simulated DOM. Chromium host tests covered both tabs at 390 and 1350 pixels, pause, resume and JSON export. For earlier board measurements, see the [owner’s manual](../../guides/s31/OWNERS_MANUAL.md#web-dashboard).
