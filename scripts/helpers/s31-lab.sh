#!/usr/bin/env bash
# Run from the root of GrieferPig/esp32-s31-p4-linux on Linux or WSL2.
# Host wrapper only. Never flashes a board, opens a port, or installs packages.
set -euo pipefail
usage() {
    cat <<'HELP'
bash s31-lab.sh <command>     Run in the repository root.
  build     Build the S31 images with the "grid" shell utility included.
  menu      Edit Buildroot packages and save a compact configuration.
  busybox   Edit BusyBox applets. Keep awk enabled for the demos.
  sizes     Show the remaining space in each compressed root filesystem.
  demo      Try the bundled utility on this computer, e.g. demo mandel.

First use creates .s31-lab/ with its own overlay, defconfig and output.
Set JOBS=4 to limit the build. Nothing is flashed automatically.
To rebuild cleanly, rename .s31-lab/out and run build again.
Keep .s31-lab/defconfig to reproduce your package choices. BusyBox
applet changes live in the build tree. Save those as a fragment separately.
After upstream defconfig changes, rename .s31-lab and start a fresh profile.
HELP
}
write_grid() {
    cat <<'GRID'
#!/bin/sh
# Designed for BusyBox ash and awk. No daemon or network listener.
case "${1:-status}" in
  status)
    printf 'PicoGrid  /  '
    cat /proc/sys/kernel/hostname
    uname -srm
    awk '/^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2}
      END {printf "RAM      %d KiB available of %d KiB visible to Linux\n",a,t}' /proc/meminfo
    awk '{printf "Uptime   %d min\n",$1/60}' /proc/uptime
    if [ -r /proc/loadavg ]; then
        awk '{printf "Load     %s  %s  %s\n",$1,$2,$3}' /proc/loadavg
    fi
    if [ -d /sys/class/net/wlan0 ]; then
        printf 'Wi-Fi    '
        cat /sys/class/net/wlan0/operstate
        ip -4 addr show dev wlan0 2>/dev/null | awk '$1=="inet"{print "IPv4     " $2}'
    else
        echo "No wlan0 detected"
    fi
    ;;
  mandel|bench)
    # Optional numbered horizontal bands let four boards share one render.
    part=${2:-1}
    count=${3:-1}
    case "$part:$count" in
      [1-9]:[1-9]) ;;
      *) echo "Use grid mandel <band> <count>, both in 1..9" >&2; exit 2 ;;
    esac
    [ "$part" -le "$count" ] || { echo "Band exceeds count" >&2; exit 2; }
    awk -v part="$part" -v bands="$count" -v mode="$1" '
    BEGIN {
      w=72; h=24; passes=(mode=="bench" ? 10 : 1)
      ramp=" .:-=+*#%@"; sum=0
      lo=int(h*(part-1)/bands); hi=int(h*part/bands)
      for (p=0; p<passes; p++) {
        for (y=lo; y<hi; y++) {
          ci=(y+0.5)*2.4/h-1.2; line=""
          for (x=0; x<w; x++) {
            cr=(x+0.5)*3.2/w-2.2; a=0; b=0
            for (k=0; k<32 && a*a+b*b<=4; k++) {
              tmp=a*a-b*b+cr; b=2*a*b+ci; a=tmp
            }
            sum+=k
            if (mode=="mandel") {
              shade=(k==32 ? 10 : (k<9 ? k : 9))
              line=line substr(ramp,shade,1)
            }
          }
          if (mode=="mandel") print line
        }
      }
      if (mode=="bench") printf "%d pixels, %d total iterations\n",passes*w*(hi-lo),sum
    }'
    ;;
  *) echo "grid status | grid mandel [band count] | time grid bench" >&2; exit 2 ;;
esac
GRID
}
action=${1:-help}
case "$action" in
    demo) shift; write_grid | sh -s -- "$@"; exit ;;
    build|menu|busybox|sizes) ;;
    help|-h|--help) usage; exit ;;
    *) usage >&2; exit 2 ;;
esac
die() { echo "$*" >&2; exit 1; }
root=$(pwd -P)
[[ "$root" != *[[:space:]]* ]] || die "Use a Linux checkout path without spaces."
lab="$root/.s31-lab"
out="$lab/out"
ext="$root/buildroot-external"
stock="$ext/configs/esp32s31_defconfig"
layout="$ext/board/esp32-s31/genimage.cfg"
[[ -f "$stock" && -f "$layout" ]] || die "Run in the S31 repository root."
sizes() {
    python3 - "$out/images" "$layout" <<'PY'
import re, sys
from pathlib import Path
images, layout = map(Path, sys.argv[1:])
m = re.search(r'partition\s+rootfs\s*\{[^}]*?\bsize\s*=\s*(\d+)\s*([KkMm]?)\b',layout.read_text())
if not m:
    sys.exit("Check the rootfs slot in genimage.cfg manually.")
limit = int(m[1]) * {"":1, "K":1024, "M":1048576}[m[2].upper()]
files = sorted(images.glob("rootfs*.squashfs"))
if not files:
    sys.exit("No compressed filesystems yet.")
for fs in files:
    n=fs.stat().st_size
    print(f"{fs.name}  {n:,} / {limit:,} bytes  ({limit-n:,} bytes remaining)")
PY
}
if [[ "$action" == sizes ]]; then sizes; exit; fi
[[ -f buildroot/Makefile ]] || die "Run git submodule update --init buildroot first."
# WSL inherits Windows directories containing spaces. Keep the tool PATH local.
if [[ -n "${WSL_DISTRO_NAME:-}" ]]; then
    export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
fi
jobs=${JOBS:-$(nproc)}
[[ "$jobs" =~ ^[1-9][0-9]*$ ]] || die "JOBS must be a positive integer."
mkdir -p "$lab/overlay/usr/bin"
write_grid > "$lab/overlay/usr/bin/grid"
chmod 755 "$lab/overlay/usr/bin/grid"
brmake() {
    make -C "$root/buildroot" O="$out" BR2_EXTERNAL="$ext" \
      BR2_DL_DIR="$root/cache/downloads/buildroot" BR2_JLEVEL="$jobs" "$@"
}
if [[ ! -f "$lab/defconfig" ]]; then
    python3 - "$stock" "$lab/defconfig" <<'PY'
from pathlib import Path
import sys
stock, dst = map(Path,sys.argv[1:])
lines=stock.read_text().splitlines()
entries=[i for i,s in enumerate(lines) if s.startswith('BR2_ROOTFS_OVERLAY="') and s.endswith('"')]
if len(entries)!=1:
    sys.exit("Unexpected upstream overlay definition. Check the S31 defconfig.")
i=entries[0]
lines[i]=lines[i][:-1]+' $(BR2_EXTERNAL_ESP32_S31_PATH)/../.s31-lab/overlay"'
dst.write_text("\n".join(lines)+"\n")
PY
fi
if [[ ! -f "$out/.config" ]]; then
    brmake defconfig BR2_DEFCONFIG="$lab/defconfig"
fi
case "$action" in
    menu)
        brmake menuconfig
        brmake savedefconfig BR2_DEFCONFIG="$lab/defconfig"
        ;;
    busybox) brmake busybox-menuconfig ;;
    build)
        brmake
        [[ -x "$out/target/usr/bin/grid" ]] || die "Check BR2_ROOTFS_OVERLAY for the lab overlay."
        [[ -f "$out/images/s31-generic_full_flash.bin" ]] || die "Missing S31 image. Check upstream output names."
        sizes
        ls -lh "$out"/images/s31-*_full_flash.bin
        ;;
esac
