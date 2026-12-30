#!/bin/sh
# Compare only the SoftMAC CPU idle-poll request. Run locally over serial.
# An optional reachable IPv4 target enables a five-ping check after each phase.
set -eu
export LC_ALL=C
case "$(tty)" in
    /dev/ttyGS*|/dev/ttyS*|/dev/ttyUSB*|/dev/ttyACM*|/dev/tty[0-9]*|/dev/console) ;;
    *) echo "Use local serial. A wake failure could disconnect Wi-Fi."; exit 1 ;;
esac
host=${1:-}
case "$host" in *[!0-9.]*|*..*) echo "Use an IPv4 address"; exit 1 ;; esac
set -- /sys/module/*/parameters/auto_idle_poll
[ "$#" = 1 ] && [ -w "$1" ] || { echo "Need patch 0007 and root"; exit 1; }
p=${1%/*}
read -r orig < "$p/auto_idle_poll"
[ "$orig" = Y ] || { echo "Start with auto_idle_poll=Y"; exit 1; }
ap() { iw dev wlan0 link | awk '/^Connected to / {print $3}'; }
bss=$(ap)
[ -n "$bss" ] || { echo "Connect wlan0 before testing"; exit 1; }
read -r rate < "$p/legacy_mbps"
read -r forced < "$p/data_6m"
tmp=$(mktemp -d /tmp/s31poll.XXXXXX)
finish() {
    trap - INT TERM HUP
    if ! echo "$orig" > "$p/auto_idle_poll"; then
        echo "Restore failed. Check the driver and reboot if necessary."
    fi
    echo "Final policy $(cat "$p/auto_idle_poll"), driver request $(cat "$p/idle_poll_active")"
    rm -f "$tmp/block" "$tmp/a" "$tmp/b"
    rmdir "$tmp" || :
}
trap finish 0
trap 'exit 130' INT HUP TERM
check() {
    if [ "$(ap)" != "$bss" ] ||
       [ "$(cat "$p/idle_poll_active")" != "$mode" ] ||
       [ "$(cat "$p/auto_idle_poll")" != "$mode" ] ||
       [ "$(cat "$p/legacy_mbps")" != "$rate" ] ||
       [ "$(cat "$p/data_6m")" != "$forced" ]; then
        echo "AP, polling state or TX policy changed. Discard this phase."
        exit 1
    fi
}
work() { sha256sum "$tmp/block" "$tmp/block" >/dev/null; }
snap() {
    cat /proc/uptime /proc/stat /proc/interrupts /proc/softirqs /proc/net/dev /proc/uptime
    for key in rx_view_hits bssid_filter_last bssid_filter_updates last_filter_flags; do
        read -r value < "$p/$key"
        echo "$key $value"
    done
}
report() {
    awk -v label="$1" -v t0="$t0" -v t1="$t1" '
    FNR==1 {i++; sign=(i==1?-1:1)}
    NF==2 && $1~/^[0-9]+\.[0-9]+$/ {dt+=sign*$1/2; next}
    $1=="cpu0" || $1=="cpu1" {
        hard[$1]+=sign*$7; soft[$1]+=sign*$8
        for(j=2;j<=9;j++) total[$1]+=sign*$j
        idle[$1]+=sign*($5+$6)
        next
    }
    $1=="intr" || $1=="ctxt" || $1=="rx_view_hits" || $1=="bssid_filter_updates" {d[$1]+=sign*$2}
    $1=="bssid_filter_last" {f[i]=$2}
    $1=="last_filter_flags" {flags[i]=$2}
    $1=="wlan0:" {rx+=sign*$2; tx+=sign*$10}
    $1=="SCHED:" {sched+=sign*($2+$3)}
    /esp32s31-radio/ && /esp-intmtx[[:space:]]+120[[:space:]]/ {mac+=sign*($2+$3); rows++}
    END {
        if(dt<=0 || t1<=t0 || total["cpu0"]<=0 || total["cpu1"]<=0 ||
           d["rx_view_hits"]<0 || rx<0 || tx<0 || mac<0) {
            print "Invalid clock or counter reset"; exit 1
        }
        printf "%s work %.2fs | sample %.2fs | busy CPU0 %.1f%% CPU1 %.1f%%\n",label,t1-t0,dt,100*(1-idle["cpu0"]/total["cpu0"]),100*(1-idle["cpu1"]/total["cpu1"])
        printf "  IRQ CPU0/1 %.1f%% / %.1f%% | softirq CPU0/1 %.1f%% / %.1f%%\n",100*hard["cpu0"]/total["cpu0"],100*hard["cpu1"]/total["cpu1"],100*soft["cpu0"]/total["cpu0"],100*soft["cpu1"]/total["cpu1"]
        printf "  per second: MAC %s, views %.1f, IRQ %.1f, SCHED %.1f, ctxt %.1f\n",(rows==2?sprintf("%.1f",mac/dt):"n/a"),d["rx_view_hits"]/dt,d["intr"]/dt,sched/dt,d["ctxt"]/dt
        printf "  BSSID command %s->%s, flags %s->%s, updates +%d | RX/TX %.0f/%.0f B/s\n",f[1],f[2],flags[1],flags[2],d["bssid_filter_updates"],rx/dt,tx/dt
    }' "$tmp/a" "$tmp/b"
}
echo "CPU poll test | legacy $forced rate $rate | keep station quiet"
dd if=/dev/zero of="$tmp/block" bs=16384 count=128 2>/dev/null
work
for phase in Y1 N1 N2 Y2; do
    mode=${phase%?}
    echo "Testing $phase"
    echo "$mode" > "$p/auto_idle_poll"
    sleep 4
    check
    sleep 15
    check
    snap > "$tmp/a"
    read -r t0 unused < /proc/uptime
    work &
    job=$!
    work
    wait "$job"
    read -r t1 unused < /proc/uptime
    snap > "$tmp/b"
    check
    report "$phase"
    if [ -n "$host" ]; then
        ping -I wlan0 -c 5 -W 2 "$host" || { echo "Ping check failed. Stopping."; exit 1; }
        check
    fi
done
