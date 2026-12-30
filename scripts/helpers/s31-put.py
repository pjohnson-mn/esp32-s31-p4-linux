#!/usr/bin/env python3
"""Upload a single file to RC1 storage using the PC's OpenSSH client."""
import argparse
from hashlib import sha256
from ipaddress import IPv4Address
from pathlib import Path
import re
import shutil
import subprocess
import sys

# Fixed demo only. Uploaded user files are never executed by this tool.
DEMO = b"""#!/bin/sh
set -eu
printf 'Hello from %s running %s\\n' "$(hostname)" "$(uname -m)"
printf 'Stored at %s\\n' "$0"
awk '/^MemAvailable:/ {printf "Available RAM %.1f MiB\\n",$2/1024}' /proc/meminfo
df -h /mnt
"""

# Run this command via ssh -T so standard input is the file, including binary bytes.
REMOTE = r"""
set -eu
umask 077
fail() { echo "$*" >&2; exit 1; }
awk '$1=="mtd:storage" && $2=="/mnt" && $3=="jffs2" && $4 ~ /(^|,)rw(,|$)/ {ok=1}
     END {exit !ok}' /proc/mounts || fail 'Missing writable mtd:storage on /mnt'
d=/mnt/@DIR@
[ -d "$d" ] && [ ! -L "$d" ] || fail 'Missing destination directory or unsafe link'
cd "$d"
[ "$(pwd -P)" = "$d" ] || fail 'Unexpected destination directory'
dest="$d/@FILE@"
[ ! -L "$dest" ] || fail 'Refusing symlink destination'
if [ -e "$dest" ]; then
    [ -f "$dest" ] || fail 'Destination is not a regular file'
    [ @REPLACE@ = yes ] || fail 'File exists. Use --replace only for an intended update.'
fi
tmp=$(mktemp "$d/.s31-put.XXXXXX") || fail 'Cannot create staging file'
trap 'rm -f "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cat > "$tmp" || fail 'Write failed'
echo "@HASH@  $tmp" | sha256sum -c - >/dev/null || fail 'Upload checksum mismatch'
if [ @REPLACE@ = yes ]; then
    mv -f "$tmp" "$dest" || fail 'Could not replace file'
else
    ln "$tmp" "$dest" || fail 'Could not publish new file'
    rm -f "$tmp"
fi
trap - EXIT
sync
echo "@HASH@  $dest" | sha256sum -c - || fail 'Final checksum mismatch'
@DEMO@
"""

def command(folder, name, data, replace=False, demo=False):
    if folder not in ('apps','scripts','lib','config','www'):
        raise ValueError('Use an RC1 data directory')
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9._-]{0,126}', name):
        raise ValueError('Use a simple filename, e.g. sensor.py (no spaces or directory components)')
    if demo and (data != DEMO or name != 's31-hello.sh' or folder != 'scripts'):
        raise ValueError('Unexpected demo input')
    return (REMOTE.replace('@DIR@',folder).replace('@FILE@',name)
            .replace('@REPLACE@','yes' if replace else 'no')
            .replace('@HASH@',sha256(data).hexdigest())
            .replace('@DEMO@','sh "$dest" </dev/null' if demo else ''))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('file',type=Path,nargs='?',help='Local file. Remote name defaults to its basename.')
    p.add_argument('--host',type=IPv4Address,required=True,help='S31 IPv4 address')
    p.add_argument('--dir',choices=['apps','scripts','lib','config','www'],default='scripts')
    p.add_argument('--name',help='Override the remote filename')
    p.add_argument('--replace',action='store_true',help='Allow replacing an existing regular file')
    p.add_argument('--demo',action='store_true',help='Upload and run the built-in shell greeting')
    a=p.parse_args()
    if a.demo:
        if a.file or a.name or a.dir!='scripts':
            p.error('Use --demo without a filename, --name or custom directory')
        data,name=DEMO,'s31-hello.sh'
    else:
        if not a.file or not a.file.is_file():
            p.error('Supply an existing file or --demo')
        if a.file.stat().st_size>0xaa0000:
            p.error('File is larger than the entire storage partition')
        data,name=a.file.read_bytes(),a.name or a.file.name
    cmd=command(a.dir,name,data,a.replace,a.demo)
    ssh=shutil.which('ssh')
    if not ssh:
        p.error('OpenSSH client not found. Use a PC where ssh works.')
    print(f'{len(data):,} bytes -> root@{a.host}:/mnt/{a.dir}/{name}',flush=True)
    return subprocess.run([ssh,'-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20',
                           f'root@{a.host}',cmd],input=data).returncode

if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError,OSError) as e:
        sys.exit(str(e))
