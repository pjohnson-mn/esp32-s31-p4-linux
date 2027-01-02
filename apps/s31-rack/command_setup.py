"""Explicit feature switch for the installed RC1 rack. Never puts a key in argv."""
import hashlib
from pathlib import Path
import re
import struct

import deploy

HERE = Path(__file__).resolve().parent
REMOTE = r"""
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
fail() { echo "ERROR: $*" >&2; exit 1; }
digest() { sha256sum "$1" | awk '{print $1}'; }
app=/mnt/apps/s31-rack
ctl=$app/s31-rack
bin=$app/s31-rack.bin
cfg=$app/command.conf
tmp=
cleanup() {
    if [ -n "$tmp" ]; then
        rm -f "$tmp/new" "$tmp/config" "$tmp/previous" "$tmp/policy"
        rmdir "$tmp"
    fi
    rmdir /run/s31-boot.lock
}
stage_image() {
    {
@IMAGE@
    } > "$tmp/new"
}
main() {
    [ "$(id -u)" = 0 ] && [ "$(uname -m)" = riscv32 ] || fail 'Expected S31 Linux root'
    storage || fail 'Check RC1 /mnt storage'
    for f in /mnt /mnt/apps "$app" "$ctl" "$bin" "$app/s31-rack.conf"; do
        trusted "$f" || fail 'Verify the existing rack installation'
    done
    mkdir /run/s31-boot.lock || fail 'Another installation is running'
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
    [ "$(digest "$ctl")" = @CTL@ ] || fail 'Unknown rack control script'
    case "$(digest "$bin")" in
        @PLAIN@|@ENABLED@) ;;
        *) fail 'Unknown rack binary. Use the matching checkout.' ;;
    esac
    if [ -e "$cfg" ] || [ -L "$cfg" ]; then
        trusted "$cfg" && [ -f "$cfg" ] || fail 'Unexpected command policy'
    fi
    tmp=$(mktemp -d "$app/.command.XXXXXX")
    if [ "$1" = setup ]; then
        pc="@PC@"
        connection=${SSH_CONNECTION:-}
        if [ -z "$pc" ]; then pc=${connection%% *}; fi
        case "$pc" in ''|*[!0-9.]*) fail 'Use --pc with the client IPv4 address' ;; esac
        printf '%s\n' "$pc" | awk -F '[.]' '
          NF==4 && $1>0 && $1<224 {ok=1;for(i=1;i<=4;i++)if($i==""||length($i)>3||$i>255)ok=0}
          END {exit !ok}' || fail 'Invalid client IPv4 address'
        cat > "$tmp/config" <<RACK_CONFIG
@KEY@
@BOARD@
$pc
@APPS@RACK_CONFIG
        chmod 600 "$tmp/config"
        if [ -f "$cfg" ]; then
            read -r old_key < "$cfg" || fail 'Cannot read existing command key'
            read -r new_key < "$tmp/config"
            [ "$old_key" = "$new_key" ] || fail 'Different key. Use the original PC key or disable first to rotate.'
            unset old_key new_key
        fi
    fi
    echo 'Verifying staged RV32 program before restarting the rack...'
    stage_image
    [ "$(digest "$tmp/new")" = @DEST@ ] || fail 'Upload mismatch'
    chmod 700 "$tmp/new"
    cp -p "$bin" "$tmp/previous"
    if [ -f "$cfg" ]; then cp -p "$cfg" "$tmp/policy"; fi
    "$ctl" stop </dev/null
    if [ "$1" = setup ]; then mv -f "$tmp/config" "$cfg"; fi
    mv -f "$tmp/new" "$bin"
    if [ "$1" = disable ]; then rm -f "$cfg"; fi
    sync
    if ! "$ctl" start </dev/null; then
        "$ctl" stop </dev/null
        mv -f "$tmp/previous" "$bin"
        if [ -f "$tmp/policy" ]; then mv -f "$tmp/policy" "$cfg"; else rm -f "$cfg"; fi
        sync
        "$ctl" start </dev/null || fail 'Previous files restored. Check rack status.'
        fail 'Previous installation restored'
    fi
    echo "Rack command action $1 saved. No reboot."
}
main @ACTION@
"""


def read_image(name, manifest):
    b=(HERE/name).read_bytes()
    digest=hashlib.sha256(b).hexdigest()
    if (len(b)<52 or b[:6]!=b'\x7fELF\x01\x01' or struct.unpack_from('<HH',b,16)!=(2,243)
            or struct.unpack_from('<I',b,36)[0]&6
            or (HERE/manifest).read_text().strip()!=digest+'  '+name):
        raise ValueError('Bad ELF or checksum for '+name)
    return b,digest


def payload(action, board, key, pc, apps):
    if action not in ('setup','disable'):
        raise ValueError('Invalid provisioning action')
    if action=='setup' and (type(key) is not bytes or len(key)!=32):
        raise ValueError('Expected a 32-byte per-board key')
    if (len(apps)>16 or len(set(apps))!=len(apps)
            or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,44}\.(?:sh|py)',a) for a in apps)):
        raise ValueError('Specify at most 16 unique .sh or .py script filenames')
    board=deploy.ipv4(str(board))
    if pc:
        pc=deploy.ipv4(str(pc))
    plain,old=read_image('s31-rack.bin','SHA256SUMS')
    command,new=read_image('s31-rack-command.bin','COMMAND.sha256')
    data,dest=(command,new) if action=='setup' else (plain,old)
    lines=[]
    for i in range(0,len(data),96):
        line=''.join(f'\\0{byte:03o}' for byte in data[i:i+96])
        lines.append(f"        printf '%b' '{line}'")
    s=deploy.BOOT['CHECK']+REMOTE
    pairs={'PLAIN':old,'ENABLED':new,'DEST':dest,'BOARD':str(board),'PC':str(pc or ''),
           'ACTION':action,'KEY':key.hex() if key else '', 'IMAGE':'\n'.join(lines),
           'CTL':hashlib.sha256((HERE/'s31-rack').read_text().encode('ascii')).hexdigest(),
           'APPS':''.join(a+'\n' for a in apps)}
    for name,value in pairs.items():
        s=s.replace('@'+name+'@',value)
    return s.encode('ascii')
