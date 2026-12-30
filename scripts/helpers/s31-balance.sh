#!/bin/sh
# Run with sh, on the S31 serial console. Read-only except for a temporary block.
set -eu
export LC_ALL=C
die() { echo "$*" >&2; exit 1; }
link() {
    iw dev wlan0 link | awk '
        /^Connected to / {b=$3}
        $1=="freq:" {f=int($2)}
        $1=="SSID:" {s=$2}
        END {if(b && s=="S31-Channel-Test" && (f==2412 || f==2462)) print b,f}'
}
expect() {
    set -- "$1" "$2" /sys/module/*/parameters/"$1"
    [ "$#" = 3 ] && [ -r "$3" ] && read -r v < "$3" && [ "$v" = "$2" ] ||
        die "Need $1=$2 on image 0008"
}
check() {
    [ -n "$base" ] && [ "$(link)" = "$base" ] || die 'Check the S31-Channel-Test link'
    expect mac_irq_fast N
    expect mac_irq_stats N
    expect auto_idle_poll Y
    expect idle_poll_active Y
    expect data_6m Y
    expect legacy_mbps 6
}
snap() {
    mac=
    while read -r irq c0 c1 ctl src rest; do
        case "$ctl/$src/$rest" in
            esp-intmtx/120/*esp32s31-radio*) mac="$c0 $c1"; break ;;
        esac
    done < /proc/interrupts
    [ -n "$mac" ] || die 'Missing S31 MAC source 120 in /proc/interrupts'
    { read -r all; read -r x; read -r y; } < /proc/stat
    echo "$x"; echo "$y"
    read -r proc < "/proc/$$/stat"
    read -r now rest < /proc/uptime
    echo "$all"
    echo "self ${proc##*) }"
    echo "sample $now $mac"
}
base=$(link)
check
iw dev wlan0 info | grep 'channel ' || :
iw dev wlan0 link | grep 'signal:' || :
block=$(mktemp /tmp/s31cpu.XXXXXX)
trap 'rm -f "$block" "$block.a" "$block.b" "$block.c"' 0
trap 'exit 130' HUP INT TERM
dd if=/dev/zero of="$block" bs=16384 count=128 2>/dev/null
work() { sha256sum "$block" "$block" >/dev/null; }
work
case "$base" in *" 2462") ;; *) die "Switch the S3 to B and reconnect first";; esac
modes="pairs batch batch pairs"
if taskset 1 sh -c : 2>/dev/null && taskset 2 sh -c : 2>/dev/null; then
    modes="batch 6-10 5-11 7-9 7-9 5-11 6-10 batch"
fi
runjob() {
    count=$1; mask=$2; shift 2
    while [ "$count" -gt 0 ]; do set -- "$@" "$block"; count=$((count-1)); done
    if [ "$mask" = 0 ]; then sha256sum "$@" >/dev/null
    else taskset "$mask" sha256sum "$@" >/dev/null; fi
    read -r endtime rest < /proc/uptime
    echo "$endtime"
}
echo "32 MiB each trial | $modes"
sleep 3
for mode in $modes; do
    check
    repeats=1; left=8; right=8; m=0; p=0
    case "$mode" in
        pairs) repeats=4; left=2; right=2 ;;
        equal) m=1; p=2 ;;
        5-11|6-10|7-9) m=1; p=2; left=${mode%-*}; right=${mode#*-} ;;
    esac
    snap > "$block.a"
    while [ "$repeats" -gt 0 ]; do
        runjob "$left" "$m" > "$block.b" &
        pid=$!
        runjob "$right" "$p" > "$block.c"
        wait "$pid"
        read -r t0 < "$block.b"
        read -r t1 < "$block.c"
        echo "finish $t0 $t1" >> "$block.a"
        repeats=$((repeats-1))
    done
    snap > "$block.b"
    check
    awk -v mode="$mode" '
    $1=="finish" {diff=$2-$3; gap+=(diff<0?-diff:diff); signedgap+=diff; next}
    $1=="sample" && NR==FNR {t=$2; mac=$3+$4; next}
    $1=="sample" {dt=$2-t; n=$3+$4-mac; if(dt<=0 || n<=0)exit 1
      printf "%s  %.2fs  MAC %.1f/s  sum gaps %.2fs  left-right %+.2fs\n",mode,dt,n/dt,gap,signedgap}
    ' "$block.a" "$block.b"
done
