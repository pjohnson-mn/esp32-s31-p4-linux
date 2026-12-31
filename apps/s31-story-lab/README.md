# S31 Story Lab

[All S31 apps](../README.md) · [Owner’s manual](../../guides/s31/OWNERS_MANUAL.md)

Story Lab is a local browser interface for the TinyStories 260K transformer on a Waveshare ESP32-S31-Zero N32R32 running RC1 Linux. The PC serves the page and carries requests over SSH. The board runs the model and measures each token. The weights upload once per launcher run.

## Launch from Windows

Open PowerShell using the Windows profile that already has a verified SSH host key for the S31. Check a new fingerprint against `s31-ssh status` on the USB console before trusting it.

Start in PowerShell at the [repository root](../README.md#get-the-apps). If you are already in `apps/s31-story-lab`, start at the `$py` line.

```powershell
Set-Location .\apps\s31-story-lab -ErrorAction Stop
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$Board = Read-Host "Current S31 IPv4 address"
& $py .\story-lab.py $Board
```

Enter the SSH password in PowerShell. Keep that window open and use the private link printed there if the browser does not open automatically. Ctrl+C in PowerShell closes the launcher. Closing a browser tab leaves the launcher running.

Use Python 3.9 or newer, Windows OpenSSH and a current Edge, Chrome or Firefox. No pip packages, WSL build, internet connection, firmware changes or other dashboards are necessary. Keep the app folder intact. Run the launcher on Windows. The current Control Center importer accepts one Python or shell script up to 64 KiB. The native model executable alone exceeds 1 MiB.

![Story Lab browser interface in RV32 emulation](preview.png)

*Emulator preview. Hardware measurements will differ.*

## Generate a story

- Choose **Examples → Lily · 40-token test** and click **Generate**. Verify the first paragraph about Lily and the red ball against the CLI result. Expect five prompt tokens, seed 0 and 40 generated tokens.
- **Examples → Little robot** uses 96 new tokens, temperature 0.80, top K 12 and seed 2236182566. It should reproduce the CLI story ending in “They were terrible”. Set the limit to 256 to continue from the same beginning.
- Use any printable ASCII story opening up to 160 characters, including an empty prompt. Press Enter or click **Generate**. The model sometimes repeats words or ends in mid-sentence.
- **Sample** chooses among the top K tokens (1–64). Higher temperature increases variation (0.05–2.00). Random picks a fresh seed each run. Uncheck it to reuse the latest seed or enter 1–4294967295. **Greedy** always picks the most likely token and uses seed 0.
- **Stop** asks the S31 to finish at the next token boundary. **Copy** copies the prompt and story. **Clear** removes the displayed output and metrics. **Reset** restores the initial generation controls. Only one generation can run at once.

## What the numbers mean

The colored prefix is the prompt. The count includes only generated tokens, which can be parts of words. The board reports elapsed milliseconds from its monotonic clock. The first-token measurement includes processing the prompt. The elapsed value includes streaming writes. Both exclude login, upload and browser rendering. The large rate is the average after the first token. The graph shows the latest rate over up to eight token intervals. With fewer than two tokens there is no rate.

The CLI on one physical board measured 15.98 tokens/s on Lily and 16.23 on the robot story. These are comparison points for the separate Web UI build. The Web UI passed RV32 emulation and browser checks. Physical Web UI results are pending.

## Privacy and operation

The local Python server binds to 127.0.0.1 on a random port. Its private link includes a random access key. Keep that link private. The only board connection is SSH. The launcher and UI create no accounts, conversation history, cookies, analytics, prompt logs or saved settings. Each prompt starts at position zero, with no previous text included. The runtime clears its attention caches after each run. Browser history can contain the local URL, and copied text goes to the system clipboard.

The launcher checks the file digest locally and on the board, then starts the model from a temporary RAM file as root. The program drops to UID 61031 before it accepts any prompts. The launcher checks the UID. Never run an untrusted executable. A checksum detects corruption but does not authenticate a publisher. Ctrl+C normally removes the temporary file and releases the model. A failed connection can leave a temporary file until reboot. No autostart or flash changes are made.

If SSH fails, confirm the current address and known host key. If the launcher reports a memory or temporary mount issue, check `free -m`, `cat /proc/mounts`, and `df -k /tmp /run` over USB. Leave normal mount permissions intact. Allow 6 MiB available memory and 2 MiB free in an executable tmpfs. Restart the launcher after an SSH outage. To report a problem, provide the PowerShell message, omitting addresses and the private link.

## Source

The prebuilt `storylab` is a static RV32IMAFC Linux executable with ILP32 calls. For an optional rebuild in Debian WSL, run `python3 build.py` with the RC1 Buildroot compiler or set S31_CC to its full path. The packaged binary used Zig 0.14.1 as the C compiler with `-target riscv32-linux-musl -mcpu=generic_rv32+m+a+f+c -mabi=ilp32 -static` and the flags in build.py. Different compilers can produce different hashes. The binary uses its own framed protocol and cannot replace the CLI executable.

Based on Andrej Karpathy’s [llama2.c](https://github.com/karpathy/llama2.c/blob/master/doc/stories260K.md) and [TinyStories weights and tokenizer](https://huggingface.co/karpathy/tinyllamas/tree/0bd21da7698eaf29a0d7de3992de8a46ef624add/stories260K). See LICENSE for the MIT notice. The model and tokenizer files are included for offline rebuilds.
