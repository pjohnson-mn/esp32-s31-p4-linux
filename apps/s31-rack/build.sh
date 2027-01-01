#!/bin/sh
set -eu
cd "$(dirname "$0")"
set -- -std=gnu11 -Os -Wall -Wextra -Werror -ffreestanding -fno-stack-protector -fno-pie -nostdlib -static -s -mno-relax -Wl,-e,_start,-z,noexecstack rack.c -o s31-rack.bin
if [ -n "${ZIG:-}" ]; then
    inc=$("$ZIG" env | sed -n 's/^ *"lib_dir": "\(.*\)",$/\1/p')/libc/include
    [ -d "$inc/any-linux-any" ] || { echo 'Use Zig 0.14.1' >&2; exit 1; }
    "$ZIG" cc -target riscv32-linux-musl -mcpu=generic_rv32+m+a+c -mabi=ilp32 \
        -isystem "$inc/riscv-linux-any" -isystem "$inc/any-linux-any" "$@"
else
    "${S31_CC:-riscv32-esp-linux-musl-gcc}" -mabi=ilp32 -msmall-data-limit=0 "$@"
fi
sha256sum s31-rack.bin > SHA256SUMS
