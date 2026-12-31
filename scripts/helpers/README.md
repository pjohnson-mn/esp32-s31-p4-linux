# ESP32-S31 helpers

These tools accompany the [field guide](../../guides/s31/NOOB_S31_LINUX.md), [owner’s manual](../../guides/s31/OWNERS_MANUAL.md) and [hardware checklist](../../guides/s31/S31-TODO.md). The firmware reference is the Waveshare ESP32-S31-Zero N32R32 tag `s31-n32r32-v0.1.0-rc1`. The tools include experiments from earlier images. Verify the matching firmware before using one.

## Windows quick start

Use a working SSH connection with a verified host key. From this directory in PowerShell, choose the command for the task. For Control Center and telemetry dashboard builds you need the RC1 cross-compiler in Debian WSL. Keep the full checkout together. The Control Center commands here use [apps/s31-control](../../apps/s31-control/). The three PowerShell wrappers collect commands previously shown inline.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
```

| Task | Command |
| --- | --- |
| Measure the existing dashboard server on port 8080 | `.\Measure-S31Dashboard.ps1 -Board $Board` |
| Build and install Control Center once | `.\Start-S31Control.ps1 -Board $Board -Install` |
| Connect to an existing installation | `.\Start-S31Control.ps1 -Board $Board` |
| Stop the supervisor and its managed apps | `.\Start-S31Control.ps1 -Board $Board -Shutdown` |
| Collect read-only hardware metadata over SSH | `.\Get-S31Hardware.ps1 -Board $Board` |

Keep the same dashboard running during the CPU check. The fraction uses both cores. For Control Center, leave PowerShell open and use the private URL printed by the launcher. Closing the launcher leaves the supervisor on the board. Run discovery from a private working directory if you plan to retain the report. Review output before sharing it.

## Startup and diagnostics

In PowerShell, stay in `scripts/helpers` and use the same `$Board` as above. Set `$py` to your Python executable.

```powershell
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
& $py .\s31-boot.py $Board status
```

| Helper | When to use it |
| --- | --- |
| [s31-boot.py](s31-boot.py) | Check the RC1 N32R32 boot configuration. Read the [setup and rollback steps](../../guides/s31/OWNERS_MANUAL.md#start-ntp-and-control-center-at-boot) before enabling unattended apps or Wi-Fi retries. |
| [s31-watch.py](s31-watch.py) | Run `& $py .\s31-watch.py $Board` for ping and SSH greeting checks. Add `--http` only for the original dashboard on port 8080. Keep logs with IP addresses private. |
| [s31-baseline.py](s31-baseline.py) | Run `& $py .\s31-baseline.py $Board` to compare two quiet intervals with fixed work on each core. |
| [s31-accounting.py](s31-accounting.py) | Run `& $py .\s31-accounting.py $Board` to compare CPU ticks, interrupt rates and elapsed time under load. |

Stop the watcher and pause browser polling before measuring CPU. Run the two measurement scripts separately. For an unattended app test, review [heartbeat.py](../../apps/s31-control/examples/heartbeat.py) and import [s31-heartbeat.zip](../../apps/s31-control/examples/s31-heartbeat.zip) using the [manual](../../guides/s31/OWNERS_MANUAL.md#test-a-python-app-at-boot).

## What runs where

| Files | Environment and purpose |
| --- | --- |
| [s31-control](../../apps/s31-control/) | Windows launcher, Linux C supervisor, browser UI, sample apps, read-only discovery and host tests |
| [s31-dashboard](../../apps/s31-dashboard/) | Original read-only port 8080 server and installer |
| `s31-put.py`, `sensor.py`, `s31mon.c` | SSH upload from the PC, Python monitor on the S31, native monitor built with the matching cross-compiler |
| `s31-lab.sh`, `s31-layout.py`, `s31-daily.py`, `s31-size.py`, `s31-split.py` | Linux or WSL lab setup, layout inspection, build, sizing and split-image preparation. See the individual source headers and field guide for the required working directory. |
| `s31-bench.py`, `s31-throughput.py`, `s31-tx-check.py`, `s31-tx-sweep.py`, `s31-cpu.py`, `s31-irq.py`, `s31-ps.py`, `s31-state.py` | PC benchmark helpers. Run one at a time on a trusted LAN. Some tests interrupt Wi-Fi or change temporary settings. Keep serial access. |
| `s31-work.sh`, `s31-cores.sh`, `s31-cpu-split.sh`, `s31-batch.sh`, `s31-balance.sh` | Historical S31 shell experiments. Some check a specific lab AP, firmware and rate. The balance variant comes from the guide’s batch transformation. |
| [S31ChannelAP](S31ChannelAP/) | Arduino sketch for a separate test ESP32. Set a disposable password in a private copy. Never commit the configured copy. |
| [s31-fork](s31-fork/) | Historical three-patch installer and its input files. Do not apply again on RC1. |

### Historical migration scripts

The Windows tools `s31-deploy.py`, `s31-compare.py`, `s31-root-test.py` and `s31-install-split.py` refer to specific older image layouts. They are unnecessary on an installed RC1 board. A mismatch is a reason to stop. Never substitute an arbitrary backup, infer the expected identity from an unverified device or bypass a digest check.

The public copies read private settings locally. Set only the inputs required by the relevant script. Run with `--help` to see path overrides. Keep the original image pins, confirmation prompts and readback checks intact.

| Environment variable | Local value |
| --- | --- |
| `S31_IMAGES` | Directory containing the pinned daily images. Override with `--images`. |
| `S31_BACKUP` | Absolute path to the original private backup file. Override with `--backup`. |
| `S31_BACKUP_SHA256` | Independently recorded original backup digest, 64 hexadecimal digits. Required for comparison, root testing and split installation. |
| `S31_BOARD_MAC` | Independently verified original board address in colon-separated notation. Required for root testing and split installation. |
| `S31_CANDIDATE` | Matching split image directory for split preflight and installation. Override with `--candidate`. |

Use a private directory outside the checkout for images, backups, layout archives, captured logs and credentials. The examples use documentation addresses or require an explicit board address. The disposable AP name is part of the benchmark protocol.

## Verification scope

The public copies were prepared for host testing. Board-specific checks, Windows PowerShell execution and live flashing require the original environment. See each package README before running a test. Do not deploy host-test binaries.
