#!/usr/bin/env python3
"""Install or control the S31 rack monitor over an existing trusted SSH connection."""
import argparse
import hashlib
import ipaddress
from pathlib import Path
import runpy
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BOOT = runpy.run_path(str(HERE.parents[1] / 'scripts' / 'helpers' / 's31-boot.py'))
ACTIONS = ['status','install','start','stop','restart','measure','uninstall']

REMOTE = r"""
app=/mnt/apps/s31-rack
ctl=$app/s31-rack
bin=$app/s31-rack.bin
conf=$app/s31-rack.conf
installed() {
    trusted "$app" && trusted "$ctl" && trusted "$bin" && trusted "$conf" &&
        [ -x "$ctl" ] && [ -x "$bin" ] && [ -f "$conf" ] &&
        [ "$(digest "$ctl")" = @CTL_HASH@ ] || return 1
    case "$(digest "$bin")" in
        @BIN_HASH@) command_mode=off ;;
        @COMMAND_HASH@) command_mode=on ;;
        *) return 1 ;;
    esac
}
command_status() {
    echo "Wi-Fi commands=$command_mode"
    [ "$command_mode" = on ] || return 0
    if [ -f /run/s31-rack/command ]; then
        read -r bridge starts exits code < /run/s31-rack/command
        echo "Command bridge pid=$bridge starts=$starts exits=$exits last_code=$code"
    fi
    for comm in /proc/[0-9]*/comm; do
        if read -r name 2>/dev/null < "$comm" && [ "$name" = s31-command ]; then
            echo "s31-command listener ${comm%/comm} TCP 31332"
            return 0
        fi
    done
    echo 'Listener unavailable. Check board address, port and policy.'
}
no_bench() {
    for f in /proc/[0-9]*/comm; do
        if read -r procname 2>/dev/null < "$f"; then
            case "$procname" in
                s31rack.*) fail "Temporary bench test still active. Let both timers finish." ;;
            esac
        fi
    done
}
stage() {
    tmp=$(mktemp "$target/.stage.XXXXXX")
    cat > "$tmp"
    [ "$(digest "$tmp")" = "$2" ] || fail 'Upload verification failed'
    if [ "$1" = "$ctl" ]; then sh -n "$tmp"; fi
    chmod "$3" "$tmp"
    mv -f "$tmp" "$target/${1##*/}"
    tmp=
}
put_program() {
    # POSIX printf octal escapes avoid a dependency on base64 or SCP.
    {
@ELF@
    } | stage "$bin" @BIN_HASH@ 700
    stage "$ctl" @CTL_HASH@ 700 <<'RACK_CONTROL'
@CONTROL@RACK_CONTROL
}
main() {
    [ "$(id -u)" = 0 ] && [ "$(uname -m)" = riscv32 ] || fail 'Need root on S31 RV32 Linux'
    storage && trusted /mnt || fail 'Need RC1 writable JFFS2 storage at /mnt'
    if [ "$1" = install ] || [ "$1" = uninstall ]; then
        layout || fail 'Check RC1 /persist links and permissions'
        lock_setup
        read_state
        check_managed
    else
        read_state
    fi
    echo "Boot hook=$kind userapp=$u rack=$rack Wi-Fi retry=$wifi NTP=$n"
    case "$1" in
        install)
            [ -c /dev/gpiochip0 ] || fail 'No /dev/gpiochip0'
            [ "$kind/$rack/$u" != stock/off/1 ] || fail 'User app slot already enabled'
            [ "$kind/$u" != s31-boot/0 ] || fail 'Control Center hook is disabled. Review before enabling.'
            no_bench
            [ -d /mnt/apps ] || mkdir -m 755 /mnt/apps
            trusted /mnt/apps || fail 'Check /mnt/apps'
            if [ -e "$app" ] || [ -L "$app" ]; then
                installed || fail 'Existing rack folder differs or is incomplete. Inspect before replacing.'
                [ "$command_mode" = off ] || fail 'Run command.py BOARD disable before changing rack config'
                target=$app
                "$ctl" stop </dev/null
            else
                target=$(mktemp -d /mnt/apps/.rack-install.XXXXXX)
                put_program
            fi
            if [ ! -f "$conf" ] || [ "$(digest "$conf")" != @CONF_HASH@ ]; then
                stage "$conf" @CONF_HASH@ 600 <<'RACK_CONFIG'
@CONFIG@RACK_CONFIG
            fi
            if [ "$target" != "$app" ]; then
                [ ! -e "$app" ] && [ ! -L "$app" ] || fail 'Rack path changed during staging'
                mv "$target" "$app"
            fi
            sync
            installed || fail 'Check installed rack files'
            # Prove both local workers can launch before enabling a new boot hook.
            if ! "$ctl" start </dev/null; then
                "$ctl" stop </dev/null
                fail 'Worker check failed. Boot settings unchanged.'
            fi
            if [ "$rack" = off ]; then write_hook "$kind" "$wifi" on; fi
            if [ "$u" = 0 ]; then set_userapp 1; fi
            read_state
            [ "$rack/$u" = on/1 ] || fail 'Check boot hook'
            echo "Rack running and enabled. Wi-Fi retry=$wifi NTP=$n. Check receipt on the XIAO."
            ;;
        uninstall)
            trusted /mnt/apps && installed || fail 'Missing or modified install. No files removed.'
            [ "$command_mode" = off ] || fail 'Run command.py BOARD disable before uninstalling'
            if [ "$rack" = on ]; then
                if [ "$kind/$u" = stock/1 ]; then set_userapp 0; fi
                write_hook "$kind" "$wifi" off
            fi
            "$ctl" stop </dev/null
            rm "$conf" "$bin" "$ctl"
            rmdir "$app" || echo 'Additional files retained'
            sync
            echo 'Removed rack monitor. Other services unchanged.'
            ;;
        status|measure|start|stop|restart)
            if [ "$1" = status ] && [ ! -e "$app" ]; then
                echo 'Rack files absent'
                return
            fi
            trusted /mnt/apps && installed || fail 'Check rack installation and version'
            case "$1" in start|restart) no_bench ;; esac
            "$ctl" "$1" </dev/null
            command_status
            if [ "$1/$command_mode" = measure/on ]; then
                echo 'The three-process sample excludes the command listener and bridge.'
            fi
            ;;
    esac
}
main @ACTION@
"""


def ipv4(raw):
    addr = ipaddress.IPv4Address(raw)
    if addr.is_loopback or not 0 < addr.packed[0] < 224:
        raise argparse.ArgumentTypeError('Use a unicast LAN IPv4 address')
    return addr


def payload(action, receiver=None, slot=None):
    if action not in ACTIONS:
        raise ValueError('Unknown action')
    config = ''
    if action == 'install':
        if type(slot) is not int or slot not in range(1,5):
            raise ValueError('Specify the physical slot from 1 to 4')
        config = f'{ipv4(str(receiver))} {slot}\n'
    binary = (HERE/'s31-rack.bin').read_bytes()
    ctl = (HERE/'s31-rack').read_text(encoding='ascii')
    digest = hashlib.sha256(binary).hexdigest()
    if (len(binary)<52 or binary[:6]!=b'\x7fELF\x01\x01'
            or struct.unpack_from('<HH',binary,16)!=(2,243)
            or struct.unpack_from('<I',binary,36)[0]&6
            or (HERE/'SHA256SUMS').read_text().strip()!=digest+'  s31-rack.bin'):
        raise ValueError('Unexpected ELF or checksum. Restore files from this checkout.')
    body = REMOTE
    if action == 'install':
        chunks = []
        for i in range(0,len(binary),96):
            line = ''.join(f'\\0{byte:03o}' for byte in binary[i:i+96])
            chunks.append(f"        printf '%b' '{line}'")
        body = body.replace('@ELF@','\n'.join(chunks)).replace('@CONTROL@',ctl)
    else:
        body = body[:body.index('put_program()')] + body[body.index('main() {'):]
    manifest = HERE/'COMMAND.sha256'
    command_digest = manifest.read_text().split()[0] if manifest.exists() else 'absent'
    if command_digest != 'absent' and (len(command_digest)!=64 or
                                       any(c not in '0123456789abcdef' for c in command_digest)):
        raise ValueError('Invalid command checksum')
    pairs = {'COMMAND_HASH':command_digest, 'BIN_HASH':digest, 'CTL_HASH':hashlib.sha256(ctl.encode()).hexdigest(),
             'CONF_HASH':hashlib.sha256(config.encode()).hexdigest(),
             'CONFIG':config, 'ACTION':action}
    for name, val in pairs.items():
        body = body.replace('@'+name+'@',val)
    return BOOT['render'](BOOT['management']()+body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board', type=ipv4)
    parser.add_argument('action', choices=ACTIONS, default='status', nargs='?')
    parser.add_argument('--s3',type=ipv4,help='XIAO receiver IPv4 address')
    parser.add_argument('--slot',type=int,choices=range(1,5))
    args=parser.parse_args()
    if args.action=='install':
        if not args.s3 or not args.slot or args.s3==args.board:
            parser.error('install needs --slot and a distinct --s3 IPv4 address')
        print('Enabling GPIO6 and UDP 31331 now and at boot. No reboot.',flush=True)
    elif args.s3 or args.slot:
        parser.error('--s3 and --slot are only for install')
    cmd=['ssh','-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20',
         '-o','ServerAliveInterval=15','-o','ForwardAgent=no','-o','ClearAllForwardings=yes',
         'root@'+str(args.board),'sh -s']
    result=subprocess.run(cmd,input=payload(args.action,args.s3,args.slot))
    if result.returncode:
        sys.exit('Command failed. Check the messages above and run status before rebooting.')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError) as exc:
        sys.exit(str(exc))
