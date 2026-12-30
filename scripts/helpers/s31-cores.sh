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
trap 'rm -f "$block" "$block.a" "$block.b"' 0
trap 'exit 130' HUP INT TERM
dd if=/dev/zero of="$block" bs=16384 count=128 2>/dev/null
work() { sha256sum "$block" "$block" >/dev/null; }
work
echo "S31 CPU split | ${base##* } MHz | 6 Mbps | polling Y | four pairs"
sleep 4
snap > "$block.a"
for n in 1 2 3 4; do
    work &
    job=$!
    work
    wait "$job"
done
snap > "$block.b"
check
awk '
NR==FNR {for(i=2;i<=NF;i++) a[$1,i]=$i; next}
{for(i=2;i<=NF;i++) d[$1,i]=$i-a[$1,i]}
END {
    t=d["sample",2]; mac=d["sample",3]+d["sample",4]
    # self replaces PID and (comm), so original fields 14..17 become 13..16.
    u=d["self",13]+d["self",15]; s=d["self",14]+d["self",16]
    if(t<=0 || mac<=0 || u+s<=0 || d["cpu",7]<0 || d["cpu",8]<0) {
        print "Discard sample. Check time, MAC and process counters."; exit 1
    }
    print "Ticks/pair  user+nice  sys  IRQ  softIRQ  idle  wait  MAC/s"
    for(j=0;j<2;j++) {
        k="cpu" j; if(!((k,2) in a)) exit 1
        print k,(d[k,2]+d[k,3])/4,d[k,4]/4,d[k,7]/4,d[k,8]/4,d[k,5]/4,d[k,6]/4,d["sample",j+3]/t
    }
    printf "Window %.2fs | %.3fs/pair incl overhead | MAC %.1f/s\n",t,t/4,mac/t
    printf "Ticks/pair across both CPUs | jobs+shell user %.1f sys %.1f\n",u/4,s/4
    printf "All tasks + interrupts, ticks/pair | user+nice %.1f sys %.1f IRQ %.1f softIRQ %.1f idle %.1f\n",
        (d["cpu",2]+d["cpu",3])/4,d["cpu",4]/4,d["cpu",7]/4,d["cpu",8]/4,d["cpu",5]/4
}' "$block.a" "$block.b"
