#!/usr/bin/env python3
"""Manage RC1 S31 N32R32 boot settings over Windows OpenSSH. Default is read-only."""
import argparse
import hashlib
import ipaddress
import subprocess
import sys

# Stock esp32-common overlay. Never overwrite a customized user program.
STOCK = """#!/bin/sh
# Replace this command; enable the service in /etc/default/userapp.
exec /bin/true
"""
DEFAULT = """# Enable the script in /usr/local/bin/startup-program at boot.
ENABLED=0
"""
CHECK = r"""
storage() {
    awk '$1=="mtd:storage" && $2=="/mnt" && $3=="jffs2" && $4 ~ /^rw(,|$)/ {ok=1}
         END {exit !ok}' /proc/mounts
}
check_error() {
    printf '%s\n' "Check failed: $*" >&2
    return 1
}
trusted() {
    # RC1 has ls but no stat applet. Read just the mode and numeric UID.
    # Only fixed, absolute paths are passed here. Reject unrecognized modes.
    [ ! -L "$1" ] || { check_error "symlink at $1"; return 1; }
    listing=$(LC_ALL=C ls -ldn "$1") || { check_error "ls -ldn $1"; return 1; }
    IFS=' ' read -r mode links owner rest <<S31_METADATA
$listing
S31_METADATA
    case "$owner:$mode" in
        0:[-d][r-][w-][x-][r-]-[x-][r-]-[x-]) return 0 ;;
        *) check_error "$1 (mode $mode, UID $owner). Need UID 0 and no group/other write or special bits." ;;
    esac
}
binary_ok() {
    storage || { check_error 'writable mtd:storage JFFS2 mount at /mnt'; return 1; }
    trusted /mnt && trusted /mnt/apps || return 1
    [ -f "$cc" ] && [ -x "$cc" ] || { check_error "missing or non-executable $cc"; return 1; }
    trusted "$cc"
}
cc=/mnt/apps/s31cc
"""

# S95userapp backgrounds this one-shot launcher. The cc1 relay starts (or
# attaches to) a locked supervisor, answers hello and exits on EOF.
BOOT = r"""#!/bin/sh
# s31-boot v2
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
umask 077
cd / || exit 1
receipt=/run/s31-boot.status
note() { printf '%s\n' "$*" > "$receipt"; }
fail() { note "FAILED $*"; exit 1; }
cleanup() {
    if [ -f /run/userapp.pid ] && [ "$(cat /run/userapp.pid)" = "$$" ]; then
        rm -f /run/userapp.pid
    fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
note 'Checking storage'
""" + CHECK + r"""
binary_ok || fail 'Check /mnt mount, s31cc and root ownership/permissions'
note 'Waiting for wlan0 IPv4'
ip4=
tries=0
while [ "$tries" -lt 30 ]; do
    ip4=$(ip addr show dev wlan0 2>/dev/null |
        awk '$1=="inet" {split($2,a,"/"); print a[1]; exit}')
    [ -z "$ip4" ] || break
    tries=$((tries+1))
    sleep 2
done
# The address is a telemetry label only. Local apps can run offline.
ip4=${ip4:-0.0.0.0}
note "Preparing Python and Control Center ($ip4)"
py=unavailable
if (umask 022; python3 --version) </dev/null >/dev/null 2>&1; then py=ready; fi
binary_ok || fail 'Storage or executable changed during startup'
reply=$(printf 'hello x 0\n' | "$cc" "$ip4") || fail 's31cc launch failed'
[ "$reply" = "$(printf '1 3\ncc1')" ] || fail 'Unexpected s31cc response'
note "OK cc1 replied, IP label $ip4, Python $py"
"""

# The optional task runs once at startup, independently of the cc1 relay.
WIFI = r"""
wifi_state() {
    wpa_cli -i wlan0 status 2>/dev/null | awk -F= '$1=="wpa_state" {print $2}'
}
single_profile() {
    # list_networks is tab-delimited. Require an intact header and exactly
    # one row. An SSID can contain spaces. Return only a match result.
    wpa_cli -i wlan0 list_networks 2>/dev/null |
    awk -F '\t' -v want="$1" '
        NR==1 && /^network id / {header=1}
        NR==2 && NF==4 && $1=="0" && length($2)>0 && $4==want {ok=1}
        END {exit !(header && ok && NR==2)}'
}
"""

RETRY = WIFI + r"""
retry_log() {
    read -r seconds unused < /proc/uptime || seconds=unknown
    printf 'uptime=%s %s\n' "$seconds" "$*" >> /run/s31-wifi.log
}
link_down() {
    # Require administrative UP, no carrier and no IPv4 address.
    read -r flags < /sys/class/net/wlan0/flags || return 1
    case "$flags" in 0x*[13579bBdDfF]) ;; *) return 1 ;; esac
    read -r carrier < /sys/class/net/wlan0/carrier || return 1
    [ "$carrier" = 0 ] || return 1
    addresses=$(ip addr show dev wlan0) || return 1
    [ -n "$addresses" ] || return 1
    case "$addresses" in *"inet "*) return 1 ;; esac
}
wifi_retry() {
    mkdir /run/s31-wifi.once 2>/dev/null || return
    retry_log 'Boot check armed'
    tries=0
    for delay in 20 40 80 final; do
        if [ "$delay" = final ]; then sleep 20 || return; else sleep "$delay" || return; fi
        if [ -e /run/s31-wifi.pause ]; then retry_log 'Paused'; return; fi
        state=$(wifi_state)
        case "$state" in
            COMPLETED) retry_log 'WPA completed'; return ;;
            DISCONNECTED) ;;
            SCANNING|ASSOCIATING|AUTHENTICATING|ASSOCIATED|4WAY_HANDSHAKE|GROUP_HANDSHAKE)
                retry_log 'WPA in progress, skipped'; continue ;;
            *) retry_log 'Unavailable or inactive, stopped'; return ;;
        esac
        if [ "$delay" = final ]; then break; fi
        if ! single_profile '[TEMP-DISABLED]'; then
            retry_log 'No sole temporary hold on profile 0, stopped'
            return
        fi
        # Avoid racing an association or a manual pause during inspection.
        if ! link_down || [ "$(wifi_state)" != DISCONNECTED ] ||
           ! single_profile '[TEMP-DISABLED]' || [ -e /run/s31-wifi.pause ]; then
            retry_log 'Link, profile or pause guard blocked retry'
            return
        fi
        tries=$((tries+1))
        if [ "$(wpa_cli -i wlan0 select_network 0 2>/dev/null)" = OK ]; then
            retry_log "Attempt $tries accepted, waiting for WPA"
        else
            retry_log "Attempt $tries rejected, stopped"
            return
        fi
    done
    retry_log 'Boot checks ended without confirmed WPA'
}
wifi_retry </dev/null >/dev/null 2>&1 &
"""
# Keep the v2 hook byte-identical for existing installations and rollback.
BOOT_WIFI = BOOT.replace("note 'Checking storage'", RETRY + "\nnote 'Checking storage'", 1)

# Exact v2/v3 hooks remain supported. The optional rack starts asynchronously
# before Control Center's IPv4 wait and is independent of its binary checks.
RACK_START = r"""
(
    app=/mnt/apps/s31-rack
    storage || exit 1
    for path in /mnt /mnt/apps "$app" "$app/s31-rack" "$app/s31-rack.bin" "$app/s31-rack.conf"; do
        trusted "$path" || exit 1
    done
    "$app/s31-rack" start
) </dev/null >/run/s31-rack.boot 2>&1 &
"""
RACK_ONLY = BOOT.split("note 'Checking storage'")[0].replace(
    "receipt=/run/s31-boot.status", "receipt=/run/s31-rack.boot") + CHECK + RACK_START
HOOKS = {
    "stock/off/off": STOCK,
    "s31-boot/off/off": BOOT,
    "s31-boot/on/off": BOOT_WIFI,
    "stock/off/on": RACK_ONLY,
    "s31-boot/off/on": BOOT.replace(CHECK, CHECK + RACK_START, 1),
    "s31-boot/on/on": BOOT_WIFI.replace(CHECK, CHECK + RACK_START, 1),
}

REMOTE = r"""
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
cd /
fail() { echo "ERROR: $*" >&2; exit 1; }
hook=/persist/usr/local/bin/startup-program
flag=/persist/etc/default/userapp
ntp=/persist/etc/default/ntpd
digest() { sha256sum "$1" | awk '{print $1}'; }
setting() {
    awk '/^[[:space:]]*(#|$)/ {next}
         /^ENABLED=[01]$/ {n++;v=substr($0,9);next}
         {bad=1} END {if(n==1 && !bad) print v; else print "unknown"}' "$1"
}
layout() {
    awk '$2=="/persist" && $3=="jffs2" && $4 ~ /^rw(,|$)/ {ok=1}
         END {exit !ok}' /proc/mounts || return 1
    for f in "$hook" "$flag" "$ntp" /persist/etc/ntp.conf; do
        [ "$(readlink -f "${f#/persist}")" = "$f" ] && [ -f "$f" ] ||
            { check_error "expected ${f#/persist} to resolve to $f"; return 1; }
        trusted "$f" || return 1
    done
    [ -x /etc/init.d/S95userapp ] && [ -x /etc/init.d/S47ntpd ]
}
status() {
    echo 's31-boot v4'
    echo "Rack startup hook: $rack"
    echo "Wi-Fi boot retry: $wifi"
    ip addr show dev wlan0 2>/dev/null | awk '
        $1=="inet" {split($2,addr,"/"); print "Live wlan0 IPv4: " addr[1]; found=1; exit}
        END {if (!found) print "Live wlan0 IPv4: unavailable"}'
    if [ -f /run/s31-wifi.log ]; then cat /run/s31-wifi.log; fi
    if layout; then echo 'RC1 persistent links: OK'; else echo 'Check RC1 links, permissions or /persist'; fi
    if binary_ok; then echo 'Storage and supervisor file: OK'; else echo 'Check /mnt and /mnt/apps/s31cc'; fi
    echo "NTP enabled=$n pid=$(pidof ntpd || echo none)"
    date -u
    program=$kind
    if [ "$kind/$rack" = stock/on ]; then program=rack-only; fi
    echo "User app enabled=$u program=$program"
    echo "s31cc process IDs: $(pidof s31cc || echo none)"
    if [ -S /tmp/s31-control.sock ]; then echo 'Control socket present'; else echo 'Control socket absent'; fi
    printf 'Boot attempt this session: '
    if [ -f /run/s31-boot.status ]; then cat /run/s31-boot.status; else echo 'none recorded'; fi
    if storage && [ ! -L /mnt/control ]; then
        count=0
        for f in /mnt/control/.*.cfg; do
            [ -f "$f" ] && [ ! -L "$f" ] || continue
            if grep -q '^1' "$f"; then count=$((count+1)); fi
        done
        echo "Auto policy files: $count"
    fi
}
# Stage in the target directory and verify before atomic rename. A lost
# connection can leave a disabled hook. Re-running the same action is safe.
publish() {
    tmp=$(mktemp "$1.tmp.XXXXXX") || fail 'No staging space'
    cat > "$tmp" || fail 'Write failed'
    [ "$(digest "$tmp")" = "$2" ] || fail 'Staged data mismatch'
    if [ "$1" = "$hook" ]; then
        sh -n "$tmp" || fail 'Hook syntax error'
        chmod 755 "$tmp"
    else
        chmod 644 "$tmp"
    fi
    mv -f "$tmp" "$1"
    tmp=
    sync
    [ "$(digest "$1")" = "$2" ] || fail 'Saved data mismatch'
}
read_state() {
    n=$(setting "$ntp")
    u=$(setting "$flag")
    case "$(digest "$hook")" in
@DETECT@
        *) kind=custom; wifi=unknown; rack=unknown ;;
    esac
}
write_hook() {
    case "$1/$2/$3" in
@VARIANTS@
        *) fail 'Invalid boot combination' ;;
    esac
}
check_managed() {
    [ "$kind" != custom ] || fail 'Existing startup-program differs. Left untouched.'
    case "$(digest "$flag")" in
        @DEFAULT_HASH@|@OFF_HASH@|@ON_HASH@) ;;
        *) fail 'Custom userapp configuration. Left untouched.' ;;
    esac
}
lock_setup() {
    mkdir /run/s31-boot.lock || fail 'Another setup may be active. Check status first.'
    tmp=
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
}
set_userapp() {
    case "$1" in
        1) echo ENABLED=1 | publish "$flag" @ON_HASH@ ;;
        0) echo ENABLED=0 | publish "$flag" @OFF_HASH@ ;;
    esac
}
cleanup() {
    if [ -n "$tmp" ]; then rm -f "$tmp"; fi
    rmdir /run/s31-boot.lock
}
main() {
    [ "$(id -u)" = 0 ] || fail 'Root login required'
    if [ "$1" = status ]; then read_state; status; return; fi
    layout || fail 'Expected writable RC1 /persist, links, root-owned files and init scripts'
    lock_setup
    read_state
    check_managed
    case "$1" in
    enable)
        binary_ok || fail 'Check storage and root-owned executable /mnt/apps/s31cc'
        [ "$n" != unknown ] || fail 'Check /etc/default/ntpd'
        grep -Eq '^[[:space:]]*server[[:space:]]+[^[:space:]#]' /etc/ntp.conf || fail 'No NTP server configured'
        if [ "$kind/$rack" = stock/off ] && [ "$u" != 0 ]; then fail 'The user app slot is already enabled'; fi
        if [ "$kind" = stock ]; then
            write_hook s31-boot off "$rack"
        fi
        [ -x "$hook" ] || fail 'Check startup-program execute permissions'
        if [ "$u" = 0 ]; then
            publish "$flag" @ON_HASH@ <<'S31_FLAG'
ENABLED=1
S31_FLAG
        fi
        if [ "$n" = 0 ]; then
            esp32-config nonint do_ntp enable </dev/null || fail 'CC saved. Check NTP and rerun enable.'
        elif ! pidof ntpd >/dev/null; then
            /etc/init.d/S47ntpd start </dev/null || fail 'CC saved. Check NTP service.'
        fi
        sync
        read_state
        [ "$n/$u/$kind" = 1/1/s31-boot ] || fail 'Check saved flags before reboot'
        echo 'Saved. Control Center boot hook runs on the NEXT boot. No reboot issued.'
        ;;
    wifi-on)
        [ "$kind/$u" = s31-boot/1 ] || fail 'Enable Control Center boot first'
        binary_ok || fail 'Check the storage and supervisor file'
        if [ "$wifi" = off ]; then
            [ "$(wifi_state)" = COMPLETED ] && single_profile '[CURRENT]' ||
                fail 'Expected one connected Wi-Fi profile with ID 0. No change.'
            [ -r /sys/class/net/wlan0/flags ] && [ -r /sys/class/net/wlan0/carrier ] ||
                fail 'Missing link status files. No change.'
            write_hook s31-boot on "$rack"
        fi
        read_state
        [ "$wifi" = on ] || fail 'Check boot hook'
        echo 'Boot retries enabled for the next reboot. Current link unchanged.'
        ;;
    wifi-off)
        [ "$kind" = s31-boot ] || fail 'Expected managed boot hook'
        if [ "$wifi" = on ]; then
            : > /run/s31-wifi.pause
            write_hook s31-boot off "$rack"
        fi
        read_state
        [ "$wifi" = off ] || fail 'Check boot hook'
        echo 'Boot retries off. Standard Control Center boot hook retained.'
        ;;
    disable-cc)
        if [ "$wifi" = on ]; then : > /run/s31-wifi.pause; fi
        if [ "$kind" = s31-boot ]; then
            if [ "$u/$rack" = 1/off ]; then set_userapp 0; fi
            write_hook stock off "$rack"
        elif [ "$u/$rack" = 1/off ]; then fail 'Unmanaged user app. Left untouched.'; fi
        read_state
        [ "$kind" = stock ] || fail 'Check userapp settings'
        echo 'Control Center boot disabled. NTP and running apps unchanged.'
        ;;
    *) fail 'Unknown action' ;;
    esac
    status
}
main @ACTION@
"""

def render(script):
    detection, variants = [], []
    for state, body in HOOKS.items():
        kind, wifi, rack = state.split("/")
        digest = hashlib.sha256(body.encode("ascii")).hexdigest()
        detection.append(f"        {digest}) kind={kind}; wifi={wifi}; rack={rack} ;;")
        variants.append(f"""        {state}) publish "$hook" {digest} <<'S31_PROGRAM'
{body}S31_PROGRAM
        ;;""")
    script = script.replace("@DETECT@", "\n".join(detection)).replace("@VARIANTS@", "\n".join(variants))
    for key, value in (("DEFAULT", DEFAULT), ("OFF", "ENABLED=0\n"), ("ON", "ENABLED=1\n")):
        script = script.replace("@"+key+"_HASH@", hashlib.sha256(value.encode()).hexdigest())
    return script.encode("ascii")


def management():
    """Shared ownership checks and boot variants for the rack installer."""
    return CHECK + WIFI + REMOTE.split("main() {", 1)[0]


def payload(action):
    if action not in ("status", "enable", "disable-cc", "wifi-on", "wifi-off"):
        raise ValueError("Invalid action")
    return render(CHECK + WIFI + REMOTE.replace("@ACTION@", action))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=ipaddress.IPv4Address)
    parser.add_argument("action", nargs="?", default="status",
                        choices=["status", "enable", "disable-cc", "wifi-on", "wifi-off"],
                        help="enable NTP and Control Center, disable its hook, or toggle boot-only Wi-Fi recovery")
    args = parser.parse_args()
    cmd = ["ssh", "-T", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=20",
           "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
           "root@" + str(args.board), "sh -s"]
    try:
        result = subprocess.run(cmd, input=payload(args.action))
    except FileNotFoundError:
        sys.exit("Install the Windows OpenSSH client first.")
    if result.returncode:
        sys.exit("Check the message above. Run status before retrying or rebooting.")


if __name__ == "__main__":
    main()
