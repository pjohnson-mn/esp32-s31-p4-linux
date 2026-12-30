#!/usr/bin/env python3
"""Compare one and two TCP connections on the patched ESP32-S31.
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

PAYLOAD = b"0123456789abcdef" * 32768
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
tmp=$(mktemp -d /tmp/s31perf.XXXXXX) || exit 1
one= two=
restore() {
    trap - INT TERM HUP
    for pid in $one $two; do kill "$pid" 2>/dev/null || :; done
    echo 6 > "$p/legacy_mbps" && echo Y > "$p/data_6m" || echo "WARNING: rate reset failed"
    echo "Final: rate $(cat "$p/legacy_mbps") Mbps / mode $(cat "$p/data_6m") / MTU $(cat "$mtu")"
    rm -f "$tmp/up" "$tmp/1" "$tmp/2" "$tmp/a" "$tmp/b" "$tmp/data"
    rmdir "$tmp" || :
}
trap restore 0
trap 'exit 130' INT TERM HUP
echo 12 > "$p/legacy_mbps"
echo Y > "$p/data_6m"
[ "$(cat "$p/legacy_mbps")" = 12 ] && [ "$(cat "$p/data_6m")" = Y ] || exit 1
[ "$(timeout 12 wget -q -O - "$base/ready")" = S31PERF1 ] || { echo "Server unreachable or old version"; exit 1; }
echo "S31 test / TX 12 Mbps / TX_AMSDU 0 / MTU 1500 / 512 KiB per stream"
awk 'BEGIN { s="0123456789abcdef"; while(length(s)<1024) s=s s; for(i=0;i<512;i++) printf "%s",s }' > "$tmp/up"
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
cpu() {
    while read -r label user nice sys idle wait irq soft steal rest; do
        case "$label" in
            cpu) continue ;;
            cpu0|cpu1) echo "$label $user $nice $sys $idle $wait $irq $soft $steal" ;;
            *) break ;;
        esac
    done < /proc/stat
}
launch() {
    url="$base/$dir/$idx/$streams/$1"
    if [ "$dir" = TX ]; then
        timeout 60 wget -q -O "$tmp/$1" --post-file="$tmp/up" "$url" &
    else
        timeout 60 wget -q -O "$tmp/$1" "$url" &
    fi
    child=$!
}
trial() {
    idx=$((idx+1))
    echo "Trial $idx / $dir x$streams"
    [ "$(cat "$mtu")" = 1500 ] || exit 1
    snapshot > "$tmp/a" || { echo "No station"; exit 1; }
    cpu >> "$tmp/a"
    read -r t0 unused < /proc/uptime
    launch 1
    one=$child
    if [ "$streams" = 2 ]; then launch 2; two=$child; fi
    rc1=0 rc2=0
    wait "$one" || rc1=$?
    one=
    if [ -n "$two" ]; then wait "$two" || rc2=$?; two=; fi
    read -r t1 unused < /proc/uptime
    cpu > "$tmp/b"
    snapshot >> "$tmp/b" || { echo "Association lost"; exit 1; }
    if [ "$rc1" != 0 ] || [ "$rc2" != 0 ]; then
        echo "Unconfirmed transfer, wget exit codes $rc1 $rc2. Stopping."
        exit 1
    fi
    for slot in 1 2; do
        [ "$slot" -le "$streams" ] || break
        if [ "$dir" = RX ]; then
            check "$tmp/$slot" || { echo "Download failed verification"; exit 1; }
        else
            read -r size first last < "$tmp/$slot"
            [ "$size" = 524288 ] || exit 1
            echo "pc$slot $first $last" >> "$tmp/b"
        fi
    done
    awk -v n="$streams" -v d="$dir" -v t0="$t0" -v t1="$t1" -v path="$tmp/data" '
    function busy(c, delta) {
        delta=tot[2,c]-tot[1,c]
        if(delta<=0 || !tot[1,c]) return "-"
        return sprintf("%.0f%%",100*(1-(rest[2,c]-rest[1,c])/delta))
    }
    {i=(NR==FNR ? 1 : 2)}
    $1=="wifi" {id[i]=$2; pk[i]=$3; ret[i]=$4; fail[i]=$5; rate=$6; sig=$7}
    /^cpu/ {for(k=2;k<=9;k++)tot[i,$1]+=$k; rest[i,$1]=$5+$6}
    /^pc/ {
        if($2 !~ /^[0-9]+$/ || $3 !~ /^[0-9]+$/ || $3<=$2) exit 1
        if(!seen || $2<lo)lo=$2
        if(!seen || $3>hi)hi=$3
        if(!seen || $2>l2)l2=$2
        if(!seen || $3<h2)h2=$3
        seen++
    }
    END {
        dt=t1-t0; packets=pk[2]-pk[1]; retries=ret[2]-ret[1]; failures=fail[2]-fail[1]
        if(dt<=0 || id[1]!=id[2] || packets<0 || failures<0 || retries<0 || rate!=12){
            print "Invalid interval, station change, counter reset or TX rate mismatch. Last rate",rate; exit 1
        }
        mb=4.194304*n
        span=0
        if(d=="TX"){
            if(seen!=n || hi<=lo){print "Bad PC timing"; exit 1}
            span=(hi-lo)/1000000
        }
        printf "  S31 %.3f Mbps (%.2fs)",mb/dt,dt
        if(span>0) printf " | PC %.3f Mbps (%.2fs)",mb/span,span
        if(span>0 && n==2) printf " | overlap %.0f%%",100*(h2>l2?h2-l2:0)/(hi-lo)
        printf " | CPU0 %s CPU1 %s | pkts +%d retry +%d fail +%d | %d dBm\n",busy("cpu0"),busy("cpu1"),packets,retries,failures,sig
        printf "%s %d %.6f %.6f %d %d %d\n",d,n,dt,span,packets,retries,failures >> path
    }' "$tmp/a" "$tmp/b"
    sleep 1
}
idx=0
for dir in TX RX; do
    for streams in 1 2 2 1; do trial; done
done
awk '
{key=$1 $2; t[key]+=$3; pc[key]+=$4; pk[key]+=$5; r[key]+=$6; f[key]+=$7; mb[key]+=4.194304*$2}
END {
    print "Aggregate Mbps / 12 Mbps TX / MTU 1500"
    print "Test    S31      PC    TX-pkts   Retry   Fail"
    split("TX1 TX2 RX1 RX2",keys)
    for(i=1;i<=4;i++){
        k=keys[i]
        printf "%s  %6.3f  %6s  %8d %7d %6d\n",k,mb[k]/t[k],(pc[k]>0?sprintf("%.3f",mb[k]/pc[k]):"-"),pk[k],r[k],f[k]
    }
    print "S31 is elapsed wget time. PC measures POST body arrival. CPU is approximate."
}' "$tmp/data"
'''
class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(70)

    def send_bytes(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/s31perf.sh":
            self.send_bytes(self.server.script)
        elif self.path == "/ready":
            self.send_bytes(b"S31PERF1\n")
        elif re.fullmatch(r"/RX/[5-8]/[12]/[12]", self.path):
            self.send_bytes(PAYLOAD)
        else:
            self.send_error(404)

    def do_POST(self):
        if not re.fullmatch(r"/TX/[1-4]/[12]/[12]", self.path):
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
        print("wget -O /tmp/s31perf.sh %s/s31perf.sh" % base)
        print("echo '%s  /tmp/s31perf.sh' | sha256sum -c - && sh /tmp/s31perf.sh" % digest,flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
