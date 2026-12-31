#!/usr/bin/env python3
"""Install or manage the stand-alone Story Lab on RC1 N32R32 via OpenSSH."""
import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT=Path(__file__).resolve().parent
REMOTE=r'''
set -eu
umask 077
die() { echo "$*" >&2; exit 1; }
bin=/mnt/apps/s31story
trusted() {
    [ ! -L "$1" ] || die "Refusing symlink $1"
    set -- $(LC_ALL=C ls -ldn "$1")
    case "$3:$1" in
        0:[-d][r-][w-][x-][r-]-[x-][r-]-[x-]) ;;
        *) die 'Need a root-owned location without group or other write access' ;;
    esac
}
check() {
    [ -f "$bin" ] && [ -x "$bin" ] || die 'Install the executable first'
    trusted "$bin"
    echo "@HASH@  $bin" | sha256sum -c - || die 'Existing executable differs. Keeping it unchanged.'
}
pids() {
    for p in $(pidof s31story 2>/dev/null || true); do
        [ -r "/proc/$p/comm" ] || continue
        read -r comm < "/proc/$p/comm" || continue
        [ "$comm" = s31story ] && echo "$p"
    done
    return 0
}
[ "$(uname -m)" = riscv32 ] || die 'Expected RC1 riscv32 Linux'
awk '$1=="mtd:storage" && $2=="/mnt" && $3=="jffs2" && $4 ~ /^rw(,|$)/ {ok=1}
     END {exit !ok}' /proc/mounts || die 'Missing writable RC1 storage at /mnt'
trusted /mnt
[ -d /mnt/apps ] || die 'Missing /mnt/apps'
trusted /mnt/apps
[ ! -L "$bin" ] || die 'Refusing symlink'
cmd=@ACTION@
if [ "$cmd" = status ]; then
    if [ -e "$bin" ]; then check; else echo 'Not installed'; fi
    echo "s31story PIDs: $(pids)"
    exit 0
fi
'''
UPLOAD=r'''
echo 'Uploading to RC1 storage...' >&2
if [ -e "$bin" ]; then
    check
    cat >/dev/null
    echo 'Identical copy already present. No flash changes.'
else
    df -k /mnt | awk 'END {exit !($(NF-2) >= 2048)}' || die 'Need at least 2 MiB free on /mnt'
    t=$(mktemp /mnt/apps/.story.XXXXXX) || die 'Cannot create staging file'
    trap 'rm -f "$t"' EXIT
    trap 'exit 1' INT HUP TERM
    cat > "$t"
    echo "@HASH@  $t" | sha256sum -c - || die 'Upload failed verification'
    chmod 755 "$t"
    ln "$t" "$bin" || die 'Destination already exists'
    rm -f "$t"
    trap - EXIT
    sync
    check
fi
'''
START=r'''
if [ -n "$(pids)" ]; then
    echo 'Story Lab is already running.'
    exit 0
fi
awk '/^MemAvailable:/ {ok=($2 >= 6144)} END {exit !ok}' /proc/meminfo || die 'Need 6 MiB of available RAM'
cd /
"$bin" --daemon </dev/null
sleep 1
[ -n "$(pids)" ] || die 'Start failed. Check port 8081 and dmesg over USB.'
echo "Standalone Story Lab PID: $(pids)"
'''
STOP=r'''
for p in $(pids); do
    awk '/^Uid:/ {ok=($2==61032 && $3==61032)} END {exit !ok}' "/proc/$p/status" ||
        die 'Use Control Center to stop a managed copy before continuing.'
    kill -TERM "$p"
done
sleep 1
[ -z "$(pids)" ] || die 'A copy is still running'
echo 'Standalone service stopped.'
'''
def command(action,digest):
    script=REMOTE
    if action!='status':
        script+=UPLOAD if action=='install' else '\ncheck\n'
        script+=START if action in ('install','start') else STOP
        if action=='remove':script+='rm "$bin" && sync && echo "Removed Story Lab."\n'
    return script.replace('@HASH@',digest).replace('@ACTION@',action)

def verify(url):
    # Direct LAN connection, even on PCs that have an HTTP proxy configured.
    class Direct(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}),Direct())
    for i in range(3):
        try:
            with client.open(url+'status',timeout=4) as r:
                data=json.loads(r.read(2048))
            if data.get('app')=='s31story' and data.get('online') is True:
                print('HTTP verified after SSH exit. Runtime UID',data['uid'])
                return True
        except (OSError,ValueError,AttributeError,KeyError):
            pass
        if i<2:time.sleep(1)
    return False

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=ipaddress.IPv4Address)
    p.add_argument('action',nargs='?',choices=('install','start','status','stop','remove'),default='install')
    p.add_argument('--no-browser',action='store_true')
    args=p.parse_args()
    ssh=shutil.which('ssh')
    if not ssh:p.error('Install the Windows OpenSSH client.')
    b=(ROOT/'s31story').read_bytes()
    digest=hashlib.sha256(b).hexdigest()
    if ((ROOT/'SHA256SUMS').read_text().strip()!=digest+'  s31story' or len(b)<52
        or b[:6]!=b'\x7fELF\x01\x01' or struct.unpack_from('<HH',b,16)!=(2,243)
        or struct.unpack_from('<I',b,36)[0]&6):
        p.error('Unexpected executable. Re-extract the archive.')
    url=f'http://{args.board}:8081/'
    print('Story Lab |',args.action,'|',url,flush=True)
    if args.action in ('install','start'):
        print('Open HTTP. Anyone who can reach port 8081 can generate or stop a story.',flush=True)
    sshargs=[ssh,'-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20','-o',
             'ForwardAgent=no','-o','ClearAllForwardings=yes','-o','ServerAliveInterval=15',
             'root@'+str(args.board),command(args.action,digest)]
    rc=subprocess.run(sshargs,input=b if args.action=='install' else b'').returncode
    if rc:sys.exit(f'SSH or deployment failed ({rc}). Check the message above.')
    if args.action in ('install','start','status'):
        ok=verify(url)
        if not ok:
            print('No Story Lab reply from this PC. Check netstat -ant and pidof s31story on USB.')
            if args.action!='status':return 2
        elif args.action!='status' and not args.no_browser:webbrowser.open(url)
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except (OSError,ValueError) as exc:sys.exit(str(exc))
    except KeyboardInterrupt:sys.exit(130)
