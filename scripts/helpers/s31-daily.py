#!/usr/bin/env python3
"""Make an isolated daily build from the tested S31 commit. Run in the WSL repo.
No flashing, no automatic commits or pushes, no embedded access credentials.
"""
import argparse, hashlib, os, re, selectors, subprocess as sp, sys, time
from pathlib import Path

BASE = '65f8af4'
REV = '8b172cef95d42f954ff96d1ad4db2aeb6420fad8'
EXT = Path('buildroot-external')
BOARD = EXT/'board/esp32-s31'
CFG = EXT/'configs/esp32s31_defconfig'
PATCHES = BOARD/'wifi-patches/linux'/REV
OV = BOARD/'overlay'
BR = Path('buildroot')
SSH = r'''#!/bin/sh
# Start only after local enrollment. Keep board-specific credentials off the image.
set -eu
umask 077
store=/persist/etc/s31-ssh
auth=$store/authorized_keys
host=$store/host_ed25519
pid=/run/s31-dropbear.pid
running() {
    [ -s "$pid" ] || return 1
    read -r n < "$pid" || return 1
    case "$n" in ''|*[!0-9]*) return 1;; esac
    [ -r "/proc/$n/comm" ] && [ "$(cat "/proc/$n/comm")" = dropbear ]
}
mounted() {
    mountpoint -q /persist || { echo 'Missing /persist mount' >&2; return 1; }
}
local_setup() {
    case "$(tty)" in /dev/ttyS*|/dev/ttyGS*|/dev/tty[0-9]*|/dev/console) ;;
        *) echo 'Use the local serial console.'; exit 1;; esac
    mounted
    mkdir -p "$store"
    chmod 700 "$store"
}
valid_hash() {
    [ "$(wc -l < "$1")" -eq 1 ] && grep -Eq '^\$6\$[./0-9A-Za-z]{1,16}\$[./0-9A-Za-z]{86}$' "$1"
}
password() {
    local_setup
    echo 'Set a unique root password for SSH and local login.'
    printf 'New password: '
    IFS= read -r -s first
    printf '\nRepeat password: '
    IFS= read -r -s second
    echo
    [ "$first" = "$second" ] && [ -n "$first" ] ||
        { echo 'Empty or mismatched password. Unchanged.'; exit 1; }
    salt=$(hexdump -n 8 -e '8/1 "%02x"' /dev/urandom)
    [ "${#salt}" = 16 ] || exit 1
    printf '%s\n' "$first" | mkpasswd -m sha512 -P 0 -S "$salt" > "$store/hash.new"
    unset first second
    valid_hash "$store/hash.new" || { rm -f "$store/hash.new"; echo 'Unsupported hash format'; exit 1; }
    chmod 600 "$store/hash.new"
    mv "$store/hash.new" "$store/hash"
    rm -f "$store/off"
    sync
    echo 'Saved. Run reboot on serial to activate the new password.'
}
# Keep the rest of the current image's accounts. Never write to SquashFS.
load_shadow() {
    valid_hash "$store/hash" || { echo 'Invalid saved hash. SSH disabled.'; exit 1; }
    if [ -e /run/s31-shadow.active ]; then
        awk -F: 'NR==1 {h=$0; next} $1=="root" && $2==h {ok=1} END {exit !ok}' "$store/hash" /etc/shadow ||
            { echo 'Reboot to activate the changed password.'; exit 1; }
        return
    fi
    grep -q '^root:x:' /etc/passwd || { echo 'Expected shadow passwords'; exit 1; }
    awk -F: 'BEGIN {OFS=":"} NR==1 {h=$0; next} $1=="root" {$2=h; found++} {print}
      END {exit found!=1}' "$store/hash" /etc/shadow > /run/s31-shadow
    chmod 600 /run/s31-shadow
    mount -o bind /run/s31-shadow /etc/shadow
    : > /run/s31-shadow.active
}
start() {
    mounted
    set -- -s
    if [ -s "$store/hash" ]; then load_shadow; set --; fi
    [ ! -e "$store/off" ] || return 0
    [ -s "$auth" ] || [ -s "$store/hash" ] || return 0
    if [ -s "$auth" ]; then
        [ "$(readlink /root/.ssh/authorized_keys)" = "$auth" ] ||
            { echo 'SSH disabled. Unexpected root key path.' >&2; return 1; }
    fi
    running && return 0
    if [ ! -s "$host" ]; then
        rm -f "$host.new"
        dropbearkey -t ed25519 -f "$host.new" >/dev/null
        chmod 600 "$host.new"
        mv "$host.new" "$host"
        sync
    fi
    /usr/sbin/dropbear "$@" -j -k -r "$host" -P "$pid"
}
stop() {
    if running; then kill "$n"; fi
}
case "${1:-}" in
    start) start ;;
    stop) stop ;;
    password) password ;;
    key)
        local_setup
        echo 'Paste one ssh-ed25519 PUBLIC key line and press Enter'
        read -r kind key comment
        [ "$kind" = ssh-ed25519 ] && [ "${#key}" -eq 68 ] &&
            echo "$key" | grep -Eq '^AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]+$' ||
            { echo 'Invalid Ed25519 public key format'; exit 1; }
        printf '%s %s\n' "$kind" "$key" > "$auth.new"
        chmod 600 "$auth.new"
        mv "$auth.new" "$auth"
        rm -f "$store/off"
        sync
        start
        dropbearkey -y -f "$host"
        ;;
    disable) local_setup; : > "$store/off"; sync; stop ;;
    enable) local_setup; rm -f "$store/off"; sync; start ;;
    status)
        if running; then echo 'SSH running'; else echo 'SSH stopped'; fi
        if [ -s "$host" ]; then dropbearkey -y -f "$host"; fi ;;
    *) echo 'Usage: s31-ssh password|key|enable|disable|status|start|stop'; exit 2 ;;
esac
'''
RATE = r'''#!/bin/sh
set -eu
file=/persist/etc/s31-data-rate
case "${1:-}" in
    stop) exit 0 ;;
    start)
        rate=12
        if [ -r "$file" ]; then read -r rate < "$file" || rate=6; fi
        case "$rate" in 6|12) ;; *) rate=6;; esac ;;
    6|12) mountpoint -q /persist || exit 1; rate=$1 ;;
    *) echo 'Usage: s31-rate 6|12'; exit 2 ;;
esac
set -- "$1" /sys/module/*/parameters/legacy_mbps
if [ "$#" != 2 ] || [ ! -w "$2" ]; then
    echo 'No unique writable legacy_mbps. Leaving radio alone.'
    [ "$1" = start ] && exit 0
    exit 1
fi
echo "$rate" > "$2"
[ "$(cat "$2")" = "$rate" ]
if [ "$1" != start ]; then
    umask 077
    echo "$rate" > "$file.new"
    mv "$file.new" "$file"
    echo "Saved $rate Mbps"
fi
'''
STATUS = r'''#!/bin/sh
echo 'S31 daily'
cat /proc/uptime
ip -4 addr show wlan0
ip route
wpa_cli -i wlan0 status | grep -E '^(wpa_state|freq|ip_address)='
iw dev wlan0 link | grep -E 'signal:|tx bitrate:|Not connected'
for k in data_6m legacy_mbps tx_amsdu_advertised; do
    for f in /sys/module/*/parameters/"$k"; do
        if [ -r "$f" ]; then echo "$k=$(cat "$f")"; fi
    done
done
if [ -s /run/s31-dropbear.pid ]; then echo 'SSH PID file present. See s31-ssh status.'; fi
df -h /persist /tmp
cat /proc/mtd
free -h
'''
def need(ok,msg):
    if not ok: raise SystemExit('Stopped: '+msg)
def run(*args,cwd=None):
    sp.run([str(x) for x in args],cwd=cwd,check=True)
def git(root,*args):
    return sp.check_output(['git','-C',str(root),*args],text=True).strip()
def write(p,body,mode=0o644):
    p.parent.mkdir(parents=True,exist_ok=True)
    need(not p.exists() and not p.is_symlink(),'existing file '+str(p))
    p.write_text(body)
    p.chmod(mode)
def options(s,settings):
    for k,v in settings.items():
        key='BR2_'+k
        pat=r'^(?:'+key+r'=.*|# '+key+r' is not set)$'
        if re.search(pat,s,re.M): s=re.sub(pat,key+'='+v,s,flags=re.M)
        else: s=s.rstrip()+'\n'+key+'='+v+'\n'
    return s
def setup(root,lean):
    config=root/CFG
    s=config.read_text()
    need('wifi-patches' in s and 'esp32-s31/overlay' in s,'unexpected defconfig')
    folder=root/PATCHES
    names=sorted(p.name[:4] for p in folder.glob('*.patch'))
    need(names==['%04d'%i for i in range(1,7)],'expected exactly Wi-Fi patches 0001 to 0006')
    ratefile=folder/'0004-s31-legacy-rates.patch'
    original=ratefile.read_text()
    line='+static unsigned int sm_legacy_mbps = 6;'
    need(original.count(line)==1,'unexpected rate patch')
    ratefile.write_text(original.replace(line,line.replace('6;','12;')).replace('default 6. N selects','default 12. N selects'))
    # Fail before a lengthy build if the vendor Dropbear init layout differs.
    mk=(root/BR/'package/dropbear/dropbear.mk').read_text()
    scripts=set(re.findall(r'S[0-9][0-9]dropbear\b',mk))
    need(scripts=={'S50dropbear'},'review buildroot/package/dropbear/dropbear.mk for the SSH init name')
    ov=root/OV
    for rel,body in [('etc/init.d/S50dropbear',SSH),('etc/init.d/S39s31-rate',RATE),('usr/bin/s31-status',STATUS)]:
        write(ov/rel,body,0o755)
        run('sh','-n',ov/rel)
    for name,init in [('s31-ssh','S50dropbear'),('s31-rate','S39s31-rate')]:
        write(ov/'usr/bin'/name,'#!/bin/sh\nexec /etc/init.d/'+init+' "$@"\n',0o755)
    home=ov/'root/.ssh'
    home.mkdir(parents=True,exist_ok=True)
    home.chmod(0o700)
    (home/'authorized_keys').symlink_to('/persist/etc/s31-ssh/authorized_keys')
    write(root/BOARD/'daily-busybox.fragment','CONFIG_NC=y\nCONFIG_MKPASSWD=y\nCONFIG_HEXDUMP=y\nCONFIG_FEATURE_SHADOWPASSWDS=y\nCONFIG_ASH_BUILTIN_PRINTF=y\nCONFIG_ASH=y\nCONFIG_MOUNT=y\nCONFIG_USE_BB_CRYPT=y\nCONFIG_USE_BB_CRYPT_SHA=y\n')
    frag='$(BR2_EXTERNAL_ESP32_S31_PATH)/board/esp32-s31/daily-busybox.fragment'
    cur=re.search(r'^BR2_PACKAGE_BUSYBOX_CONFIG_FRAGMENT_FILES="(.*)"$',s,re.M)
    packages=['BUSYBOX','DROPBEAR','DROPBEAR_SMALL']
    if not lean:
        packages+=['NANO','HTOP','IPERF3','LIBCURL','LIBCURL_CURL','CA_CERTIFICATES']
        curl=(root/BR/'package/libcurl/Config.in').read_text()
        if 'config BR2_PACKAGE_LIBCURL_OPENSSL' in curl:
            if not re.search(r'^BR2_PACKAGE_LIBCURL_(?:OPENSSL|MBEDTLS|GNUTLS|WOLFSSL|LIBRESSL)=y$',s,re.M):
                s=options(s,{'PACKAGE_LIBCURL_NONE':'n'})
                packages+=['OPENSSL','LIBCURL_OPENSSL']
    opts={'PACKAGE_'+x:'y' for x in packages}
    opts['PACKAGE_BUSYBOX_CONFIG_FRAGMENT_FILES']='"'+((cur.group(1)+' ') if cur else '')+frag+'"'
    if 'BR2_PACKAGE_DROPBEAR_DISABLE_REVERSEDNS' in (root/BR/'package/dropbear/Config.in').read_text():
        opts['PACKAGE_DROPBEAR_DISABLE_REVERSEDNS']='y'
    config.write_text(options(s,opts))
    return packages
def verify_config(out,packages):
    c=(out/'.config').read_text().splitlines()
    missing=[x for x in packages if x!='DROPBEAR_SMALL' and 'BR2_PACKAGE_'+x+'=y' not in c]
    need(not missing,'Kconfig did not enable '+', '.join(missing)+'. Review '+str(out/'.config'))
    need(any('daily-busybox.fragment' in line for line in c),'BusyBox fragment missing')
    need('BR2_PACKAGE_LIBCURL_NONE=y' not in c or 'LIBCURL' not in packages,'curl TLS provider disabled')
    need(any('wifi-patches' in line for line in c),'Wi-Fi patch directory missing')
def verify_target(out,lean):
    target=out/'target'
    init=target/'etc/init.d'
    need((init/'S50dropbear').read_text()==SSH,'unexpected Dropbear startup script')
    need(not [x for x in init.glob('S*dropbear*') if x.name!='S50dropbear'],'extra SSH init script')
    pub=target/'root/.ssh/authorized_keys'
    need(pub.is_symlink() and os.readlink(pub)=='/persist/etc/s31-ssh/authorized_keys','root key path changed by board packaging')
    need(re.search(r'^root:x:0:0:[^:]*:/root:',(target/'etc/passwd').read_text(),re.M),'check root home and account setup')
    need(os.path.lexists(target/'etc/shadow'),'missing shadow file')
    tools=['dropbear','dropbearkey','nc','hexdump','mkpasswd','s31-ssh','s31-rate','s31-status']
    if not lean: tools+=['nano','htop','iperf3','curl']
    for t in tools:
        need(any(os.path.lexists(target/d/t) for d in ['bin','sbin','usr/bin','usr/sbin']),'target missing '+t)
    driver=out/'build'/('linux-'+REV)/'drivers/net/wireless/espressif/esp32s31_softmac.c'
    code=driver.read_text()
    for flag in ['sm_eapol_basic = true','sm_legacy_mbps = 12','sm_tx_amsdu = false','sm_tx_ampdu = 0','sm_tx_amsdu_advertised','sm_data_6m = true']:
        need(flag in code,'driver check failed for '+flag)
    print('Target and six-patch driver checks passed.')
def images(root,out):
    files=[]
    for d in [out/'images',root/'dist',root/'output',root/'images']:
        if d.is_dir(): files.extend(d.rglob('*.bin'))
    boards=[p for p in files if 'waveshare' in str(p.relative_to(root)).lower() and 'zero' in str(p.relative_to(root)).lower()]
    if not boards:
        boards=[p for p in root.rglob('*.bin') if 'waveshare' in str(p.relative_to(root)).lower() and 'zero' in str(p.relative_to(root)).lower() and 'build' not in p.relative_to(root).parts]
    for f in sorted(set(boards)):
        if f.is_file():
            size=f.stat().st_size
            need(0<size<=32*1024**2,'unexpected Waveshare file size '+str(f))
            print(size,'bytes',hashlib.sha256(f.read_bytes()).hexdigest(),f)
    for f in (out/'images').glob('rootfs.*'):
        if f.is_file(): print('Rootfs artifact',f.name,f.stat().st_size,'bytes')
    need(boards,'no Waveshare Zero binary identified. Check board packaging output before proceeding.')
    print('No flash performed. File sizes alone cannot validate partition fit. Use the board packaging checks.')
def stream_make(cmd,root,log,goal,interval=30):
    """Tee all bytes immediately, including partial prompts. WSL/Linux only."""
    with log.open('ab',buffering=0) as f, selectors.DefaultSelector() as sel:
        marker='\n--- '+time.strftime('%Y-%m-%d %H:%M:%S')+'  make '+goal+' ---\n'
        f.write(marker.encode())
        print(marker,end='',flush=True)
        proc=sp.Popen(cmd+[goal],cwd=root,stdout=sp.PIPE,stderr=sp.STDOUT,bufsize=0)
        sel.register(proc.stdout,selectors.EVENT_READ)
        last=time.monotonic()
        try:
            while True:
                if not sel.select(interval):
                    if proc.poll() is None:
                        quiet=int(time.monotonic()-last)
                        print(f'\n[make {goal} PID {proc.pid}, no output for {quiet}s. Check the process tree if this persists.]',flush=True)
                    continue
                block=os.read(proc.stdout.fileno(),65536)
                if not block: break
                last=time.monotonic()
                f.write(block)
                sys.stdout.buffer.write(block)
                sys.stdout.buffer.flush()
            code=proc.wait()
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
            raise
        finally:
            proc.stdout.close()
        f.write(('\n--- make '+goal+' exited '+str(code)+' ---\n').encode())
    if code:
        raise SystemExit('Build stopped (make '+goal+' exit '+str(code)+'). Review '+str(log)+' before continuing.')
    print('make '+goal+' finished.',flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lean',action='store_true',help='Dropbear, nc and board helpers only')
    parser.add_argument('--configure-only',action='store_true')
    parser.add_argument('--resume',type=Path,help='resume an existing daily worktree after reviewing the error')
    args=parser.parse_args()
    os.environ['PATH']='/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
    src=Path.cwd().resolve()
    need((src/CFG).is_file() and not git(src,'rev-parse','--show-prefix'),'run in the top of the original S31 WSL repository')
    need(not re.search(r'\s',str(src)),'use a WSL path without spaces')
    base=git(src,'rev-parse','--verify',BASE+'^{commit}')
    if not args.resume:
        pin=git(src,'rev-parse',base+':buildroot')
        need((src/BR/'Makefile').is_file(),'initialize the existing buildroot submodule first')
        run('git','-C',src/BR,'cat-file','-e',pin+'^{commit}')
        name='s31-daily-'+('lean-' if args.lean else '')+time.strftime('%Y%m%d-%H%M%S')
        root=src.parent/name
        need(not root.exists(),'destination exists, try again in a second')
        print('Daily worktree',root,'base',base,flush=True)
        run('git','worktree','add','-b',name,root,base)
        run('git','clone','--local','--no-checkout',src/BR,root/BR)
        run('git','checkout','--detach',pin,cwd=root/BR)
        packages=setup(root,args.lean)
        print('Changes are in the separate branch and remain uncommitted.')
        run('git','status','--short',cwd=root)
        out=root/'out-buildroot-esp32s31'
        need(not out.exists(),'expected a fresh output directory')
        out.mkdir()
        (out/'.daily-packages').write_text(' '.join(packages))
    else:
        root=args.resume.resolve()
        need(root.parent==src.parent and root.name.startswith('s31-daily-') and git(root,'rev-parse','--show-toplevel')==str(root),'unexpected resume location')
        out=root/'out-buildroot-esp32s31'
        packages=(out/'.daily-packages').read_text().split()
    print('Build folder:',root,flush=True)
    print('Resume from the original repo: python3',Path(__file__).resolve(),'--resume',root,flush=True)
    # The original download cache may be populated. No existing image or output is reused.
    cmd=['make','TARGET=esp32s31','OUT_ROOT='+str(out),'BR2_DL_DIR='+str(src/'cache/downloads/buildroot')]
    log=out/'daily.log'
    def build(goal):
        stream_make(cmd,root,log,goal)
    if not args.resume or not (out/'.config').exists(): build('config')
    verify_config(out,packages)
    print('Kconfig checked. Log:',log,flush=True)
    if args.configure_only:
        print('Configuration only requested. No image build started.',flush=True)
        return
    build('image')
    verify_config(out,packages)
    verify_target(out,'NANO' not in packages)
    images(root,out)
if __name__=='__main__':
    try: main()
    except (OSError,sp.CalledProcessError) as exc: sys.exit(str(exc))
