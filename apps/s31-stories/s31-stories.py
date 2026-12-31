#!/usr/bin/env python3
"""Send one self-contained TinyStories program over SSH, stream it, then remove it."""
import argparse
import hashlib
import ipaddress
from pathlib import Path
import secrets
import shlex
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
DEFAULT = 'Once upon a time'
EXPECTED = (b'Once upon a time, there was a little girl named Lily. She loved to play '
            b'outside in the park. One day, she saw a big, red ball.\n')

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
tmp=$(mktemp "$dir/s31stories.XXXXXX") || fail 'Cannot create temporary file'
trap 'rm -f "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
echo "Uploading to $tmp in RAM..." >&2
cat > "$tmp" || fail 'Upload interrupted'
echo "@HASH@  $tmp" | sha256sum -c - >/dev/null || fail 'Incomplete or corrupt upload'
chmod 700 "$tmp"
echo 'Verified. Running on S31.' >&2
"$tmp" @ARGS@ < /dev/null 2>&1
"""

def binary():
    b=(ROOT/'s31stories').read_bytes()
    digest=hashlib.sha256(b).hexdigest()
    if (len(b)<52 or b[:6]!=b'\x7fELF\x01\x01' or struct.unpack_from('<HH',b,16)!=(2,243)
        or struct.unpack_from('<I',b,36)[0]&6 or
        (ROOT/'SHA256SUMS').read_text().strip()!=digest+'  s31stories'):
        raise ValueError('Wrong ELF or checksum. Extract a fresh copy.')
    return b, digest

def remote(digest,prompt,tokens,seed):
    args=shlex.join([prompt,str(tokens),str(seed)])
    return REMOTE.replace('@HASH@',digest).replace('@ARGS@',args)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board',type=ipaddress.IPv4Address)
    parser.add_argument('--prompt',default=DEFAULT,help='0 to 160 printable ASCII characters')
    parser.add_argument('--tokens',type=int,default=40,help='maximum new tokens, 1 to 256')
    seeds=parser.add_mutually_exclusive_group()
    seeds.add_argument('--seed',type=int,default=0,help='0 for greedy, 1..4294967295 for sampling')
    seeds.add_argument('--random',action='store_true',help='choose a fresh nonzero seed')
    opt=parser.parse_args()
    if len(opt.prompt)>160 or any(not 32<=ord(c)<=126 for c in opt.prompt):
        parser.error('Use at most 160 printable ASCII characters.')
    if not 1<=opt.tokens<=256 or not 0<=opt.seed<2**32:
        parser.error('Expected 1..256 tokens and a 32-bit unsigned seed.')
    if opt.random:
        opt.seed=secrets.randbelow(4294967295)+1
    ssh=shutil.which('ssh')
    if not ssh:
        parser.error('OpenSSH client not found.')
    b,digest=binary()
    args=[ssh,'-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20',
          '-o','ForwardAgent=no','-o','ClearAllForwardings=yes','-o','ServerAliveInterval=15',
          'root@'+str(opt.board),remote(digest,opt.prompt,opt.tokens,opt.seed)]
    print(f'TinyStories | {len(b):,} bytes | {opt.tokens} new tokens max | seed {opt.seed}',flush=True)
    out=bytearray()
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
        try:
            try:
                child.stdin.write(b)
                child.stdin.close()
            except BrokenPipeError:
                pass
            while True:
                block=child.stdout.read1(4096)
                if not block: break
                out.extend(block)
                sys.stdout.write(block.decode('utf-8','replace'))
                sys.stdout.flush()
            code=child.wait()
        except BaseException:
            child.terminate()
            raise
    if code:
        print(f'SSH or program exited with {code}. See the message above.',file=sys.stderr)
        return 1
    if opt.prompt==DEFAULT and opt.seed==0 and opt.tokens==40:
        if b'\n'+EXPECTED+b'generated=40 ' not in out:
            print('CHECK: the 40-token output differed from the reference.',file=sys.stderr)
            return 2
        print('PASS: the S31 matched the 40-token reference.')
    return 0

if __name__=='__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError,ValueError) as exc:
        sys.exit(str(exc))
