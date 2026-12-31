# Story Lab on the ESP32-S31

[All S31 apps](../README.md) · [Owner’s manual](../../guides/s31/OWNERS_MANUAL.md)

The S31 runs the transformer, serves the entire interface, streams output and measures performance. The browser renders the page and graph. After installation the Windows PC can be shut down. There are no CDNs, cloud calls, accounts, cookies, history files or conversation state.

**Network exposure** · This service listens on all IPv4 interfaces on TCP 8081 over plain HTTP. Anyone with network access can use it, read the live resource metrics and interrupt the current generation. Prompts and responses travel unencrypted. Use a trusted network, avoid sensitive text and keep the port off the public internet.

## Install from Windows

Use a Waveshare S31-Zero N32R32 running RC1, Python 3.9 or later and Windows OpenSSH. The installer needs the board’s previously verified SSH host key. Close the old PC Story Lab launcher with Ctrl+C if it is open. Other dashboards can stay up.

Start in PowerShell at the [repository root](../README.md#get-the-apps). If you are already in `apps/s31-story-board`, start at the `$py` line.

```powershell
Set-Location .\apps\s31-story-board -ErrorAction Stop
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$Board = Read-Host "Current S31 IPv4 address"
& $py .\deploy.py $Board install
```

Enter the SSH password in PowerShell. The installer checks the RC1 JFFS2 storage mount, trusted directories, 2 MiB free storage for a new install and 6 MiB available RAM for startup. It checks SHA-256 locally and remotely and installs a single 1,123,088-byte file at `/mnt/apps/s31story`. It refuses to overwrite an existing different file. Use a trusted package since checksums only detect damage.

The program drops to UID 61032 and starts in the background. After SSH exits the installer checks `/status`, opens the board address and exits. To print the URL without opening a browser, add `--no-browser`. Close PowerShell and try the same address from another device with a route to the board. To reopen the page from Windows use the following in the same directory with the board variable set.

```powershell
Start-Process "http://${Board}:8081/"
```

The executable survives a normal reboot. Standalone mode requires `start` after reboot. The installer makes no changes to firmware, Wi-Fi, firewall, startup hooks, Control Center or other applications. The optional supervised mode below supports unattended startup.

![Story Lab browser interface in RV32 emulation](preview.png)

*Emulator preview. Hardware measurements will differ.*

## First run

1. Choose **Examples → Lily · 40-token test** and **Generate**. Expect the five-token prompt, seed 0 and the same 40 tokens ending in “a big, red ball.”
2. Choose **Examples → Little robot** and generate again. The example uses seed 2236182566, 96 new tokens, temperature 0.80 and top K 12. The last words should be “They were terrible”.
3. Set the limit to 256. Try **Stop** during generation. Run Lily again to verify that each story starts fresh.
4. Check the new CPU and memory readings. Compare idle values with a longer story. A first reading can be blank while the board gathers the next sample.

Use a single line with up to 160 printable ASCII characters. Leave the prompt empty for the model to start. Generate 1 to 256 new tokens. **Sample** uses the top K choices (1 to 64) with temperature 0.05 to 2.00. **Random** picks a new seed. Uncheck it to reuse a seed (1 through 4294967295). **Greedy** uses seed 0. **Copy** copies the entire story, including the colored prompt. If your browser restricts clipboard access on HTTP, select and copy manually. **Clear** removes the current display. **Reset** restores the initial input settings.

One generation runs at a time across all devices. A second browser can refresh to see that the board is busy. An independent request does not inherit the previous story. The board clears the used attention cache between stories. A browser can retain its display until cleared or closed.

## Live measurements

- **Tokens / sec** averages decoding after the first token. The graph shows up to eight recent token intervals. Tokens may be pieces of words.
- **First token** includes the model’s prompt processing. **Elapsed** is timed on the S31, including its streaming work. It excludes model deployment and the browser’s final rendering.
- **App** uses the server process CPU clock. 100% means one full core. **CPU 0** and **CPU 1** use Linux per-core tick deltas for all activity, including interrupts, excluding idle and I/O wait. These different counters can disagree on RC1. Do not add the three percentages together.
- **RAM available** shows Linux MemAvailable and MemTotal. **App RSS** shows resident memory and **Peak RSS** shows the highest reported resident size since this process started. RSS includes resident file-backed pages. It is not the size of the uploaded file.
- Measurements are sampled about once a second during active generation. A visible idle page polls every three seconds. Unavailable values display a dash. The board sleeps waiting for sockets when there are no clients.

## Manage from PowerShell

Run one command at a time in this app folder.

```powershell
& $py .\deploy.py $Board status
& $py .\deploy.py $Board stop
& $py .\deploy.py $Board start
```

To remove the matching installed binary and stop the standalone process, run `& $py .\deploy.py $Board remove`. Keep this version of the app folder until removal. For an update, remove the current version with its own installer first. Stop and disable any managed launch first.

## Optional Control Center management and boot

Connect to [Control Center](../s31-control/) and use one launch method at a time. The included [story-lab-control.zip](story-lab-control.zip) is the small Control Center package for the already installed executable.

1. Verify standalone mode first. Stop it with `& $py .\deploy.py $Board stop`.
2. In Control Center, use **Applications → Import ZIP** and select `story-lab-control.zip`. Review the shell wrapper and install it. Auto and Retry default to off.
3. Start `story-lab.sh`. Open the same board URL on port 8081. Expect UID 61031 in managed mode. If the executable cannot be reached, check `ls -ld /mnt /mnt/apps /mnt/apps/s31story` over USB. Keep restrictive permissions in place and use standalone mode if necessary.
4. For automatic startup, enable **Auto** after a successful managed test. With the existing Control Center boot hook, this starts Story Lab whenever the supervisor launches. The service binds even if DHCP is delayed. Recheck the address after boot.
5. To switch back, clear Auto, stop the managed app in Control Center and run the standalone start command. Remove the shell wrapper separately if desired. The deploy tool refuses to kill the managed UID.

## Troubleshooting and source

If the HTTP check fails, check `pidof s31story`, `netstat -ant | grep 8081`, `ip -4 addr show wlan0`, `free -m` and `df -k /mnt` over USB. If the app is listening but a device cannot connect, check VLAN routing and Wi-Fi isolation. A refused port or unreachable device may be a network issue even after a successful upload. Avoid starting a second copy. For a foreground diagnostic with both launch methods stopped, run `/mnt/apps/s31story` on USB and use Ctrl+C to stop.

The prebuilt static RV32IMAFC ILP32 Linux executable embeds the model, tokenizer, HTML, CSS, JavaScript and SVG. The binary runs from persistent flash. Only the browser view and generation state are transient. No compiler or additional board packages are required. To rebuild after editing source, run `python3 build.py` in Debian WSL with the RC1 compiler or set S31_CC to its full path. The packaged build used Zig 0.14.1 with `-target riscv32-linux-musl -mcpu=generic_rv32+m+a+f+c -mabi=ilp32 -static` and the flags in build.py.

The RV32 server passed QEMU browser and API tests including both examples. The deployment workflow was tested with simulated board storage and identity checks. The new server, physical board metrics and optional managed startup await verification on hardware.

Based on Andrej Karpathy’s [llama2.c](https://github.com/karpathy/llama2.c/blob/master/doc/stories260K.md) and [TinyStories weights and tokenizer](https://huggingface.co/karpathy/tinyllamas/tree/0bd21da7698eaf29a0d7de3992de8a46ef624add/stories260K). See LICENSE for the MIT notice.
