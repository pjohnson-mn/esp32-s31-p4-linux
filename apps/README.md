# ESP32-S31 apps

These apps target the **Waveshare ESP32-S31-Zero N32R32 running RC1 Linux**. Use Control Center to manage scripts or the telemetry dashboard to monitor the board. The three TinyStories apps all run inference on the S31.

| App and instructions | Where to use it | What stays on the board | Validation |
| --- | --- | --- | --- |
| [Control Center](s31-control/) | Manage Python and shell apps from a private PC browser page over SSH. | Supervisor, scripts and policies on flash. Logs in RAM. Optional startup at boot. | Supervisor and Python heartbeat tested on an N32R32 |
| [Telemetry dashboard](s31-dashboard/) | View read-only metrics from one allowed IPv4 address on port 8080. | Executable and compressed page on flash. Start again after reboot. | Tested on an N32R32 and a Linux host |
| [Rack monitor](s31-rack/) | Feed an ESP32-S3 with a one-second GPIO heartbeat and UDP metrics every three seconds. | Two workers and a watcher at boot. No PC required after install. | [Persistent startup and overhead verified on one N32R32](s31-rack/README.md#first-hardware-results) |
| [Rack commands](s31-rack/README.md#optional-wi-fi-commands) | Check a node and control selected scripts over Wi-Fi. | Optional rack build and private policy. Read-only by default. | [SC01](s31-rack/SC01.md) tested with RV32 emulation and a host supervisor |
| [OLED status monitor](s31-oled/) | Show CPU, RAM and uptime on a 128×64 SSD1306. | A 30-second Python demo over SSH. Volatile I²C overlay. | [15 frames on N32R32](s31-oled/README.md#first-hardware-run) |
| [Story Lab on the S31](s31-story-board/) | Open port 8081 in a browser on your network. The PC can shut down after installation. | One executable in `/mnt/apps`. Optional startup through Control Center. | RV32 emulation and browser tests |
| [Story Lab on the PC](s31-story-lab/) | Use a private browser page on the PC. Leave the SSH launcher open. | A temporary copy in RAM while the launcher runs | RV32 emulation and browser tests |
| [TinyStories CLI](s31-stories/) | Generate one story from PowerShell or check the reference output. | A temporary copy in RAM for one run | Tested on an N32R32 |

**Trying TinyStories?** Start with the [CLI test](s31-stories/#first-run-from-windows). On the test board, the 40-token story matched the reference and decoded at 15.98 tokens per second after the first token. The [hardware checklist](../guides/s31/S31-TODO.md) tracks the remaining physical tests.

**Want the page on your phone?** Choose [Story Lab on the S31](s31-story-board/#install-from-windows). It uses plain HTTP without authentication. Anyone who can reach port 8081 can generate or interrupt a story. Use it on a trusted network and keep it off the public internet.

## Get the apps

If you already have a checkout, run these commands at its root in PowerShell.

```powershell
git switch s31-development
git pull --ff-only
```

For a fresh checkout, copy the HTTPS clone URL from this repository’s **Code** menu. Then run these commands in PowerShell.

```powershell
$Repo = Read-Host "HTTPS clone URL"
git clone --branch s31-development --single-branch $Repo esp32-s31-p4-linux
Set-Location .\esp32-s31-p4-linux
```

You need a working [SSH connection with a verified host key](../guides/s31/OWNERS_MANUAL.md#windows-ssh), Windows OpenSSH and Python 3.9 or newer. Each app’s instructions start at the repository root. They use the existing `s31-tools` Python environment. If you use another Python installation, set `$py` to that interpreter. No pip packages, submodules or firmware build are needed to run the supplied binaries.

Keep each folder intact. Control Center and the telemetry dashboard need the RC1 compiler in Debian WSL for the first install. If the supervisor is already installed, [reconnect without rebuilding](s31-control/README.md#install-and-launch).

Each TinyStories folder includes its launcher, prebuilt RV32 executable, checksum, source, model, tokenizer, license and rebuild instructions. Only the executable goes to the board. The two browser apps also include a screenshot from emulation.

## More apps and examples

| Project | Start here |
| --- | --- |
| [Heartbeat and memory examples](s31-control/examples/) | [Import an example and test automatic startup](../guides/s31/OWNERS_MANUAL.md#test-a-python-app-at-boot) |
| [Native system monitor](../scripts/helpers/s31mon.c) | [Build and run the native monitor](../guides/s31/OWNERS_MANUAL.md#native-c) |

## Adding an app

Give each new app its own folder under `apps/` and link it in the table. In its README, identify the target board, where the program runs, required tools, launch command, expected output, storage and network use, and how to stop or remove it. Separate hardware measurements from emulation results. Include source and licensing for bundled assets, plus checksums and rebuild steps for prebuilt executables. Keep board addresses, credentials, logs and device backups out of Git.
