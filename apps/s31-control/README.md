# S31 Control Center

[All apps](../README.md) · [Owner’s manual](../../guides/s31/OWNERS_MANUAL.md#control-center) · [Example scripts and ZIPs](examples/)

Run Python and shell apps, read their logs and inspect your Waveshare ESP32-S31-Zero N32R32 running RC1 Linux. A small C supervisor runs on the board. Your PC serves the private browser page and relays commands over SSH. The original telemetry dashboard is optional. Control Center needs no new network port on the board.

![Control Center overview with CPU, memory, Wi-Fi and storage readings](../../assets/readme/overview.png)

For an offline tour, open `S31-Control-Preview.html` locally. It displays simulated data, runs no scripts and resets on reload. ZIP inspection and hardware reports require the launcher.

## Install and launch

Start in PowerShell at the repository root. Use Windows OpenSSH with a [verified host key](../../guides/s31/OWNERS_MANUAL.md#windows-ssh) and the `s31-tools` Python environment. To use another interpreter, pass `-Python` with its path.

**Already installed?** Reconnect with these commands. Moving the source folder requires no changes on the board. Your existing `scripts/helpers/Start-S31Control.ps1` command also works in a full checkout.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
.\apps\s31-control\Start-S31Control.ps1 -Board $Board
```

**First installation only.** Confirm [storage is mounted](../../guides/s31/OWNERS_MANUAL.md#storage) and set up the RC1 cross-compiler in Debian WSL. This folder ships source. Run the following from the repository root to build and install in one step.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
.\apps\s31-control\Start-S31Control.ps1 -Board $Board -Install
```

The build uses the dashboard’s default Buildroot output. If your compiler lives elsewhere, set `OUT` or `S31_CC` in the WSL environment used by [build.sh](build.sh). The installer checks the RISC-V executable and its SHA-256 digest, uploads it once to /mnt/apps/s31cc, then opens a separate SSH session. Password authentication may prompt twice. The first Python mount after boot can take a while.

Keep PowerShell open. The browser should open a private 127.0.0.1 link with a random port and session token. Keep the printed link private. If needed, paste the full link from PowerShell into a local browser. Reloading the same tab retains the token. Closing a browser tab leaves the launcher running.

### First test

1. In **Files**, upload [heartbeat.sh](examples/heartbeat.sh) from `apps/s31-control/examples`. Files live in the new /mnt/control directory. Existing scripts elsewhere are unchanged.
2. In **Applications**, click **Start** for heartbeat.sh and open **Logs**. Look for the UID and advancing uptime every five seconds. Expect UID 61031 on the board. If the UID differs, stop and investigate.
3. Stop the app before editing. Try **Applications → Import ZIP** with [memory.zip](examples/memory.zip) from the same folder. Read the code, save, then start it. Expect an available-memory line about every ten seconds. Keep Auto off until the first run succeeds.
4. Check **Processes** after two samples. CPU uses one core as 100%. The overview percentage uses both cores. A short-lived script can already have finished when the next refresh arrives. Open its log to see output.

For a Python test, import [s31-heartbeat.zip](examples/s31-heartbeat.zip), review and install the script, then start it. Look for an increasing beat count every ten seconds. To manage a native app, follow the [Story Lab setup](../s31-story-board/README.md#optional-control-center-management-and-boot) after installing its executable. Stop the standalone copy first.

### Reconnect or shut down

Ctrl+C closes the PC launcher and SSH relay. The supervisor is designed to keep managed apps alive on the board. Reconnect after a disconnect or board restart from the repository root.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
.\apps\s31-control\Start-S31Control.ps1 -Board $Board
```

To stop the supervisor and all its managed jobs, close the launcher with Ctrl+C, then run the following command. Allow five seconds before reconnecting.

```powershell
.\apps\s31-control\Start-S31Control.ps1 -Board $Board -Shutdown
```

Files and service preferences stay on flash. Application logs stay only in RAM. **Auto** starts selected jobs when the supervisor launches, including the first PC connection after reboot if it has not started already. To start it without a PC, follow the [RC1 boot instructions](../../guides/s31/OWNERS_MANUAL.md#start-ntp-and-control-center-at-boot) and [test the Python heartbeat](../../guides/s31/OWNERS_MANUAL.md#test-a-python-app-at-boot). **Retry** restarts a failed script after five seconds, with three retries. Running longer than one minute resets the failure counter. Stop cancels pending retries. Use foreground scripts. A program that starts its own separate session can escape process-group cleanup.

For an older supervisor that consumes CPU while idle, follow the [upgrade steps](#update-an-existing-installation-to-fix-high-idle-cpu). To uninstall, save wanted files and logs, clear Auto and [disable the Control Center boot hook](../../guides/s31/OWNERS_MANUAL.md#start-ntp-and-control-center-at-boot) if enabled. Remove unwanted files individually in Files, shut down the supervisor and remove only `/mnt/apps/s31cc` over SSH.

### Permissions and limits

- The PC serves browser files and handles ZIP inspection. The local API checks the host, origin and a random per-launch token. It sends commands over standard SSH input and output. RC1 can keep its forwarding restrictions. The supervisor listens on a local Unix socket with same-UID peer checks.
- The installer, relay and supervisor run as root. Managed apps switch to UID and GID 61031, clear supplementary groups, and set no-new-privileges before executing. Use only trusted code. Apps share one account, can read each other’s scripts, can use the network and can exhaust RAM. This is not a sandbox. Keep credentials out of this workspace. Kernel logs can contain sensitive details.
- The workspace is flat. Names start with an ASCII letter or digit and allow letters, digits, dots, hyphens and underscores up to 48 characters. Files are limited to 64 KiB each. The board reserves 256 KiB of free storage on writes. Apps cannot write their own installed files. Use /tmp for transient output. Avoid simultaneous edits from multiple PC launchers.
- Up to 16 script entries are tracked. Start with one Python process on this 32 MiB board. Limits include 8 KiB of recent output per script, 16 KiB of kernel messages, a shared process limit of 16 for the app UID and 256 KiB per regular file written by an app. The editor saves UTF-8 with LF line endings. Use Download for original bytes.
- ZIPs contain exactly manifest.json and one .py or .sh script at the root. The entry filename identifies the app. Use stored or deflated ZIPs up to 100,000 bytes. Import opens the editor for review. The script and selected policies are saved on the board. Name and version are descriptive metadata. No dependency installer is included.
- The network and kernel views are read-only. Process controls apply only to managed apps. Wi-Fi credentials, boot settings and arbitrary system process termination stay outside the console.

```json
{
  "name": "Memory",
  "version": "1.0.0",
  "entry": "memory.py",
  "runtime": "python3",
  "autostart": false,
  "restart": "never",
  "restart_delay": 5
}
```

Use sh for a shell entry. The other restart choice is on-failure. The delay is fixed at five seconds.

## Update an existing installation to fix high idle CPU

This package changes the S31 Control Center supervisor only. It leaves the read-only dashboard on port 8080, the kernel, Wi-Fi settings, stored scripts and saved application policies in place.

1. Save any wanted application logs and unsaved editor changes. Close the PC launcher with Ctrl+C. The shutdown command below stops managed jobs and discards their in-memory logs. Only jobs marked **Auto** will start on the next launch.
2. Open PowerShell in `apps/s31-control` and run the following commands. It builds before stopping anything. Keep the PC online and allow the SSH password prompts.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
wsl.exe -d Debian -- bash ./build.sh
if ($LASTEXITCODE -ne 0) { throw "Build failed. No changes made on the S31." }
& $py .\control.py $Board --shutdown
if ($LASTEXITCODE -ne 0) { throw "Check the supervisor over USB before continuing." }
Start-Sleep -Seconds 5
& $py .\control.py $Board --install --replace
```

If the old supervisor is already stopped, the shutdown step is harmless. If the upload is interrupted, check connectivity and retry the install command from this folder. Use this folder for future rebuilds. Reinstalling the original executable reintroduces the bug.

### Check the result over USB

With no managed apps active, close the Windows launcher with Ctrl+C once the updated UI opens. The supervisor stays on the board. Run these commands on the S31.

```sh
pidof s31cc
top -b -d 5 -n 3 | grep -E 'CPU:|s31cc|s31dash'
```

Look at the later samples. The idle supervisor should sleep and use little CPU. Keep tracking HTTP and SSH separately. The CPU fix alone does not establish the cause of network timeouts.

### What changed

An empty app slot held descriptor 0, which the supervisor had opened on /dev/null. Treating it as an app pipe caused the supervisor to close its own input and repeatedly poll invalid descriptors. The fix initializes and resets unused pipes to -1 and polls only live jobs. The new test_idle.py checks idle CPU and standard input before and after deleting a script. It is part of verify.sh.

## Hardware discovery

Open **Hardware → Export report**. Review the raw paths and active console before connecting hardware. The inventory reads metadata only. It never opens peripheral device nodes, requests GPIO lines, samples ADC voltage, scans bus addresses or changes the kernel configuration.

To run the same inventory independently from PowerShell, even before building, run the following from `apps/s31-control`. This command sends the shell script through SSH, then writes the JSON report on the PC.

```powershell
& "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe" .\discovery.py (Read-Host "Current S31 IPv4 address")
```

A complete flag means the script reached its last line. Missing paths can mean a disabled controller, driver, permissions issue, different naming scheme or incomplete sysfs. The device-tree search covers the root, SoC and common bus levels. A matching path alone cannot confirm a usable header pin. See [S31-TODO.md](../../guides/s31/S31-TODO.md) for the saved source findings and the remaining checks.

## Developer verification

On a Linux host with GCC and Python 3, run **bash verify.sh**. If the host blocks Unix socket creation, **EMULATE=1 bash verify.sh** uses socket pairs for the host tests only. Node 18+ adds offline UI state tests. The optional **bash verify.sh --browser --hardware** needs Playwright for Python and a working Chromium binary. Host tests run only the bundled test scripts as the current user. Never deploy a host-test binary.

On the N32R32, the corrected supervisor slept after disconnect and the Python heartbeat ran as UID 61031. See the [checklist](../../guides/s31/S31-TODO.md) for outstanding hardware checks.
