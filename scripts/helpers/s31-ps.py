#!/usr/bin/env python3
"""Compare power save off/on while associated. Serve to one S31 on a trusted LAN.
Run only on a local serial console. No intentional disconnection or route changes.
The script expects power save off initially and attempts to restore it on exit."""
import argparse
import hashlib
import ipaddress
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CLIENT = r'''#!/bin/sh
set -eu
export LC_ALL=C
umask 077

case "$(tty)" in
    /dev/ttyGS*|/dev/ttyS*|/dev/ttyUSB*|/dev/ttyACM*|/dev/tty[0-9]*|/dev/console) ;;
    *) echo "Use the local S31 serial console. Use a local serial port for this test."; exit 1 ;;
esac
for cmd in ip iw sha256sum wpa_cli awk cat dd; do
    command -v "$cmd" >/dev/null || { echo "Missing $cmd"; exit 1; }
done
control() { wpa_cli -i wlan0 "$@"; }
linked() {
    control status | grep -q '^wpa_state=COMPLETED$' &&
    iw dev wlan0 link | grep -q '^Connected to '
}
linked || { echo "Connect wlan0 and check wpa_cli first"; exit 1; }
tmp=$(mktemp -d /tmp/s31ps.XXXXXX)
power() { iw dev wlan0 get power_save | awk '/Power save:/{print $NF}'; }
ap() { iw dev wlan0 link | awk '/^Connected to /{print $3}'; }
orig=$(ap)
reset=0
cleanup() {
    trap - INT TERM HUP
    if [ "$reset" = 1 ]; then
        iw dev wlan0 set power_save off || echo "Check power save manually"
    fi
    echo "Final power save $(power)"
    rm -f "$tmp"/snap-* "$tmp/block" "$tmp/results"
    rmdir "$tmp" || :
}
trap cleanup 0
trap 'exit 130' INT TERM HUP
[ -n "$orig" ] && [ "$(power)" = off ] || { echo "Need association with power save initially off"; exit 1; }
current() {
    linked && [ "$(ap)" = "$orig" ] && [ "$(power)" = "$mode" ]
}
work() {
    # Same cached input for each job, no pipe or filesystem output.
    sha256sum "$tmp/block" "$tmp/block" >/dev/null
}
measure() {
    echo "$1 / settling, then 15s quiet and two simultaneous SHA-256 jobs"
    sleep 4
    current "$1" || { echo "Unexpected Wi-Fi state before $1"; exit 1; }
    capture "$1-a"
    sleep 15
    capture "$1-b"
    current "$1" || { echo "Wi-Fi state changed during $1"; exit 1; }
    read -r start unused < /proc/uptime
    work &
    child=$!
    work
    wait "$child"
    read -r finish unused < /proc/uptime
    current "$1" || { echo "Wi-Fi state changed during $1"; exit 1; }
    awk -v a="$start" -v b="$finish" -v name="$1" 'BEGIN {
        if(b<=a) exit 1
        printf "%s CPU work %.2fs\n", name, b-a
    }' >> "$tmp/results"
}
capture() {
    cat /proc/uptime /proc/stat /proc/interrupts /proc/softirqs /proc/net/dev /proc/uptime > "$tmp/snap-$1"
}
summarize() {
    awk '
    BEGIN { split("Off1 On1 On2 Off2",names) }
    FNR==1 {file++; phase=int((file+1)/2); sign=(file%2?-1:1); section="stat"}
    NF==2 && $1~/^[0-9]+\.[0-9]+$/ {
        if(FNR==1) begin[file]=$1
        else {
            duration[phase]+=sign*(begin[file]+$1)/2
            width[file]=$1-begin[file]
        }
        next
    }
    $1=="cpu0" || $1=="cpu1" {
        for(k=2;k<=9;k++) cpu[phase,$1,k]+=sign*$k
        next
    }
    $1=="ctxt" || $1=="intr" {cnt[phase,$1]+=sign*$2; next}
    $1=="Inter-|" || /^Inter-/ {section="net"; next}
    $1=="wlan0:" {rx[phase]+=sign*$2; tx[phase]+=sign*$10; next}
    $1=="CPU0" && $2=="CPU1" {section=(section=="stat"?"irq":"soft"); next}
    (section=="irq" || section=="soft") && $1 ~ /:$/ && $2~/^[0-9]+$/ && $3~/^[0-9]+$/ {
        tag=section "/" $1
        if(!(tag in label)) {
            ids[++n]=tag
            label[tag]=tag
            for(k=4;k<=NF;k++) label[tag]=label[tag] " " $k
        }
        for(k=0;k<2;k++) events[phase,tag,k]+=sign*$(k+2)
        found[phase,tag]++
    }
    function line(p,c, k,t) {
        for(k=2;k<=9;k++) t+=cpu[p,c,k]
        if(t<=0){print "  Missing CPU counters for",c;return}
        printf "  %s  %5.1f %5.1f %5.1f %5.1f %5.1f %5.1f\n", c,100*(cpu[p,c,2]+cpu[p,c,3])/t,100*cpu[p,c,4]/t,100*cpu[p,c,7]/t,100*cpu[p,c,8]/t,100*cpu[p,c,5]/t,100*cpu[p,c,6]/t
    }
    END {
        if(file!=8){print "Missing snapshot";exit 1}
        for(i=1;i<=4;i++){
            t=duration[i]
            if(t<=0){print "Bad snapshot clock";exit 1}
            printf "%s %.2fs | read %.2f/%.2fs | RX %.3f TX %.3f Mbps | intr/s %.1f ctxt/s %.1f\n",names[i],t,width[2*i-1],width[2*i],rx[i]*8/1e6/t,tx[i]*8/1e6/t,cnt[i,"intr"]/t,cnt[i,"ctxt"]/t
            print "    %    user   sys   IRQ  soft  idle  wait"
            line(i,"cpu0");line(i,"cpu1")
        }
        print "Events/s per core (CPU0/CPU1)"
        print "       Off1             On1             On2            Off2      Source"
        for(j=1;j<=n;j++){
            tag=ids[j]; total=0
            for(i=1;i<=4;i++) total+=events[i,tag,0]+events[i,tag,1]
            if(total<=0) continue
            for(i=1;i<=4;i++) {
                if(found[i,tag]!=2 || events[i,tag,0]<0 || events[i,tag,1]<0) printf "%15s ", "-"
                else printf "%7.1f/%7.1f ",events[i,tag,0]/duration[i],events[i,tag,1]/duration[i]
            }
            print label[tag]
        }
        if(!n) print "No two-core interrupt rows found. Check cat /proc/interrupts"
    }' "$tmp/snap-Off1-a" "$tmp/snap-Off1-b" "$tmp/snap-On1-a" "$tmp/snap-On1-b" \
       "$tmp/snap-On2-a" "$tmp/snap-On2-b" "$tmp/snap-Off2-a" "$tmp/snap-Off2-b"
}
echo "Testing driver support before the timed runs."
reset=1
if ! iw dev wlan0 set power_save on; then
    if [ "$(power)" = off ]; then reset=0; fi
    echo "Driver rejected power save. No comparison possible. Keep the error text."
    exit 1
fi
reset=1
[ "$(power)" = on ] || { echo "Request accepted but readback did not change"; exit 1; }
iw dev wlan0 set power_save off
[ "$(power)" = off ] || exit 1
reset=0
mode=off
dd if=/dev/zero of="$tmp/block" bs=16384 count=128 2>/dev/null
work
measure Off1
reset=1
iw dev wlan0 set power_save on
mode=on
measure On1
measure On2
iw dev wlan0 set power_save off
[ "$(power)" = off ] || exit 1
reset=0
mode=off
measure Off2
cat "$tmp/results"
summarize
ip route
'''

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/s31ps.sh":
            return self.send_error(404)
        data = self.server.script
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

class Server(ThreadingHTTPServer):
    def verify_request(self, request, client_address):
        return client_address[0] == self.board

def lan_ip(value):
    ip = ipaddress.IPv4Address(value)
    if not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_reserved or ip.is_multicast:
        raise argparse.ArgumentTypeError("Use a private LAN IPv4 address")
    return str(ip)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=lan_ip, help="Current S31 IPv4 address")
    parser.add_argument("--bind", type=lan_ip, help="Host LAN IPv4 (default: auto)")
    parser.add_argument("--port", type=int, default=8765)
    args=parser.parse_args()
    host=args.bind
    if not host:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((args.board, args.port))
            host=lan_ip(s.getsockname()[0])
    base="http://%s:%d" % (host,args.port)
    with Server((host,args.port),Handler) as server:
        server.board=args.board
        server.script=CLIENT.encode()
        digest=hashlib.sha256(server.script).hexdigest()
        print("Serving %s to %s only. Ctrl+C stops this server." % (base,args.board))
        print("On the S31 serial console, run these lines in order on a trusted LAN.")
        print("Serial only. Temporarily toggles Wi-Fi power save. Run while connected with power save off.")
        print("wget -O /tmp/s31ps.sh %s/s31ps.sh" % base)
        print("echo '%s  /tmp/s31ps.sh' | sha256sum -c - && sh /tmp/s31ps.sh" % digest,flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
