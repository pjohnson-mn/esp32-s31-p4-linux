#!/usr/bin/env python3
"""One local page, one SSH pipe, one S31. Python standard library only."""
import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
REMOTE = r"""
set -eu
umask 077
fail() { echo "$*" >&2; exit 1; }
[ "$(uname -m)" = riscv32 ] || fail 'Expected a riscv32 Linux board'
awk '/^MemAvailable:/ {ok=($2 >= 6144)} END {exit !ok}' /proc/meminfo ||
    fail 'Need at least 6 MiB MemAvailable. Check free -m.'
dir=$(awk '($2=="/tmp" || $2=="/run") && $3=="tmpfs" && $4 ~ /(^|,)rw(,|$)/ && $4 !~ /(^|,)noexec(,|$)/ {
    if ($2=="/tmp") preferred=$2; else other=$2
} END { print preferred ? preferred : other }' /proc/mounts)
[ -n "$dir" ] || fail 'No executable tmpfs at /tmp or /run. Check cat /proc/mounts over USB.'
df -k "$dir" | awk 'END {exit !($(NF-2) >= 2048)}' || fail 'Need 2 MiB free on temporary filesystem'
tmp=$(mktemp "$dir/storylab.XXXXXX") || fail 'Cannot create temporary file'
trap 'rm -f "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
echo "Uploading to $tmp in RAM..." >&2
# Keep stdin open for frames. No prompt is sent before the native handshake.
if [ "$(printf abc | head -c 1 2>/dev/null || true)" = a ]; then
    head -c @SIZE@ > "$tmp" || fail 'Upload interrupted'
else
    n=0
    while [ "$n" -lt @SIZE@ ]; do
        left=$((@SIZE@-n))
        if [ "$left" -ge 4096 ]; then
            dd bs=4096 count=$((left/4096)) >> "$tmp" 2>/dev/null || fail 'Upload interrupted'
        else
            dd bs=1 count="$left" >> "$tmp" 2>/dev/null || fail 'Upload interrupted'
        fi
        size=$(wc -c < "$tmp")
        [ "$size" -gt "$n" ] || fail 'Short upload'
        n=$size
    done
fi
echo "@HASH@  $tmp" | sha256sum -c - >/dev/null || fail 'Incomplete or corrupt upload'
chmod 700 "$tmp"
echo 'Verified. Running on S31.' >&2
"$tmp"
"""

def binary():
    b=(ROOT/'storylab').read_bytes()
    digest=hashlib.sha256(b).hexdigest()
    if (len(b)<52 or b[:6]!=b'\x7fELF\x01\x01' or struct.unpack_from('<HH',b,16)!=(2,243)
        or struct.unpack_from('<I',b,36)[0]&6 or
        (ROOT/'SHA256SUMS').read_text().strip()!=digest+'  storylab'):
        raise ValueError('Wrong ELF or checksum. Extract a fresh copy.')
    return b, digest

class Offline(Exception):
    pass

def request_bytes(obj):
    if type(obj)!=dict or set(obj)!={'prompt','limit','seed','temp','k'}:
        raise ValueError('Invalid settings.')
    text=obj['prompt']
    if type(text)!=str or not re.fullmatch(r'[ -~]{0,160}',text):
        raise ValueError('Enter up to 160 printable ASCII characters on one line.')
    def integer(key,lo,hi):
        x=obj[key]
        if type(x)!=int or not lo<=x<=hi:
            raise ValueError('Invalid '+key)
        return x
    seed=secrets.randbelow(4294967295)+1 if obj['seed'] is None else integer('seed',0,4294967295)
    return struct.pack('<cBBBBI',b'G',len(text),integer('limit',1,256)-1,
                       integer('temp',5,200),integer('k',1,64),seed)+text.encode('ascii')

class Board:
    def __init__(self,ip):
        data,digest=binary()
        command=REMOTE.replace('@HASH@',digest).replace('@SIZE@',str(len(data)))
        ssh=shutil.which('ssh')
        if not ssh: raise Offline('Install the OpenSSH client on this computer.')
        self.ip=str(ip)
        self.lock=threading.Lock()
        self.writer=threading.Lock()
        self.frames=queue.Queue(300)
        self.dead=False
        self.active=False
        print('Connecting to',ip,'over SSH. Enter your SSH password here if prompted.',flush=True)
        self.p=subprocess.Popen([ssh,'-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20',
                '-o','ForwardAgent=no','-o','ClearAllForwardings=yes','-o','ServerAliveInterval=15',
                '-o','ServerAliveCountMax=3','root@'+str(ip),command],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        try:
            threading.Thread(target=self.read_frames,daemon=True).start()
            self.send(data)
            kind,uid,ver,_=self.read(120)
            if kind!='H' or uid!=61031 or ver!=1:
                raise Offline('Unexpected model handshake or runtime UID. Check the RC1 image.')
            self.uid=uid
        except BaseException:
            self.close()
            raise

    def read_frames(self):
        try:
            while True:
                frame=self.p.stdout.read(10)
                if len(frame)!=10:break
                tag,n,a,b=struct.unpack('<cBII',frame)
                if n>7 or tag not in (b'H',b'B',b'T',b'P',b'L',b'E',b'S'):break
                text=self.p.stdout.read(n)
                if len(text)!=n:break
                self.frames.put_nowait((tag.decode(),a,b,text.decode('utf-8','replace')))
        except (OSError,ValueError,queue.Full):
            pass
        finally:
            self.dead=True
            try:self.frames.put_nowait(None)
            except queue.Full:pass

    def read(self,timeout=35):
        try:r=self.frames.get(timeout=timeout)
        except queue.Empty:r=None
        if r is None:
            self.dead=True
            raise Offline('No reply from the board. Check PowerShell and restart the launcher.')
        return r

    def send(self,b):
        if self.dead: raise Offline('Disconnected. Restart the launcher.')
        try:
            self.p.stdin.write(b)
            self.p.stdin.flush()
        except (ValueError,OSError):
            self.dead=True
            raise Offline('SSH closed. Check PowerShell and restart the launcher.') from None

    def stop(self):
        with self.writer:
            if self.active:
                self.send(b'!')
                self.active=False

    def close(self):
        self.dead=True
        try:self.p.stdin.close()
        except OSError:pass
        try:self.p.wait(timeout=4)
        except subprocess.TimeoutExpired:self.p.kill();self.p.wait()

    def stream(self,packet,emit):
        with self.writer:
            self.send(packet)
            self.active=True
        connected=True
        count=0
        started=False
        try:
            while True:
                tag,a,b,text=self.read()
                if tag=='B' and not started:
                    started=True
                    event=dict(type='start',prompt=a,seed=b)
                elif tag=='P' and started:
                    event=dict(type='prefill',done=a,ms=b)
                elif tag=='T' and started and a==count+1:
                    count=a
                    event=dict(type='token',count=a,ms=b,text=text)
                elif tag in 'LES' and started and count==a:
                    event=dict(type='done',count=a,ms=b,reason={'L':'Limit reached','S':'Stopped','E':'End of story'}[tag])
                else:
                    self.dead=True
                    raise Offline('Unexpected response from board. Restart the launcher.')
                if connected:
                    try:emit(event)
                    except OSError:
                        connected=False
                        if tag not in 'LES':self.stop()
                if tag in 'LES':break
        finally:
            with self.writer:self.active=False

class Page(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def setup(self):
        super().setup()
        self.connection.settimeout(15)
        self.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
    def headers_for(self,code,mime,length=None):
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        if length is not None:self.send_header('Content-Length',str(length))
        self.end_headers()
    def reply(self,code,obj):
        b=json.dumps(obj).encode()
        self.headers_for(code,'application/json',len(b))
        self.wfile.write(b)
    def do_GET(self):
        assets={'/':('index.html','text/html; charset=utf-8'),'/lab.css':('lab.css','text/css'),
                '/lab.js':('lab.js','text/javascript'),'/robot.svg':('robot.svg','image/svg+xml')}
        if self.headers.get('Host')!=self.server.host or self.path not in assets:
            return self.reply(404,{})
        name,mime=assets[self.path]
        b=(ROOT/name).read_bytes()
        self.headers_for(200,mime,len(b))
        self.wfile.write(b)
    def do_POST(self):
        h=self.headers
        if (h.get('Host')!=self.server.host or h.get('Origin')!='http://'+self.server.host
            or h.get('Content-Type')!='application/json' or h.get('Transfer-Encoding')
            or not secrets.compare_digest(h.get('X-Story','').encode(),self.server.key.encode())):
            return self.reply(403,{'error':'Open the private link printed in PowerShell.'})
        board=self.server.board
        try:
            n=int(h.get('Content-Length','0'))
            if not 1<=n<=2048:raise ValueError
            data=json.loads(self.rfile.read(n))
        except (ValueError,RecursionError):return self.reply(400,{'error':'Invalid request.'})
        if self.path=='/status':
            return self.reply(200,dict(online=not board.dead,uid=board.uid,busy=board.lock.locked()))
        if self.path=='/stop':
            try:board.stop()
            except Offline as e:return self.reply(503,{'error':str(e)})
            return self.reply(200,{'ok':True})
        if self.path!='/generate':return self.reply(404,{})
        try:packet=request_bytes(data)
        except ValueError as e:return self.reply(400,{'error':str(e)})
        if board.dead:return self.reply(503,{'error':'SSH disconnected. Restart the launcher.'})
        if not board.lock.acquire(False):return self.reply(409,{'error':'The board is already generating. Wait for the current run.'})
        def emit(obj):
            self.wfile.write(json.dumps(obj,separators=(',',':')).encode()+b'\n')
            self.wfile.flush()
        try:
            self.headers_for(200,'application/x-ndjson')
            board.stream(packet,emit)
        except Offline as e:emit({'type':'error','error':str(e)})
        finally:board.lock.release()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board',type=ipaddress.IPv4Address)
    parser.add_argument('--no-browser',action='store_true')
    a=parser.parse_args()
    board=Board(a.board)
    try:
        with ThreadingHTTPServer(('127.0.0.1',0),Page) as http:
            http.board=board
            http.host='127.0.0.1:'+str(http.server_port)
            http.key=secrets.token_urlsafe(32)
            url='http://'+http.host+'/#'+http.key
            print('Private link (keep this window open, Ctrl+C to quit):',url,flush=True)
            if not a.no_browser:webbrowser.open(url)
            http.serve_forever()
    finally:board.close()

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('Story Lab closed.')
    except (Offline,OSError,ValueError) as e:sys.exit(str(e))
