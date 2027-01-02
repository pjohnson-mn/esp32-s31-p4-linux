# S31 project checklist

Waveshare ESP32-S31-Zero N32R32 · Linux 6.18 RC1 · 2 January 2027

## [Rack monitor](../../apps/s31-rack/)

- [x] Reach HEALTHY using separate timed GPIO6 and UDP senders on one physical S31.
- [x] Verify the three unused XIAO inputs show zero edges after switching to INPUT_PULLDOWN. Observed at 799 seconds of controller uptime.
- [x] Implement persistent workers, crash recovery, v4 boot integration and measurement. Exercise emulation, offline boot ordering, repeat installation and rollback.
- [x] Install on the first N32R32 and verify HEALTHY. Record [0.421% combined CPU over 61.74 seconds and 60 KiB summed RSS](../../apps/s31-rack/README.md#first-hardware-results).
- [x] Confirm automatic recovery after a Linux reboot with the XIAO powered.
- [ ] Capture heartbeat and Wi-Fi startup order on hardware. Verify recovery after an AP interruption with the PC disconnected.
- [ ] Verify buffered inputs before independent power cycling. Resolve the solid LED strip and verify pixel order. Start with the XIAO OLED and leave room for a TFT.
- [ ] Confirm each remaining board's storage layout and pin assignment before commissioning it. Run a 24-hour soak.

## [Wi-Fi rack commands](../../apps/s31-rack/README.md#optional-wi-fi-commands)

- [x] Specify [SC01 framing, discovery, confirmation and a public test vector](../../apps/s31-rack/SC01.md).
- [x] Build the optional RV32 service with a separate listener and a local Control Center broker.
- [x] Test the Python client over TCP in emulation and exercise script discovery and actions with the host supervisor. Simulate setup, restart and removal.
- [ ] Verify read-only setup on physical slot 1. Check the real Control Center socket, heartbeat and UDP recovery, delayed Wi-Fi, reboot, and overhead of all five processes.
- [ ] Confirm one allowlisted test script on the board. Verify that other scripts stay read-only. Revert and check the listener closes.
- [ ] Add the XIAO OLED rack overview and two-button menu after the PC test passes. Keep monitoring active during requests.

## [OLED and I²C](../../apps/s31-oled/)

- [x] Confirm GPIO4 and GPIO5 ownership before and after enabling the volatile I²C0 overlay at 100 kHz. Detect the OLED at 0x3c and verify the staircase pattern.
- [x] Record six successful 1,024-byte striped frames in one Python process with 30 pixel bytes per write. Verify short writes work again after longer transfers time out.
- [x] Simulate full and partial OLED updates with the 31-byte message budget.
- [x] Run the monitor on the N32R32 through WSL and [record all 15 transfers](../../apps/s31-oled/README.md#first-hardware-run). The full frame took 314.7 ms. Partial updates averaged 67.8 ms.
- [ ] Confirm the physical panel goes dark after the final two-second hold. Test manual display-off after an interrupted run.
- [x] Host-test the [OLED speed comparison](../../apps/s31-oled/README.md#compare-100-and-400-khz) with fixed frames, matching packet streams and simulated recovery.
- [ ] Run the paired 100 and 400 kHz test on the N32R32. Record both medians and ranges, check the screen visually and confirm the restored 100 kHz bus.

- [ ] Investigate intermittent long transfers. Log write index, message size, elapsed time and IRQ changes before proposing a kernel fix.
- [ ] Design limited device access before integrating with the unprivileged Control Center account.

## [TinyStories and Story Lab](../../apps/README.md)

- [x] Run both CLI stories on the N32R32. The 40-token default matched the reference. The 96-token robot story matched a seeded emulator replay.
- [x] Verify the browser apps under RV32 emulation, including streaming, Stop, repeated requests and phone layouts. Test standalone deployment with simulated board storage.
- [ ] Check RAM before and after the CLI run and confirm temporary file cleanup.
- [ ] Check the PC-hosted interface on RC1, including repeated generation and cleanup after Ctrl+C.
- [ ] Verify board hosting on port 8081 after closing PowerShell. Test from another device and compare app CPU, core activity, memory and throughput with the CLI.
- [ ] If using Control Center, stop the standalone copy first. Verify managed startup and reboot behavior.

## Current focus · Persistent startup

- [x] Confirm the RC1 tag contains S47ntpd and S95userapp. Prepare `s31-boot.py` for the existing idle-fix supervisor.
- [x] Test setup and rollback with simulated mounts, both init scripts with a stub process launcher, and the host supervisor handshake over socket pairs. Check custom hooks, permissions, repeated setup, missing storage and offline launch.
- [x] Add setup, verification, flash survival and recovery to the owner’s manual and Noob Guide.
- [x] First live status showed NTP enabled and running, the supervisor running, the stock user app disabled and zero Auto policies. The original permission checks failed because RC1 lacks the `stat` command.
- [x] Replace both checks with numeric `ls -ldn` checks in `s31-boot.py` v2. Test setup, start and rollback with `stat` unavailable.
- [x] Run v2 status and enable on the N32R32. Both checks passed. NTP remained enabled, the user app changed from disabled stock to enabled `s31-boot`, and the Auto policy count was zero.
- [x] Reboot without the PC launcher. The offline hook received the cc1 reply with Python ready. One supervisor and ntpd were running. UTC still showed 1970.
- [x] Confirm profile 0 was temporarily disabled after deauthentication. One manual selection restored WPA, IPv4 and the default route with the existing DHCP client. All five gateway pings succeeded. Both service PIDs stayed unchanged.
- [x] Verify delayed clock recovery. The configured NTP name resolved and both pings returned. UTC advanced to 2026-12-31 01:50:12 without manually restarting NTP.
- [x] Confirm SSH access after offline startup and manual Wi-Fi recovery. The control socket was present, both PIDs were unchanged and the clock was correct.
- [x] Implement optional boot retries in s31-boot.py v3. Simulate link recovery, guard conditions, three-attempt limit, RAM logging and rollback to the exact v2 hook.
- [x] Verify v3 live IPv4, wifi-on and automatic recovery on reboot. The first retry was accepted at 96.00 seconds of uptime. WPA was confirmed at 139.44 seconds. The board had IPv4, a correct UTC reading, a supervisor reply and Python ready.
- [ ] Confirm local time using plain `date`. The boot helper and `date -u` display UTC by design.
- [ ] Check the v3 post-reboot SSH status for one supervisor PID with the PC launcher closed.
- [ ] Verify the PC browser session after delayed Wi-Fi recovery. Check for the original supervisor PID and a separate relay while connected.
- [x] Package s31-heartbeat.zip for Control Center. Verify the UID guard and test supervisor policy persistence, duplicate rejection and cleanup on a Linux host.
- [x] Run the Python heartbeat manually on RC1. Five beats over 40 seconds showed UID 61031, PID 333, parent 298 and started_at=7013s throughout.
- [x] Check the running heartbeat with the PC launcher closed. USB showed one supervisor (298) and the original Python PID (333), UID 61031. Live logs resumed on reconnect.
- [x] Record a memory sample during the disconnect. The one-thread Python process showed 5,664 KiB RSS and the board reported 19 MiB available.
- [ ] Measure heartbeat CPU use and compare available memory with the app stopped and running under similar conditions.
- [x] Test Auto on the physical N32R32. The owner confirmed the Python heartbeat was running after reboot.
- [ ] Record the post-boot heartbeat PID from USB. Open Control Center without pressing Start. Verify the same PID, an increasing count and only one heartbeat process on this boot.
- [ ] Repeat from cold power-on after clean shutdown. Clear Auto and stop the test app afterward.
- [ ] At the next planned compatible update, verify both partitions, the boot receipt and clock before reconnecting.

## CPU and connectivity

- [x] Move the [telemetry dashboard](../../apps/s31-dashboard/) into the app catalog. Verify both build paths, HTTP, JSON and browser controls on a Linux host.
- [x] Identify the Control Center idle loop and verify the corrected supervisor sleeps after disconnect. The board showed 0% in the sampled rows.
- [x] Confirm the Windows watcher can use ping and SSH while port 8080 is closed. Confirm NTP synchronized once.
- [x] Record the connected 36.45% baseline and the separate dashboard measurements in section 6 of the Noob Guide.
- [x] Trace the local S31 timer path and prepare s31-baseline.py for RC1. Linux host checks passed.
- [x] Run RC1 on the pinned mesh AP. Channel 11 at −43 dBm, 36.38% reported non-idle, roughly 100 high-resolution timer events/s on each core. CPU0 took 15.1% longer than CPU1 for identical work.
- [x] Reproduce the difference over USB. Across 60.47 seconds CPU0 reported 86.79 accounting ticks/s and CPU1 reported 98.03.
- [x] Run s31-accounting.py on the pinned AP. CPU0 averaged 86.6 ticks/s at rest, 99.1 during its own job and 83.45 during CPU1’s job. CPU1 used 15.6% less elapsed time for the 8 MiB test (7.415 s vs 8.790 s). The cause remains open. See section 6 of the Noob Guide.
- [ ] Defer the 11 → 1 → 11 comparison to a controlled test AP. This mesh permits AP pinning only.
- [ ] Compare default scheduling with CPU1 affinity on a real CPU-heavy application before changing any defaults.
- [ ] Resume the watcher and review a longer log for SSH failures and recovery.
- [x] Review the updated tools and redacted guides for publication on the development branch.

## 2 · Control Center

- [x] Move [Control Center](../../apps/s31-control/), its examples and instructions into the app catalog. Keep the previous launcher paths available.
- [x] Reuse the dashboard’s telemetry, diagnostics and browser charts. Keep port 8080 unchanged.
- [x] Implement the C supervisor, SSH command channel and local browser session.
- [x] Add Python and shell apps, ZIP import, file management, syntax highlighting and edit conflict detection.
- [x] Add managed start, stop and restart, startup policies, failure retries and bounded application logs.
- [x] Add CPU and RSS by process, network diagnostics and a kernel log view.
- [x] Exercise host builds, HTTP access checks, app execution, failure paths, saved policies and offline UI logic.
- [x] Run Control Center on the physical RC1 board.
- [ ] Record the RV32 executable size. Target under 500 KiB.
- [ ] Finish reviewing the live layout and all seven tabs.
- [ ] Upload examples/heartbeat.sh. Verify repeated log output and UID 61031. Confirm stop, restart and removal.
- [ ] Review and import examples/memory.zip. Verify that the RC1 Python wrapper works after dropping privileges.
- [ ] Verify Auto after a supervisor shutdown and relaunch. Confirm there are no duplicate jobs.
- [ ] Measure idle and active CPU for 60 seconds each. Compare supervisor peak RSS, the separate SSH relay and free RAM. Targets are under 1% idle CPU and under 2 MiB for the supervisor. The old dashboard’s 0.10% is a separate measurement.
- [ ] Test recovery after SSH loss and board reboot. Check that the original dashboard and other files still work.
- [ ] Consider a dedicated application data directory and a recovery plan for network settings after the live review.

## 1 · Hardware discovery

- [x] Inspect the saved Linux source for the Waveshare board and inherited SoC definitions.
- [x] Implement read-only inventory in the Hardware tab and as a standalone SSH command.
- [x] Test incomplete inventory, absent paths, disabled device-tree nodes and reserved GPIO decoding with fixtures.
- [ ] Export s31-hardware-*.json from the running S31. Confirm the model, kernel, console, completion flag and any unreadable paths.
- [ ] Compare the exported GPIO ranges and controller status with the source notes below. Inspect the exact RC1 kernel configuration for any missing driver or userspace interface.
- [ ] Cross-check the board schematic and active line consumers before any output test. Preserve USB recovery, boot straps, flash, PSRAM and console connections.
- [ ] Choose a verified free line for an input-only test. Verify GPIO events before testing outputs. Do not enable buses or change the boot image as part of discovery.

### Source clues to verify on RC1

The saved test32 source tree for Linux 8b172cef includes esp32s31-waveshare-zero.dts, esp32s31-generic.dtsi, esp32s31-wroom-3.dtsi and esp32s31.dtsi. This snapshot predates the final split-storage layout. The live device tree and kernel configuration take precedence.

| Interface | Finding in the saved source |
| --- | --- |
| GPIO | The pin controller reserves 26–32 for flash, 33–34 for USB Serial/JTAG and 58–59 for UART0. Other lines still need ownership and routing checks. |
| I²C | i2c0 and i2c1 default to disabled. The enabled ana_i2c regulator serves internal analog functions. |
| SPI | Both general-purpose controllers, gpspi2 and gpspi3, default to disabled. |
| UART | UART0 and USB Serial/JTAG are enabled. UART1–3 default to disabled. The existing project notes identify ttyGS0 and ttyS0 as login consoles. |
| PWM and ADC | Both LEDC blocks and the ADC node default to disabled. |
| Timers | The generic board enables systimer. The two GPTimer nodes default to disabled. |
| Interrupts | The pin controller declares an aggregate GPIO interrupt. Verify driver support for edge events from userspace. |

## Later

- [ ] 3 · Design C and Python peripheral APIs using confirmed Linux interfaces.
- [ ] 4 · Build automation triggers, conditions and actions with a simulation mode.
- [ ] 5 · Verify the three 16 MiB boards and their storage layouts before cluster management.
