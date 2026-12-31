# Linux 6.18 LTS for ESP32-S31 and ESP32-P4

<p align="center">
  <img src="./assets/readme/hero.svg" width="100%"
       alt="Linux 6.18 on an ESP32: native RISC-V Linux on the ESP32-S31 and ESP32-P4, shown beside a live Control Center readout of CPU, RAM and Wi-Fi signal">
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/GrieferPig/esp32-s31-linux-docs/main/bootlog.png"
       alt="Linux booting on an ESP32-S31 development board" width="850">
</p>

> A fork of [GrieferPig/esp32-s31-p4-linux](https://github.com/GrieferPig/esp32-s31-p4-linux), tuned for the **Waveshare ESP32-S31-Zero (N32R32)**.

## Full disclosure: a robot did most of this

Yes, an AI wrote most of the changes in this fork. The patches, the helper scripts, the Control Center, the dashboard and, God help you, the docs.

Doing this by hand would have taken me roughly a year of evenings. With a frankly obscene pile of AI credits it took about a week. If that offends you, I'm told there are artisanal, small-batch, hand-typed kernel drivers out there, and I wish you well in your search.

What I did: pointed the thing at problems, flashed real hardware, read the logs, and said "no, that is wrong" a lot. What I did **not** do: type most of the code. Treat everything here as a lab notebook from one board, not a guarantee. Read before you flash.

## What this fork adds

The following firmware features were exercised on one Waveshare ESP32-S31-Zero N32R32, firmware tag `s31-n32r32-v0.1.0-rc1`.

- **Stable Wi-Fi** from six driver patches, with a 12 Mbps default and a 6 Mbps recovery setting.
- **Both cores** running Linux 6.18 SMP, with Python 3.14 on board.
- **Split storage** with a writable JFFS2 `/mnt` (about 10 MiB free) for your own scripts and programs.
- **Password SSH** and an uploader that verifies checksums.
- **Control Center**: a browser UI to watch the board, run scripts and read logs.
- [**A read-only web dashboard**](./apps/s31-dashboard/) on port 8080.

## Apps

[Browse the S31 apps](./apps/README.md) for runnable examples, source and setup instructions. The [TinyStories command-line test](./apps/s31-stories/) generated 40 tokens on the N32R32 in 2.676 seconds. For live graphs and adjustable sampling, run [Story Lab directly on the board](./apps/s31-story-board/) or [serve the UI from your PC](./apps/s31-story-lab/). Both versions run inference on the S31.

## Control Center

Control Center is a small C supervisor on the S31 plus a private browser page on your PC, reached over SSH. These are screenshots from the running board.

<p align="center">
  <img src="./assets/readme/overview.png" width="100%"
       alt="Control Center Overview tab showing CPU 39 percent, 21.3 MiB RAM available, Wi-Fi at minus 47 dBm, uptime, CPU and network graphs, Wi-Fi link, storage and kernel activity">
</p>

| Tab | What it is for |
|---|---|
| **Overview** | Both cores, available RAM, Wi-Fi signal, uptime, network throughput, storage and kernel activity. Hover a graph for values. |
| **Diagnostics** | Per-core CPU breakdown, scheduler, memory, Wi-Fi station counters and `wlan0` totals. |
| **Applications** | Create, import (ZIP), start and stop Python and shell scripts. 16 slots. **Auto** starts a script with the supervisor, **Retry** restarts it up to three times. |
| **Files** | Upload, edit, download and delete files under `/mnt/control` (64 KiB per file). |
| **Processes** | Live process list with state, resident memory and CPU time. |
| **Logs** | Per-script output (last 8 KiB each) and the kernel log. |
| **Hardware** | Read-only inventory of GPIO, I2C, SPI, UART, PWM, ADC and interrupts, exportable as JSON. |

<table>
  <tr>
    <td width="50%"><img src="./assets/readme/diagnostics.png" alt="Diagnostics tab with per-core CPU, scheduling, memory, station counters and wlan0 totals"></td>
    <td width="50%"><img src="./assets/readme/processes.png" alt="Processes tab listing PID, name, state, resident memory and CPU time"></td>
  </tr>
  <tr>
    <td align="center"><sub>Diagnostics</sub></td>
    <td align="center"><sub>Processes</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="./assets/readme/applications.png" alt="Applications tab with Import ZIP and New script buttons"></td>
    <td width="50%"><img src="./assets/readme/files.png" alt="Files tab showing the /mnt/control workspace with Refresh, Upload and New file"></td>
  </tr>
  <tr>
    <td align="center"><sub>Applications</sub></td>
    <td align="center"><sub>Files</sub></td>
  </tr>
</table>

Screenshots have the board's IP address blanked out.

### Try it

Open PowerShell in [`apps/s31-control/`](./apps/s31-control/). You need a verified SSH login and the `s31-tools` Python environment. Only the first install needs the RC1 cross-compiler in Debian WSL. Choose the command for your board.

```powershell
$Board = Read-Host "Current S31 IPv4 address"
.\Start-S31Control.ps1 -Board $Board -Install   # build and install once
.\Start-S31Control.ps1 -Board $Board            # connect later
```

Leave PowerShell open and use the private `127.0.0.1` link it prints. Press **Ctrl+C** to disconnect (the supervisor keeps running on the board). Then:

1. **Files → Upload** [heartbeat.sh](./apps/s31-control/examples/heartbeat.sh).
2. **Applications → Start**, then open **Logs**.
3. Try **Applications → Import ZIP** with [memory.zip](./apps/s31-control/examples/memory.zip).

Want the board to run a Python app with the PC off? On RC1 N32R32, [set up NTP and Control Center at boot](./guides/s31/OWNERS_MANUAL.md#start-ntp-and-control-center-at-boot), then [test the heartbeat app](./guides/s31/OWNERS_MANUAL.md#test-a-python-app-at-boot). The [Wi-Fi retry](./guides/s31/OWNERS_MANUAL.md#optional-wi-fi-retry-at-boot) is optional.

If an older supervisor uses CPU while idle, follow the [upgrade steps](./apps/s31-control/README.md#update-an-existing-installation-to-fix-high-idle-cpu).

Control Center runs as root and switches scripts to an unprivileged user. Run trusted scripts only, on a trusted LAN. Full setup, limits and troubleshooting are in the [owner's manual](./guides/s31/OWNERS_MANUAL.md#control-center).

## Quick start

Using an S31-Zero N32R32? Follow the [NOOB guide](./guides/s31/NOOB_S31_LINUX.md): it covers building in WSL, flashing, Wi-Fi setup and recovery. Then use the [owner's manual](./guides/s31/OWNERS_MANUAL.md) for SSH, uploading scripts and the dashboard.

Other boards: download the image for your board from the upstream [latest release](https://github.com/GrieferPig/esp32-s31-p4-linux/releases/latest).

| Board | Flash image |
|---|---|
| ESP32-S31-Function-CoreBoard-1 | [`s31-coreboard_full_flash.bin`](https://github.com/GrieferPig/esp32-s31-p4-linux/releases/latest/download/s31-coreboard_full_flash.bin) |
| ESP32-S31-Korvo-1 | [`s31-korvo_full_flash.bin`](https://github.com/GrieferPig/esp32-s31-p4-linux/releases/latest/download/s31-korvo_full_flash.bin) |
| ESP32-S31 (generic) | [`s31-generic_full_flash.bin`](https://github.com/GrieferPig/esp32-s31-p4-linux/releases/latest/download/s31-generic_full_flash.bin) |
| Waveshare ESP32-P4-WIFI6-DEV-KIT | [`p4-waveshare-wifi6-dev-kit_full_flash.bin`](https://github.com/GrieferPig/esp32-s31-p4-linux/releases/latest/download/p4-waveshare-wifi6-dev-kit_full_flash.bin) |
| Waveshare ESP32-P4-Pico | [`p4-waveshare-pico_full_flash.bin`](https://github.com/GrieferPig/esp32-s31-p4-linux/releases/latest/download/p4-waveshare-pico_full_flash.bin) |
| ESP32-P4 (generic) | [`p4-generic_full_flash.bin`](https://github.com/GrieferPig/esp32-s31-p4-linux/releases/latest/download/p4-generic_full_flash.bin) |

Generic images enable only on-chip peripherals. To support another board, adapt an existing device tree. PRs welcome!

### Building from source

Run `git submodule update --init buildroot` once to fetch Buildroot, then build for your chip.

```sh
make TARGET=esp32s31 image
# or
make TARGET=esp32p4 image
```

The S31-Zero N32R32 needs extra steps and a patched branch. See the [NOOB guide](./guides/s31/NOOB_S31_LINUX.md#2-build-in-wsl).

## Documentation

| Guide | Read it for |
|---|---|
| [Owner's manual](./guides/s31/OWNERS_MANUAL.md) | Daily use: connect, Wi-Fi, upload and run scripts, storage, recovery, dashboard, Control Center |
| [NOOB S31 Linux](./guides/s31/NOOB_S31_LINUX.md) | The long field guide: build, flash, Wi-Fi fixes, benchmarks and the running lab log |
| [Hardware checklist](./guides/s31/S31-TODO.md) | What has and has not been validated on the board |
| [Apps](./apps/README.md) | Control Center, the telemetry dashboard, TinyStories, both Story Lab interfaces and example apps |
| [Helper scripts](./scripts/helpers/README.md) | Upload, dashboard, Control Center and benchmark tools |

Quick health check on the board:

```sh
s31-status
iw dev wlan0 info
s31-ssh status
df -h /mnt
```

## Hardware support

Inherited from upstream. The S31-Zero column below is the part this fork actively exercises on real hardware.

### Legend

| Status | Meaning |
|---|---|
| 🟢 Stable | Fully supported and tested |
| 🟡 Experimental | Supported and mostly working |
| 🟠 WIP | Driver exists, features not complete |
| 🔴 Unsupported | Not implemented |
| ⚫ N/A | Lacks relevant peripheral |

### System

| Feature | ESP32-S31 | ESP32-P4 |
|---|---|---|
| Linux 6.18 | 🟢 Stable | 🟢 Stable |
| MMU | 🟢 Stable (Sv32) | 🟢 Stable [(MMU-Flavored MMU)](#mmu-flavored-mmu) |
| Dual-core SMP | 🟢 Stable | 🟡 Experimental |
| LP firmware and mailbox | 🟡 Experimental | 🟠 WIP |
| Power management | 🟠 WIP | 🔴 Unsupported |

### Wireless

| Feature | ESP32-S31 | ESP32-P4 |
|---|---|---|
| Wi-Fi station | 🟢 Stable | ⚫ N/A |
| Bluetooth (via BTstack) | 🟢 Stable | ⚫ N/A |
| IEEE 802.15.4 / WPAN | 🟠 WIP | ⚫ N/A |

### Peripherals

| Feature | ESP32-S31 | ESP32-P4 |
|---|---|---|
| GPIO | 🟢 Stable | 🟢 Stable |
| UART / USB Serial-JTAG | 🟢 Stable | 🟢 Stable |
| I2C0/I2C1 | 🟡 Experimental | 🟡 Experimental |
| GPSPI2/GPSPI3 host & target | 🟡 Experimental | 🟡 Experimental |
| I2S/TDM & audio | 🟡 Experimental | 🟡 Experimental |
| SD/MMC | 🟢 Stable | 🟡 Experimental |
| Ethernet | 🟢 Stable | 🟡 Experimental |
| USB gadget / host | 🟡 Experimental | 🟡 Experimental |
| AHB/AXI GDMA | 🟡 Experimental | 🟡 Experimental |
| DMA2D / PPA / JPEG / Camera | 🟡 Experimental | 🟡 Experimental |
| Timers, PWM, and pulse counter | 🟡 Experimental | 🟡 Experimental |
| Analog and sensor blocks | 🟡 Experimental | 🟡 Experimental |
| Watchdog, NVMEM, RNG, and crypto | 🟢 Stable | 🟡 Experimental |
| TWAI/CAN | 🟠 WIP | 🟠 WIP |
| RMT | 🟡 Experimental | 🟠 WIP |

## FAQs

### MMU-flavored MMU?

**TL;DR: hardware translation/permission enforcement, software PT management** 

Despite not having a Sv32 MMU, the P4 does have a flash/PSRAM remapper, which (surprisingly) implements page-based virtual memory translation for the flash/PSRAM PA region. Combined with PMP (Physical Memory Protection), one can implement a MIPS-style, software backed, hardware enforced MM mechanism.

The P4 has two remappers, one for flash and the other for PSRAM. Each remapper has 1024 entries of 64KiB (**ENORMOUS!**) pages[^1], spanning 64MiB in total. Since we care about PSRAM only, this means its maximum VA address range would be a *rather pitiful* 64MiB, compared to 4GiB for Sv32. Subtracting linear mapping (assuming 32MiB PSRAM) for the kernel's use and `vmalloc()` usage, an application would have 28MiB usable VA space. This means that although it is enough for most applications that realistically would run on the P4, anything that allocates a large section of pages (e.g. Go programs) would deplete VA and not run. There's not really a way to bypass this unless we intercept memory access and manually translate the addresses on the fly, which is really bad for performance.

Another difference is that Sv32 is per-hart, while the remapper mapping is shared across two harts. This made SMP more complicated, as two processes can be mapped to the same VA and therefore causing conflicts. It is possible to mitigate this by leveraging PIE (position-independent executables) supported by the `musl` toolchain, by loading executables to different base addresses allocated by the OS, so that parallel processes's VA mapping are less likely to overlap. Overlap can still occur, and in this case, a software arbiter is needed to temporarily pause execution of a program in favor of the other's VA mapping.

For permission control, PMP provides permission management for user code. However, it only has 16 entries (doubled to 32 on the later `v3.x` chips), and doesn't fit the 448 PTEs needed for each process. That's why Linux still has to manage all the PT and PTEs in software, and flush/refill when needed (triggered by a PMP access violation, similar to a page fault). Think the hardware PMP and remapper entries as a TLB. NAPOT PMP entries are also preferred when the mapping allows it, so that contiguous multi-page mapping doesn't consume an absurd amount of PMP and "evicts" PMP entries too frequently. The P4 also has a PMAC builtin per hart, which is Espressif's enhanced[^2] version of the PMP that functions independently. It has 16 entries per core too, so it can be used to offload some of the entries from PMP (which turned out to be very useful on the rev1.3 P4!)

That said, for applications that loads dynamic libraries (like `CPython` when loading modules), there isn't just enough PMP entries to cover all these items. So, for those who seek *ultimate performance*, you can disable all page protection[^3], while keeping the bare minimal (unmapped holes and COW faults) that makes Linux work.  It makes Python almost twice as fast when loading modules on rev1.3 P4, though less noticeable on rev3.2. This option is accessible under `esp32-config` -> Advanced -> Performance -> Disable page permission protection (default off).

[^1]: Later `v3.x` revisions introduced selectable page sizes, but using smaller pages would reduce VA space as remapper entries haven't increased.
[^2]: i guess
[^3]: **Beware that applications CAN overwrite each other's memory under this mode.**

### Vibe-coded? (upstream author's answer)

The upstream author, GrieferPig, wrote this one. I noticed folks on [Hacker News](https://news.ycombinator.com/item?id=49087499) questioning the use of AI-generated code. For transparency:

Yes. I understand the esp32 microcontroller architecture to some extent, but I barely know how to port Linux to other RISC-V platforms. What I did is to tell the agent something like "Go implement an IPC transport that uses a shared SRAM buffer and an IPC interrupt doorbell" or "sdmmc uses designware ip, search esp-idf usage and port the existing Linux driver over." An AI agent on its own would never discover S31's bespoke hardware behavior without my guidance, for example, that the register `mcliccfg` has writable bits, despite esp-idf saying otherwise. However, AI assistance is the direct reason why I am able to progress this fast, and I did learn a lot about kernel development during the process.
