# S31 OLED status monitor

[All apps](../README.md) · [Hardware checklist](../../guides/s31/S31-TODO.md) · [Owner’s manual](../../guides/s31/OWNERS_MANUAL.md#hardware-discovery)

Run a short Python demo on a Waveshare ESP32-S31-Zero N32R32 running RC1 Linux. It shows CPU busy time across both cores, RAM in use and uptime. It draws the title once and updates the changed portions of the three rows every two seconds. After 15 frames the panel turns off. There is no installation or boot change.

![Simulated 128 by 64 OLED with S31 Linux above CPU and RAM bars and uptime](preview.png)

The preview uses simulated values and the fixed yellow and cyan bands of the test panel. The board has passed the wiring, staircase and striped frame tests. The [first hardware run](#first-hardware-run) completed all 15 monitor updates.

## Run with the display already working

Use a dedicated 128×64 I²C SSD1306 module with an internal charge pump, at address `0x3c` on `/dev/i2c-0`. Stop other writers first. The RC1 device is accessible only to root. Review [oled.py](oled.py) before streaming it over an existing [verified SSH connection](../../guides/s31/OWNERS_MANUAL.md#windows-ssh). From the checkout root, choose the shell where you already have a verified board key.

**WSL or Linux**

```bash
read -rp "Current S31 IPv4 address: " BOARD
ssh -T -o StrictHostKeyChecking=yes "root@$BOARD" 'python3 -B -u -' < apps/s31-oled/oled.py
```

**Windows PowerShell**

```powershell
$Board = Read-Host "Current S31 IPv4 address"
Get-Content -Raw .\apps\s31-oled\oled.py | ssh -T -o StrictHostKeyChecking=yes "root@$Board" "python3 -B -u -"
```

The source goes to Python on the board through standard input. Leave the session open for about 30 seconds plus startup and rendering. The first report should show `writes=36 data=1024 bytes`. Later frames report the changed rectangle sizes and transfer times. Times include preparing the writes and exclude initial setup, drawing, sleep and SSH startup. CPU busy excludes idle and I/O wait. RAM use is based on MemAvailable. After 99 hours the clock switches to days and hours.

If interrupted and the display stays on, wait for the writer to stop. Use the command for the same shell.

**WSL or Linux**

```bash
ssh -T -o StrictHostKeyChecking=yes "root@$BOARD" 'python3 -B - --off' < apps/s31-oled/oled.py
```

**Windows PowerShell**

```powershell
Get-Content -Raw .\apps\s31-oled\oled.py | ssh -T -o StrictHostKeyChecking=yes "root@$Board" "python3 -B - --off"
```

The app needs Python 3 with fcntl on the board. No third-party Python packages, Control Center, dashboard or compiler are required. Keep the root-only permissions. The current Control Center app account cannot write to this device.

## First connection or after a reboot

With power disconnected, check the module’s labels and its 3.3 V supply and logic compatibility. Use common ground, VCC to 3V3, SDA to GPIO4 and SCL to GPIO5. Both signals need pull-ups to 3.3 V. Check for pull-ups on the module. See the [board pinout](https://docs.waveshare.com/ESP32-S31-Zero). Do not use the default I²C0 route for this wiring.

On the board, inspect `esp32-overlay status`, `esp32-overlay describe i2c0` and `gpioinfo`. If I²C0 is already active on the intended pins at 100 kHz, skip the apply command. If another device uses either line, stop. With both lines available and the overlay inactive, run this at the S31 shell.

```sh
esp32-overlay apply i2c0 i2c0.sda=4 i2c0.scl=5 clock-frequency=100000 --volatile
```

Confirm the **current** route shows SDA 4 and SCL 5, and `i2cdetect -l` lists the S31 adapter as bus 0. Only on this dedicated OLED bus, run `i2cdetect -y 0 0x3c 0x3d`. Proceed only if the known OLED answers at 3c. The address alone cannot identify a display. If there is no adapter, check `dmesg | tail -30` before retrying.

The overlay lasts until reboot. RC1 warns that removing an overlay can leak device-tree property memory. Avoid repeatedly removing and reapplying it. Power down before rewiring.

## First hardware run

The N32R32 completed all 15 frames over SSH from WSL at 100 kHz. The first frame filled the panel. The next 14 updated only the changed portions of each row.

| Update | Writes | Pixel bytes | Transfer time |
| --- | ---: | ---: | ---: |
| First frame | 36 | 1,024 | 314.7 ms |
| Mean of frames 2–15 | 6.5 | 95.7 | 67.8 ms |

On average, partial updates sent 90.7% fewer pixel bytes and took 78.5% less transfer time than the initial draw. The byte count excludes commands and control bytes. The timer includes comparing the buffers and preparing the packets. The demo sleeps two seconds after each update.

Frame 14 took 144.9 ms. Five other updates with the same 7 writes and 118 pixel bytes took 61.5–75.2 ms. All succeeded. A single run cannot tell us what caused the delay.

<details>
<summary>Review all 15 measurements</summary>

| Frame | Writes | Pixel bytes | Transfer (ms) |
| ---: | ---: | ---: | ---: |
| 1 | 36 | 1024 | 314.7 |
| 2 | 8 | 154 | 73.5 |
| 3 | 4 | 30 | 44.7 |
| 4 | 7 | 118 | 66.5 |
| 5 | 7 | 118 | 75.2 |
| 6 | 8 | 142 | 71.9 |
| 7 | 7 | 118 | 61.5 |
| 8 | 4 | 30 | 48.2 |
| 9 | 4 | 30 | 32.6 |
| 10 | 7 | 118 | 67.6 |
| 11 | 10 | 152 | 88.9 |
| 12 | 4 | 30 | 38.7 |
| 13 | 7 | 118 | 71.1 |
| 14 | 7 | 118 | 144.9 |
| 15 | 7 | 64 | 63.5 |

</details>

## Why 30 data bytes

At 100 kHz the S31 completed six full frames of stripes with 30 bytes of pixels per write plus the OLED control byte. The measured times were 272.9, 314.9, 283.1, 301.2, 297.6 and 297.4 ms. The mean was 294.5 ms. A 65-byte write worked once in the shell but a frame using that size timed out. The failing write in the frame was not recorded. The maximum reliable size remains unknown.

The first draw sends a window command and 35 data packets. Later updates address only the changed column span in each 16-pixel row. On transfer errors the demo stops. Check the overlay, address, wiring and pull-ups. The cause of the long-write failures remains open.

For a host test, run `python3 test_oled.py` in this folder. It reconstructs display RAM from the emitted packets and checks the result against each full frame without opening a device.
