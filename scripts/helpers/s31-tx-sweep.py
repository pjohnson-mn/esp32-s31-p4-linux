#!/usr/bin/env python3
"""Fixed-MTU TCP upload comparison for the ESP32-S31 Wi-Fi rate patch.
Run on a trusted LAN computer: python3 s31-tx-sweep.py <board-ip> [--bind <host-ip>]
Only the specified board may connect. No local files are served or uploaded.
Stop with Ctrl+C. The serial client resets the rate to 6 Mbps and leaves the MTU unchanged on exit.
Run over serial, with other traffic paused. Does not modify boot configuration.
"""
import argparse
import re
import time
import hashlib
import ipaddress
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CLIENT = r'''#!/bin/sh
# Use the local serial console. No persistent config or firmware writes.
set -eu
export LC_ALL=C
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
base='@BASE@'
set -- /sys/module/*/parameters/legacy_mbps
[ "$#" = 1 ] && [ -w "$1" ] || { echo "Need patch 4 and root"; exit 1; }
p=${1%/*}
old=$(cat /sys/class/net/wlan0/mtu)
case "$old" in ''|*[!0-9]*) exit 1;; esac
tmp=$(mktemp -d /tmp/s31tx.XXXXXX) || exit 1
restore() {
    echo 6 > "$p/legacy_mbps" && echo Y > "$p/data_6m" || echo "WARNING: rate reset failed"
    echo "Final: rate $(cat "$p/legacy_mbps") Mbps / mode $(cat "$p/data_6m") / MTU $(cat /sys/class/net/wlan0/mtu)"
    rm -f "$tmp/up" "$tmp/data"
    rmdir "$tmp" || :
}
trap restore 0
trap 'exit 130' INT TERM HUP
echo 6 > "$p/legacy_mbps"
echo Y > "$p/data_6m"
[ "$(timeout 12 wget -q -O - "$base/ready")" = S31SWEEP1 ] || { echo "Server unreachable or old version"; exit 1; }
awk 'BEGIN { s="0123456789abcdef"; while(length(s)<1024) s=s s; for(i=0;i<512;i++) printf "%s",s }' > "$tmp/up"
[ "$(wc -c < "$tmp/up")" -eq 524288 ] || exit 1
stats() {
    iw dev wlan0 station dump | awk '
        /Station / {id=$2}
        /tx retries:/ {r=$3}
        /tx failed:/ {f=$3}
        /tx bitrate:/ {b=$3}
        /tx packets:/ {n=$3}
        /signal:/ {s=$2}
        END {if(id=="" || r=="" || f=="") exit 1; print id,r,f,b+0,s+0,n+0}'
}
try_rate() {
    testno=$((testno+1))
    rate=$1
    mtu=$2
    echo 6 > "$p/legacy_mbps"
    [ "$(cat /sys/class/net/wlan0/mtu)" = "$mtu" ] || exit 1
    echo "Trial $testno / $rate Mbps / MTU $mtu"
    echo "$rate" > "$p/legacy_mbps"
    [ "$(cat "$p/legacy_mbps")" = "$rate" ] || exit 1
    sleep 1
    a=$(stats) || { echo "No association"; exit 1; }
    read -r start idle < /proc/uptime
    rc=0
    reply=$(timeout 60 wget -q -O - --post-file="$tmp/up" "$base/up/$testno/$rate/$mtu") || rc=$?
    read -r end idle < /proc/uptime
    b=$(stats) || { echo "Association lost"; exit 1; }
    echo 6 > "$p/legacy_mbps"
    awk -v logpath="$tmp/data" -v a="$a" -v b="$b" -v t0="$start" -v t1="$end" -v ret="$rc" -v got="$reply" -v r="$rate" '
      BEGIN {
        split(a,x); split(b,y); dt=t1-t0
        if(x[1]!=y[1] || y[2]<x[2] || y[3]<x[3] || y[6]<x[6]){
          print "Station changed or counters reset. Discard this trial."; exit 1
        }
        ok=(ret==0 && got=="524288" && dt>0 && y[4]==r)
        print r,ok,dt,y[6]-x[6],y[2]-x[2],y[3]-x[3],y[5] >> logpath
        if(ok)
          printf "OK %.3f Mbps",524288*8/dt/1000000
        else printf "UNCONFIRMED wget=%d",ret
        printf " | %.2fs | packets +%d retries +%d failed +%d | TX %g Mbps | %g dBm\n",dt,y[6]-x[6],y[2]-x[2],y[3]-x[3],y[4],y[5]
      }'
    sleep 2
}
testno=0
if [ -r "$p/tx_amsdu_advertised" ]; then
    echo "TX_AMSDU at setup: $(cat "$p/tx_amsdu_advertised")"
else
    echo "TX_AMSDU diagnostic unavailable"
fi
echo "Testing 512 KiB uploads, fixed MTU $old"
for candidate in 6 9 12 18 24 18 24 6 12 9 24 18 12 9 6; do
    try_rate "$candidate" "$old"
done
awk '
BEGIN {split("6 9 12 18 24",rates)}
{ k=$1; trials[k]++; packets[k]+=$4; retries[k]+=$5; failures[k]+=$6; signal[k]+=$7
  if ($2==1) {good[k]++; secs[k]+=$3}
}
END {
  print "Rate  OK    Mbps   Packets  Retries  Failed  Avg dBm"
  for (i=1;i<=5;i++) {
    k=rates[i]
    speed=(secs[k]>0 ? sprintf("%.3f",good[k]*524288*8/1000000/secs[k]) : "-")
    printf "%4d  %d/%d %7s %8d %8d %7d %8.1f\n",k,good[k],trials[k],speed,packets[k],retries[k],failures[k],signal[k]/trials[k]
  }
  print "Mbps uses confirmed transfers only. Station counters include every trial."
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
        if self.path == "/s31sweep.sh":
            self.send_bytes(self.server.script)
        elif self.path == "/ready":
            self.send_bytes(b"S31SWEEP1\n")
        else:
            self.send_error(404)

    def do_POST(self):
        match = re.fullmatch(r"/up/([1-9]|1[0-5])/(6|9|12|18|24)/([0-9]{3,5})", self.path)
        if not match:
            return self.send_error(404)
        trial, rate, mtu = match.groups()
        label = f"[{self.client_address[1]}] Trial {trial} / {rate} Mbps / MTU {mtu}"
        begin = time.monotonic()
        def report(msg):
            print(f"{label} +{time.monotonic()-begin:5.1f}s  {msg}", flush=True)
        length = self.headers.get("Content-Length")
        expected = 524288
        if length != str(expected):
            report(f"BAD LENGTH header {length!r}, expected {expected}")
            return self.send_error(400, "Unexpected length")
        report("POST headers received; reading 524288 bytes")
        pattern = b"0123456789abcdef" * (expected // 16)
        received = 0
        next_mark = 131072
        last = 0.0
        first_bad = None
        while received < expected:
            try:
                chunk = self.rfile.read1(min(16384,expected-received))
            except OSError as exc:
                report(f"INTERRUPTED {received}/{expected} bytes, last data at {last:.2f}s, {exc!r}")
                self.close_connection = True
                return
            if not chunk:
                report(f"EARLY EOF {received}/{expected} bytes, last data at {last:.2f}s")
                self.close_connection = True
                return
            stop = received + len(chunk)
            last = time.monotonic() - begin
            if first_bad is None and chunk != pattern[received:stop]:
                first_bad = received + next(i for i, c in enumerate(chunk) if c != pattern[received+i])
                report(f"Mismatch at byte offset {first_bad}")
            if not received:
                report(f"First body read: {len(chunk)} bytes")
            received = stop
            if received >= next_mark:
                report(f"{received}/{expected} bytes")
                next_mark += 131072
        if first_bad is not None:
            report(f"PAYLOAD MISMATCH, first offset {first_bad}")
            return self.send_error(400, "Payload mismatch")
        report("COMPLETE 524288/524288 bytes verified")
        try:
            self.send_bytes(b"524288\n")
        except OSError as exc:
            report(f"REPLY ERROR {exc!r}")
            return
        report("Response written locally")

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
        server.script=CLIENT.replace("@BASE@",base).encode()
        digest=hashlib.sha256(server.script).hexdigest()
        print("Serving %s to %s only. Ctrl+C stops this server." % (base,args.board))
        print("On the S31 serial console, run these lines in order on a trusted LAN.")
        print("If sha256sum is unavailable, review the script with cat before running.")
        print("wget -O /tmp/s31sweep.sh %s/s31sweep.sh" % base)
        print("echo '%s  /tmp/s31sweep.sh' | sha256sum -c - && sh /tmp/s31sweep.sh" % digest,flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
