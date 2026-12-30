#!/usr/bin/env python3
"""Compare per-core interrupt activity at idle and under load on the patched ESP32-S31.
Run on a trusted LAN with Python 3.8+ and the S31 serial console.
Only the configured IPv4 address is accepted. All data is synthetic.
No local files are shared. Ctrl+C stops the server.
"""
import argparse
import re
import time
import hashlib
import ipaddress
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAYLOAD = b"0123456789abcdef" * 131072
CLIENT = r'''#!/bin/sh
# Use the local serial console. No persistent config or firmware writes.
set -eu
export LC_ALL=C
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
base='@BASE@'
set -- /sys/module/*/parameters/legacy_mbps
[ "$#" = 1 ] && [ -w "$1" ] || { echo "Need patch 4 and root"; exit 1; }
p=${1%/*}
[ "$(cat "$p/tx_amsdu_advertised")" = 0 ] || { echo "Need TX_AMSDU=0 for this baseline"; exit 1; }
mtu=/sys/class/net/wlan0/mtu
[ "$(cat "$mtu")" = 1500 ] || { echo "Expected MTU 1500. No changes made."; exit 1; }
umask 077
tmp=$(mktemp -d /tmp/s31irq.XXXXXX) || exit 1
restore() {
    trap - INT TERM HUP
    echo 6 > "$p/legacy_mbps" && echo Y > "$p/data_6m" || echo "WARNING: rate reset failed"
    echo "Final: rate $(cat "$p/legacy_mbps") Mbps / mode $(cat "$p/data_6m") / MTU $(cat "$mtu")"
    rm -f "$tmp"/snap-* "$tmp/up" "$tmp/down" "$tmp/reply" "$tmp/a" "$tmp/b" "$tmp/w0" "$tmp/w1"
    rmdir "$tmp" || :
}
trap restore 0
trap 'exit 130' INT TERM HUP
echo 12 > "$p/legacy_mbps"
echo Y > "$p/data_6m"
[ "$(cat "$p/legacy_mbps")" = 12 ] && [ "$(cat "$p/data_6m")" = Y ] || exit 1
[ "$(timeout 12 wget -q -O - "$base/ready")" = S31IRQ1 ] || { echo "Server unreachable or old version"; exit 1; }
echo "S31 test / TX 12 Mbps / TX_AMSDU 0 / MTU 1500 / 2 MiB per transfer"
awk 'BEGIN { s="0123456789abcdef"; while(length(s)<1024) s=s s; for(i=0;i<2048;i++) printf "%s",s }' > "$tmp/up"
check() {
    echo "@PAYLOAD@  $1" | sha256sum -c - >/dev/null
}
check "$tmp/up" || exit 1

snapshot() {
    iw dev wlan0 station dump | awk '
        /^Station / {id=$2; stations++}
        /tx retries:/ {r=$3}
        /tx failed:/ {f=$3}
        /tx bitrate:/ {b=$3}
        /tx packets:/ {n=$3}
        /signal:/ {s=$2}
        END {if(stations!=1 || r=="" || f=="" || n=="") exit 1; print "wifi",id,n,r,f,b+0,s+0}'
}
# One cat per boundary. No monitoring loop during wget or sleep.
capture() {
    cat /proc/uptime /proc/stat /proc/interrupts /proc/softirqs /proc/net/dev /proc/uptime > "$tmp/snap-$1"
}
quiet() {
    echo "$1 / leave the board quiet for 15s"
    sleep 2
    capture "$1-a"
    sleep 15
    capture "$1-b"
}
summarize() {
    awk '
    BEGIN { split("Idle1 TX RX Idle2",names) }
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
        print "      Idle1              TX              RX           Idle2      Source"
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
    }' "$tmp/snap-Idle1-a" "$tmp/snap-Idle1-b" "$tmp/snap-TX-a" "$tmp/snap-TX-b" \
       "$tmp/snap-RX-a" "$tmp/snap-RX-b" "$tmp/snap-Idle2-a" "$tmp/snap-Idle2-b"
}
trial() {
    dir=$1
    echo "$dir / 2 MiB"
    snapshot > "$tmp/w0" || { echo "No association"; exit 1; }
    rc=0
    capture "$dir-a"
    read -r t0 unused < /proc/uptime
    if [ "$dir" = TX ]; then
        timeout 80 wget -q -O "$tmp/reply" --post-file="$tmp/up" "$base/TX" || rc=$?
    else
        timeout 80 wget -q -O "$tmp/down" "$base/RX" || rc=$?
    fi
    read -r t1 unused < /proc/uptime
    capture "$dir-b"
    snapshot > "$tmp/w1" || { echo "Association lost"; exit 1; }
    [ "$rc" = 0 ] || { echo "Transfer failed, wget exit $rc"; exit 1; }
    first=0 last=0
    if [ "$dir" = TX ]; then
        read -r size first last < "$tmp/reply"
        [ "$size" = 2097152 ] || { echo "Bad upload reply"; exit 1; }
    else
        check "$tmp/down" || { echo "Download did not verify"; exit 1; }
    fi
    awk -v dir="$dir" -v t0="$t0" -v t1="$t1" -v start="$first" -v finish="$last" '
      NR==1 {id=$2; pk=$3; r=$4; f=$5; next}
      NR==2 {
          if($2!=id || $3<pk || $4<r || $5<f || $6!=12 || t1<=t0){
              print "  Station change, reset, timer or rate mismatch. TX rate",$6; exit 1
          }
          printf "  Verified | S31 %.3f Mbps (%.2fs)",16.777216/(t1-t0),t1-t0
          if(dir=="TX" && finish>start)
              printf " | PC %.3f Mbps (%.2fs)",16777216/(finish-start),(finish-start)/1e6
          printf " | TX pkts +%d retries +%d fail +%d | %d dBm\n",$3-pk,$4-r,$5-f,$7
      }' "$tmp/w0" "$tmp/w1"
    sleep 1
}
quiet Idle1
trial TX
trial RX
quiet Idle2
summarize
if [ -r /proc/config.gz ] && command -v zcat >/dev/null; then
    zcat /proc/config.gz | grep -E '^CONFIG_(HZ|NO_HZ_IDLE|HZ_PERIODIC|IRQ_TIME_ACCOUNTING|TICK_CPU_ACCOUNTING|VIRT_CPU_ACCOUNTING_GEN)=' || :
fi
'''
class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(90)

    def send_bytes(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/s31irq.sh":
            self.send_bytes(self.server.script)
        elif self.path == "/ready":
            self.send_bytes(b"S31IRQ1\n")
        elif re.fullmatch(r"/RX", self.path):
            self.send_bytes(PAYLOAD)
        else:
            self.send_error(404)

    def do_POST(self):
        if not re.fullmatch(r"/TX", self.path):
            return self.send_error(404)
        if self.headers.get("Content-Length") != str(len(PAYLOAD)):
            return self.send_error(400, "Bad length")
        # Microseconds relative to this server. No host/board clock sync needed.
        data = bytearray()
        while len(data) < len(PAYLOAD):
            chunk = self.rfile.read1(min(16384, len(PAYLOAD) - len(data)))
            stamp = (time.perf_counter_ns() - self.server.epoch) // 1000
            if not chunk:
                print(f"{self.path} EARLY EOF {len(data)}/{len(PAYLOAD)}", flush=True)
                self.close_connection = True
                return
            if not data:
                first = stamp
            data.extend(chunk)
        if data != PAYLOAD:
            return self.send_error(400, "Payload mismatch")
        print(f"{self.path} verified {len(data)} bytes in {(stamp-first)/1e6:.3f}s", flush=True)
        self.send_bytes(f"{len(data)} {first} {stamp}\n".encode("ascii"))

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
        server.epoch=time.perf_counter_ns()
        server.script=CLIENT.replace("@BASE@",base).replace("@PAYLOAD@",hashlib.sha256(PAYLOAD).hexdigest()).encode()
        digest=hashlib.sha256(server.script).hexdigest()
        print("Serving %s to %s only. Ctrl+C stops this server." % (base,args.board))
        print("On the S31 serial console, run these lines in order on a trusted LAN.")
        print("Requires sha256sum and the no-TX-A-MSDU build. Keep this server running.")
        print("wget -O /tmp/s31irq.sh %s/s31irq.sh" % base)
        print("echo '%s  /tmp/s31irq.sh' | sha256sum -c - && sh /tmp/s31irq.sh" % digest,flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
