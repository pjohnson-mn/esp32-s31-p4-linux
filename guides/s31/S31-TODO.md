# S31 project checklist

Waveshare ESP32-S31-Zero N32R32 · Linux 6.18 RC1 · 29 December 2026

The next milestone is the first live Control Center run. Keep the existing read-only dashboard available for comparison. Run the two stages in the order below. Use this checklist to record results. Keep device identifiers, local paths and raw logs private.

## 2 · Control Center

- [x] Reuse the dashboard’s telemetry, diagnostics and browser charts. Keep port 8080 unchanged.
- [x] Implement the C supervisor, SSH command channel and local browser session.
- [x] Add Python and shell apps, ZIP import, file management, syntax highlighting and edit conflict detection.
- [x] Add managed start, stop and restart, startup policies, failure retries and bounded application logs.
- [x] Add CPU and RSS by process, network diagnostics and a kernel log view.
- [x] Exercise host builds, HTTP access checks, app execution, failure paths, saved policies and offline UI logic.
- [ ] Build with the RC1 compiler in Debian WSL. Record the RV32 executable size. Target under 500 KiB.
- [ ] Run the Windows installer. Verify SSH authentication, Unix socket creation, the live browser layout and all seven tabs.
- [ ] Upload examples/heartbeat.sh. Verify repeated log output and UID 61031. Confirm stop, restart and removal.
- [ ] Review and import examples/memory.zip. Verify that the RC1 Python wrapper works after dropping privileges.
- [ ] Check that a running job survives a PC disconnect. Verify Auto after a supervisor shutdown and relaunch. Confirm there are no duplicate jobs.
- [ ] Measure idle and active CPU for 60 seconds each. Compare supervisor peak RSS, the separate SSH relay and free RAM. Targets are under 1% idle CPU and under 2 MiB for the supervisor. The old dashboard’s 0.10% is a separate measurement.
- [ ] Test recovery after SSH loss and board reboot. Check that the original dashboard and other files still work.
- [ ] After a live review, consider automatic supervisor startup at board boot, a dedicated application data directory and a recovery plan for network settings. Boot scripts and network credentials are untouched in this version.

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
