#!/bin/sh
set -eu
cd "$(dirname "$0")"
ZIG=${ZIG:-zig}
[ "$("$ZIG" version)" = 0.14.1 ] || { echo "Requires Zig 0.14.1" >&2; exit 1; }
inc=$("$ZIG" env | sed -n 's/^ *"lib_dir": "\(.*\)",$/\1/p')/libc/include
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
"$ZIG" build-obj auth.zig -target riscv32-freestanding -mcpu=generic_rv32+m+a+c -O ReleaseSmall -femit-bin="$tmp/auth.o"
"$ZIG" cc -target riscv32-linux-musl -mcpu=generic_rv32+m+a+c -mabi=ilp32 \
    -isystem "$inc/riscv-linux-any" -isystem "$inc/any-linux-any" \
    -std=gnu11 -Os -Wall -Wextra -Werror -ffreestanding -fno-stack-protector -fno-pie \
    -nostdlib -static -s -mno-relax -Wl,-e,_start,-z,noexecstack -DS31_COMMAND \
    rack.c "$tmp/auth.o" -o s31-rack-command.bin
sha256sum s31-rack-command.bin > COMMAND.sha256
