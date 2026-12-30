#!/usr/bin/env python3
"""Small LAN-only HTTP throughput test for an ESP32-S31 with patches 1-4.
Run on a trusted LAN computer: python3 s31-bench.py <board-ip> [--bind <host-ip>]
Only the specified board may connect. No local files are served or uploaded.
Stop with Ctrl+C. The serial client resets the test rate to 6 Mbps on exit.
"""
import argparse
import hashlib
import ipaddress
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CLIENT = r'''#!/bin/sh
# S31 application throughput. Use a serial console. Generated payloads only.
set -eu
export LC_ALL=C
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
base='@BASE@'
set -- /sys/module/*/parameters/legacy_mbps
[ "$#" = 1 ] && [ -w "$1" ] || { echo "Need root and the S31 rate patch"; exit 1; }
p=${1%/*}
tmp=$(mktemp -d /tmp/s31bench.XXXXXX) || exit 1
finish() {
    if echo 6 > "$p/legacy_mbps" && echo Y > "$p/data_6m"; then
        echo "Restored 6 Mbps"
    else
        echo "Rate reset failed. Check legacy_mbps or reboot." >&2
    fi
    rm -f "$tmp/up" "$tmp/results"
    rmdir "$tmp" || :
}
trap finish 0
trap 'exit 130' HUP INT TERM
echo 6 > "$p/legacy_mbps"
echo Y > "$p/data_6m"
fetch() {
    if command -v timeout >/dev/null 2>&1; then
        timeout 60 wget -q -O - "$@"
    else
        wget -q -O - "$@"
    fi
}
[ "$(fetch "$base/ready")" = S31OK ] || { echo "Cannot reach $base"; exit 1; }
help=$(wget --help 2>&1 || :)
upmode=none
case "$help" in
    *--post-file*) upmode=file; upsize=524288 ;;
    *--post-data*) upmode=data; upsize=32768 ;;
esac
if [ "$upmode" = none ]; then
    echo "Download only. wget has no POST option. Upload remains untested."
else
    # Non-NUL bytes also work with wget versions that use strlen on POST data.
    awk -v n="$upsize" 'BEGIN {
        s="0123456789abcdef"; while (length(s)<1024) s=s s
        for (i=0;i<n/1024;i++) printf "%s",s
    }' > "$tmp/up"
    [ "$(wc -c < "$tmp/up")" -eq "$upsize" ] || exit 1
    if [ "$upmode" = data ]; then payload=$(cat "$tmp/up"); fi
    echo "Upload size $upsize bytes using --post-$upmode"
fi
stats() {
    iw dev wlan0 station dump | awk '
      /Station / {id=$2}
      /tx retries:/ {r=$3}
      /tx failed:/ {f=$3}
      /tx bitrate:/ {b=$3}
      /signal:/ {s=$2}
      END {if(id=="" || r=="" || f=="") exit 1; print id,r,f,b+0,s+0}'
}
measure() {
    dir=$1
    before=$(stats) || { echo "No station stats. Check Wi-Fi."; exit 1; }
    read -r start idle < /proc/uptime
    if [ "$dir" = RX ]; then
        want=1048576
        got=$(fetch "$base/down" | wc -c)
    else
        want=$upsize
        if [ "$upmode" = file ]; then
            got=$(fetch --post-file="$tmp/up" "$base/up") || got=0
        else
            got=$(fetch --post-data="$payload" "$base/up") || got=0
        fi
    fi
    read -r end idle < /proc/uptime
    after=$(stats) || { echo "Lost association. Stopping."; exit 1; }
    awk -v a="$before" -v b="$after" -v rate="$rate" -v dir="$dir" \
        -v t0="$start" -v t1="$end" -v got="$got" -v want="$want" '
    BEGIN {
        split(a,x); split(b,y); dt=t1-t0
        r=y[2]-x[2]; f=y[3]-x[3]
        matched=(x[1]==y[1] && r>=0 && f>=0)
        ok=(matched && got+0==want && dt>0 && y[4]==rate)
        v=ok?sprintf("%.3f",want*8/dt/1000000):"INVALID"
        printf "%3d  %2s %9s %8.2f %9d %7d %8g %6g\n",rate,dir,v,dt,r,f,y[4],y[5]
        if(!ok) printf "# expected %d bytes, saw %d. Check time, TX rate and association.\n",want,got+0
    }' > "$tmp/results"
    cat "$tmp/results"
    if grep -q INVALID "$tmp/results"; then
        echo "Stopping after invalid transfer."
        exit 1
    fi
}
echo "RX = download to S31, TX = upload from S31. Rates in decimal Mbps."
echo "Set Dir      Mbps  Seconds   Retries  Failed   TX-PHY    dBm"
pass=1
for rate in 6 9 12 18 18 12 9 6; do
    echo "$rate" > "$p/legacy_mbps"
    [ "$(cat "$p/legacy_mbps")" = "$rate" ] || exit 1
    sleep 1
    if [ "$pass" -le 4 ]; then
        measure RX
        if [ "$upmode" != none ]; then measure TX; fi
    else
        if [ "$upmode" != none ]; then measure TX; fi
        measure RX
    fi
    pass=$((pass+1))
done
'''

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(45)

    def send_bytes(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (OSError, TimeoutError):
            self.close_connection = True

    def do_GET(self):
        if self.path == "/s31.sh":
            self.send_bytes(self.server.script)
        elif self.path == "/ready":
            self.send_bytes(b"S31OK\n")
        elif self.path == "/down":
            self.send_bytes(b"0123456789abcdef" * 65536)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/up":
            return self.send_error(404)
        if self.headers.get("Content-Length") not in ("524288", "32768"):
            return self.send_error(400)
        n = int(self.headers["Content-Length"])
        try:
            body = self.rfile.read(n)
        except OSError:
            return
        if body != b"0123456789abcdef" * (n // 16):
            return self.send_error(400)
        self.send_bytes(("%d\n" % n).encode())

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
        print("wget -O /tmp/s31.sh %s/s31.sh" % base)
        print("echo '%s  /tmp/s31.sh' | sha256sum -c - && sh /tmp/s31.sh" % digest,flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
