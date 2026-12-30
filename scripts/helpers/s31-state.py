#!/usr/bin/env python3
"""ESP32-S31 Wi-Fi idle and compute comparison. Python 3.8+ on a trusted LAN.
Serve a self-contained script to one board. Run the client over local serial only.
It temporarily disconnects Wi-Fi, lowers wlan0, then attempts to restore the link.
It can re-add the original simple IPv4 default on the same AP and IPv4 address.
It sends no measurements to the PC and changes no persistent configuration.
"""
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
    *) echo "Use the local S31 serial console. This test disconnects Wi-Fi."; exit 1 ;;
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
tmp=$(mktemp -d /tmp/s31state.XXXXXX)
# Recover only an unambiguous, plain IPv4 default route on the same AP
# and address. Never replace a route supplied by a new DHCP lease.
simple_default() {
    ip route | awk '$1=="default" {n++; if(NF==5 && $2=="via" && $4=="dev" && $5=="wlan0") gw=$3}
        END {if(n==1 && gw!="") print gw}'
}
ipv4() { ip -4 addr show wlan0 | awk '/inet /{print $2}'; }
ap() { iw dev wlan0 link | awk '/^Connected to /{print $3}'; }
saved_gw=$(simple_default)
saved_addr=$(ipv4)
saved_ap=$(ap)
recover_route() {
    if ip route | grep -q '^default '; then return 0; fi
    if [ -n "$saved_gw" ] && [ -n "$saved_addr" ] && [ -n "$saved_ap" ] &&
        [ "$saved_addr" = "$(ipv4)" ] && [ "$saved_ap" = "$(ap)" ]; then
        if ip route add default via "$saved_gw" dev wlan0; then
            echo "Re-added original IPv4 default via $saved_gw"
            return 0
        fi
    fi
    echo "No IPv4 default route. Check DHCP and ip route before further tests."
}
restore_needed=0
lowered=0
resume() {
    if [ "$lowered" = 1 ]; then
        ip link set wlan0 up || return 1
        lowered=0
        sleep 2
    fi
    if ! linked; then
        control reconnect | grep -qx OK || return 1
    fi
    tries=0
    until linked; do
        tries=$((tries+1))
        [ "$tries" -le 15 ] || return 1
        sleep 2
    done
    restore_needed=0
    echo "Wi-Fi association restored"
    recover_route
}
cleanup() {
    trap - INT TERM HUP
    if [ "$restore_needed" = 1 ]; then
        echo "Attempting to restore wlan0..."
        resume || echo "Recovery needed. Run ip link set wlan0 up then wpa_cli -i wlan0 reconnect"
    fi
    rm -f "$tmp"/snap-* "$tmp/block" "$tmp/results"
    rmdir "$tmp" || :
}
trap cleanup 0
trap 'exit 130' INT TERM HUP
current() {
    case "$1" in
        Link*) linked ;;
        Detached) [ $(( $(cat /sys/class/net/wlan0/flags) & 1 )) -eq 1 ] &&
            control status | grep -qx 'wpa_state=DISCONNECTED' &&
            iw dev wlan0 link | grep -q 'Not connected' ;;
        Down) [ $(( $(cat /sys/class/net/wlan0/flags) & 1 )) -eq 0 ] ;;
    esac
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
    BEGIN { split("Link1 Detached Down Link2",names) }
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
        print "      Link1        Detached            Down           Link2      Source"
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
    }' "$tmp/snap-Link1-a" "$tmp/snap-Link1-b" "$tmp/snap-Detached-a" "$tmp/snap-Detached-b" \
       "$tmp/snap-Down-a" "$tmp/snap-Down-b" "$tmp/snap-Link2-a" "$tmp/snap-Link2-b"
}
echo "Transient Wi-Fi test. Leave the board otherwise idle."
iw dev wlan0 get power_save 2>/dev/null || :
ip -4 addr show wlan0 | awk '/inet /{print "IPv4 before", $2}'
dd if=/dev/zero of="$tmp/block" bs=16384 count=128 2>/dev/null
work
measure Link1
restore_needed=1
control disconnect | grep -qx OK || { echo "Disconnect failed"; exit 1; }
measure Detached
lowered=1
ip link set wlan0 down
measure Down
if ! resume; then
    echo "Reconnection delayed. Reporting partial results."
    cat "$tmp/results"
    exit 1
fi
measure Link2
cat "$tmp/results"
summarize
ip -4 addr show wlan0 | awk '/inet /{print "IPv4 after", $2; found=1} END {if(!found) print "Wi-Fi rejoined but IPv4 is missing. Check DHCP."}'
recover_route
ip route
'''

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/s31state.sh":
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
        print("Serial only. Wi-Fi will temporarily disconnect. The script attempts to rejoin automatically.")
        print("wget -O /tmp/s31state.sh %s/s31state.sh" % base)
        print("echo '%s  /tmp/s31state.sh' | sha256sum -c - && sh /tmp/s31state.sh" % digest,flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
