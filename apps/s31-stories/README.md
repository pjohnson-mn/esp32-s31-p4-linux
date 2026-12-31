# TinyStories for the ESP32-S31

[All S31 apps](../README.md) · [Owner’s manual](../../guides/s31/OWNERS_MANUAL.md)

A small story generator for the Waveshare S31-Zero N32R32 running RC1 Linux. The PC transfers a program and displays its output. The board tokenizes the prompt and runs all five transformer layers for each step. No model server, Python on the board, compiler, or external API is required.

## First run from Windows

Use a Windows account with a verified SSH host key for the board. For a new key, confirm the fingerprint with `s31-ssh status` on the USB console before trusting it.

Start in PowerShell at the [repository root](../README.md#get-the-apps). If you are already in `apps/s31-stories`, start at the `$py` line.

```powershell
Set-Location .\apps\s31-stories -ErrorAction Stop
$py = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
$Board = Read-Host "Current S31 IPv4 address"
& $py .\s31-stories.py $Board
```

Use the board’s SSH password when asked. The executable contains the weights and tokenizer. Wait for the upload and the first tokens. The launcher checks the default 40 generated tokens against this reference, including punctuation.

> Once upon a time, there was a little girl named Lily. She loved to play outside in the park. One day, she saw a big, red ball.

Look for `generated=40` and `PASS`. A token can be part of a word. The program stops at the token limit even midway through a sentence.

## Play

```powershell
& $py .\s31-stories.py $Board --prompt "Once upon a time, a little robot" --tokens 96 --seed 2236182566
& $py .\s31-stories.py $Board --prompt "The tiny computer wanted to" --tokens 96 --random
```

Use a short story opening in printable ASCII, up to 160 characters. Seed 0 always picks the highest scoring next token. A seed from 1 to 4294967295 samples from the top 12 choices at temperature 0.8. The random option prints a seed you can reuse. A run generates at most 256 new tokens and may end sooner. This tiny model often repeats itself, changes names or invents words. Use it for play.

The program ends after each request. Press Ctrl+C to interrupt it. The launcher normally removes the temporary file when the program exits.

## Reading the benchmark

- `first_ms` measures from the first model evaluation through selection of the first new token, including prompt processing.
- `elapsed_ms` measures inference including streaming writes, excluding SSH login, transfer and checksum verification.
- `decode_tok_s` measures tokens after the first divided by time since the first. It is omitted for fewer than two tokens or a zero interval.
- The timer uses Linux CLOCK_MONOTONIC. NTP changes do not affect the interval. For comparison, use the same prompt, token count, seed and background load. Pause dashboard refresh while measuring.

## What the launcher changes

Each run uploads a fresh copy by OpenSSH to a unique file in executable tmpfs at /tmp or /run. It checks for a RISC-V 32-bit kernel, at least 6 MiB of available RAM and 2 MiB free in that filesystem. It checks SHA-256 locally and on the board before execution. Use a trusted copy of the package. A digest detects damage, and does not authenticate a publisher.

The SSH session uses root for staging. The executable clears supplementary groups and switches to GID and UID 61031 when launched as root. It stays single-threaded. No service, firewall, flash partition, boot hook or app policy is changed. Normal exit and handled shell interruptions remove the temporary file. A hard disconnect can leave it in RAM until reboot. No need to stop the heartbeat or start the web dashboard.

If the launch fails, capture the exact message. Check `uname -m`, `free -m`, `cat /proc/mounts`, and `df -k /tmp /run` over USB. Keep the standard mount permissions. For an illegal instruction or unexpected exit, capture `dmesg | tail -20`. Redact addresses and identifiers before sharing. If the default text differs, save the output and timing for comparison.

## Implementation and rebuild

The included static Linux ELF targets RV32IMAFC with the ILP32 calling convention. The model, token strings and rotation table are read-only in the executable. The key and value caches together use 640 KiB at 512 positions. There is no dependency on a board libc. A polynomial handles exponentials and the tokenizer accepts ASCII prompts. For source rebuilds run `python3 build.py` in Debian WSL with the RC1 compiler. Set S31_CC to the full path to the matching GCC if your Buildroot output has moved. This regenerates the executable and SHA256SUMS. The prebuilt version used Zig 0.14.1 as a C compiler with `-target riscv32-linux-musl -mcpu=generic_rv32+m+a+f+c -mabi=ilp32 -static` via a wrapper and the same build.py. Different compilers may produce different binary hashes.

The prebuilt RV32 file ran under QEMU with double precision disabled. Eight greedy 40-token tests matched the output of the upstream C reference on the host. The physical N32R32 matched the default 40-token story with a 236 ms first token, 2.676 seconds total and 15.98 tokens/s after the first. The 96-token robot story with seed 2236182566 ran at 16.23 tokens/s after the first token. You can repeat the default check with `qemu-riscv32 -cpu rv32,d=false ./s31stories` on a Linux PC with QEMU user mode.

## Credits

- Andrej Karpathy, [llama2.c](https://github.com/karpathy/llama2.c/blob/master/doc/stories260K.md). Reference run.c SHA-256 `9c4f2d5c6ae01b71726d1cc37530d71e60bff0ec7cc012565f16a43c1ca658bd`.
- [TinyStories checkpoint and tokenizer](https://huggingface.co/karpathy/tinyllamas/tree/0bd21da7698eaf29a0d7de3992de8a46ef624add/stories260K) by Karpathy. Both original files are provided to rebuild offline. See LICENSE for the MIT notice.
