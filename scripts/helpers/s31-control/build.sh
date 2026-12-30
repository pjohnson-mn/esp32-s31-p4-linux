#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
OUT="${OUT:-$HOME/dev/esp32/s31/s31-daily-20261228-182859/out-buildroot-esp32s31}"
case "${1:-}" in
  --host) cc=gcc; target=host-test ;;
  '') cc="${S31_CC:-$OUT/host/bin/riscv32-esp-linux-musl-gcc}"; target=dist ;;
  *) echo 'Usage: bash build.sh [--host]' >&2; exit 2 ;;
esac
if ! command -v "$cc" >/dev/null; then
  echo "Missing compiler: $cc. Set OUT to the RC1 Buildroot output or S31_CC to the matching GCC." >&2
  exit 1
fi
mkdir -p "$target"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
extra=()
if [ "$target" = host-test ]; then
  extra+=(-DLOCAL_TEST)
  if [ "${EMULATE:-0}" = 1 ]; then extra+=(-DEMULATE); fi
else
  case "$("$cc" -dumpmachine)" in
    riscv32*linux*) ;;
    *) echo 'Expected the RV32 Linux compiler from RC1.' >&2; exit 1 ;;
  esac
fi
python3 -c 'import json,pathlib;print(json.dumps(pathlib.Path("discover.sh").read_text()))' > "$tmp/inventory.inc"
"$cc" -I"$tmp" -std=c11 -Os -Wall -Wextra -s "${extra[@]}" control.c -o "$tmp/s31cc"
python3 - "$tmp" "$target" <<'PY'
import sys,hashlib,pathlib,struct
path=pathlib.Path(sys.argv[1])
b=(path/'s31cc').read_bytes()
if sys.argv[2]=='dist' and (b[:6]!=b'\x7fELF\x01\x01' or struct.unpack_from('<H',b,18)[0]!=243):
    raise SystemExit("Not ELF32 little-endian RISC-V")
(path/'SHA256SUMS').write_text(''.join(hashlib.sha256((path/f).read_bytes()).hexdigest()+'  '+f+'\n' for f in ['s31cc']))
PY
cp "$tmp"/{s31cc,SHA256SUMS} "$target/"
(cd "$target"; sha256sum -c SHA256SUMS; wc -c s31cc)
echo "Built $target"
