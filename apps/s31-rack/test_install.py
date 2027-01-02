"""Linux integration test. Use an unprivileged account, Zig 0.14.1 and qemu-riscv32.

The remote filesystem is a temporary directory. Only the test copy of the
binary substitutes a dummy GPIO. No network SSH connection or board required.
"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time

import deploy
import command
import command_setup
import secrets
from test import QEMU, record, until

boot = deploy.BOOT
original = deploy.HERE
uid = os.getuid()


def checksum(s):
    return hashlib.sha256(s.encode()).hexdigest()


def simulate(root, sock):
    def file(path, body, mode=0o644):
        f = root/path.lstrip('/')
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
        f.chmod(mode)
        return f

    def mock(name, script):
        return file('bin/'+name,'#!/bin/sh\n'+script+'\n',0o755)

    def adapt(s):
        s = s.replace('PATH=/usr/sbin:/usr/bin:/sbin:/bin',f'PATH={root}/bin:/usr/bin:/bin')
        s = s.replace('cd / ||',f'cd {root} ||')
        s = s.replace('0:[-d]',str(uid)+':[-d]').replace('id -u)" = 0','id -u)" = '+str(uid))
        s = s.replace('"${f#/persist}"','"'+str(root)+'${f#'+str(root)+'/persist}"')
        s = re.sub(r'(?<![A-Za-z0-9./$}])/(sys/class/net/wlan0|persist|etc|mnt|run|proc/mounts|tmp/s31-control.sock)(?=[/ "\s])',
                   str(root)+r'/\1',s)
        return s.replace('in '+str(root)+'/etc/default/userapp.', 'in /etc/default/userapp.')

    key = secrets.token_bytes(32)
    def run(action, good=True, helper=False, corrupt=False, allowed=()):
        provisioning = action in ('setup', 'disable')
        if provisioning:
            b = command_setup.payload(action,'192.0.2.6',key,None,allowed)
        elif helper:
            b = boot['payload'](action)
        else:
            b = deploy.payload(action,'192.0.2.6',1)
        s = adapt(b.decode())
        for body in boot['HOOKS'].values():
            s = s.replace(checksum(body),checksum(adapt(body)))
        # Redirect the test-only destination and adjust the templated digest.
        s = s.replace('192.0.2.6 1\n','127.0.0.1 1\n').replace(
            checksum('192.0.2.6 1\n'),checksum('127.0.0.1 1\n'))
        s = s.replace('[ -c /dev/gpiochip0 ]','[ -c /dev/null ]')
        assert str(root)+'/mnt/apps/s31-rack' in s or helper
        if not helper:
            s = s.replace(checksum(control),checksum(adapt(control)))
        if provisioning:
            s = s.replace("192.0.2.6\n","127.0.0.1\n")
        if corrupt:
            assert action in ('install','setup') and r'\0177\0105' in s
            s=s.replace(r'\0177\0105',r'\0000\0105',1)
        proc = subprocess.run(['sh','-s'],cwd=root,input=s,env=dict(os.environ,SSH_CONNECTION='127.0.0.1 50000 127.0.0.1 22'),
                              capture_output=True,text=True,timeout=85)
        assert (proc.returncode==0)==good,(action,proc.stdout,proc.stderr)
        return proc.stdout+proc.stderr

    state=root/'run/s31-rack'
    state.parent.mkdir()
    mounts=file('proc/mounts',f'mtd:persist {root}/persist jffs2 rw 0 0\nmtd:storage {root}/mnt jffs2 rw 0 0\n')
    hook=file('persist/usr/local/bin/startup-program',boot['STOCK'],0o755)
    flag=file('persist/etc/default/userapp',boot['DEFAULT'])
    ntp=file('persist/etc/default/ntpd','ENABLED=1\n')
    cfg=file('persist/etc/ntp.conf','server local.test\n')
    for f in (hook,flag,ntp,cfg):
        g=root/f.relative_to(root/'persist')
        g.parent.mkdir(parents=True,exist_ok=True)
        g.symlink_to(f)
    for name in ['S95userapp','S47ntpd']:
        file('etc/init.d/'+name,'#!/bin/sh\nexit 0\n',0o755)
    mock('sync',':')
    mock('uname','echo riscv32')
    mock('pidof','echo 20')
    mock('ip','echo "inet 192.0.2.8/24"')
    mock('wpa_cli',"""case "$3" in
    status) echo wpa_state=COMPLETED ;;
    list_networks) printf 'network id / ssid / bssid / flags\\n0\\ttest\\tany\\t[CURRENT]\\n' ;;
    esac""")
    file('sys/class/net/wlan0/flags','0x1003\n')
    file('sys/class/net/wlan0/carrier','1\n')
    file('mnt/apps/s31cc','#!/bin/sh\nread -r line\nprintf "1 3\\ncc1"\n',0o700)
    # Keep the release executable intact. Exercise its exact upload and missing GPIO failure.
    control = (original/'s31-rack').read_text()
    runner = f'"{shutil.which(QEMU)}" -L "{root}" -cpu rv32,d=false '
    control = control.replace('"$home/s31-rack.bin" watch',runner+'"$home/s31-rack.bin" watch')
    deploy.HERE = root/'src'
    command_setup.HERE = deploy.HERE
    for name in ['s31-rack.bin','SHA256SUMS','build.sh']:
        deploy.HERE.mkdir(exist_ok=True)
        shutil.copy(original/name,deploy.HERE/name)
    file('src/s31-rack',control)
    app = root/'mnt/apps/s31-rack'
    try:
        assert 'absent' in run('status')
        hook.write_text('#!/bin/sh\nexit 7\n')
        assert 'Left untouched' in run('install',False) and not app.exists()
        hook.write_text(boot['STOCK'])
        mounts.chmod(0o000)
        run('install',False)
        mounts.chmod(0o644)
        assert not app.exists()
        assert 'verification failed' in run('install',False,corrupt=True)
        assert not app.exists() and hook.read_text()==boot['STOCK']
        assert 'Boot settings unchanged' in run('install',False)
        assert (app/'s31-rack.bin').read_bytes()==(original/'s31-rack.bin').read_bytes()
        assert hook.read_text()==boot['STOCK'] and flag.read_text()==boot['DEFAULT']
        run('uninstall')
        print('PASS upload, failed GPIO launch, storage and custom hook protection')
        source = (original/'rack.c').read_text()
        a,b = source.index('static int wire('),source.index('static char buf')
        source=source[:a]+'''static int wire(void){
    (void)request;
    if(ready("s31-heartbeat"))return 13;
    for(;;)if(wait_seconds(1))return 14;
}
''' + source[b:]
        file('src/rack.c',source)
        subprocess.run(['sh','build.sh'],cwd=deploy.HERE,check=True)
        run('install')
        assert 'rack-only' in run('status',helper=True)
        run('enable',helper=True)
        run('wifi-on',helper=True)
        assert 'rack=on Wi-Fi retry=on' in run('status')
        run('wifi-off',helper=True)
        run('disable-cc',helper=True)
        assert 'rack-only' in run('status',helper=True)
        run('uninstall')
        assert flag.read_text()=='ENABLED=0\n' and hook.read_text()==boot['STOCK']
        print('PASS standalone rack and independent Control Center / Wi-Fi toggles')
        hook.write_text(adapt(boot['BOOT_WIFI']))
        flag.write_text('ENABLED=1\n')
        old=hook.read_bytes()
        run('install')
        run('install')
        run('stop')
        assert 's31-rack down' in run('status')
        # Force the boot script to stay in its IPv4 loop while we check the workers.
        mock('ip','exit 0')
        mock('sleep','if [ "$1" = 2 ]; then /bin/sleep .2; else /bin/sleep .5; fi')
        # A new boot loses the transient pause from the previous wifi-off.
        (root/'run/s31-wifi.pause').unlink(missing_ok=True)
        launcher=subprocess.Popen([str(hook)],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        until(lambda:record(state,'udp')[0]>0 and record(state,'wire')[0]>0,5)
        assert launcher.poll() is None and 'running' in run('status')
        assert launcher.wait(timeout=15)==0
        assert 'OK cc1 replied, IP label 0.0.0.0' in (root/'run/s31-boot.status').read_text()
        assert 'WPA completed' in (root/'run/s31-wifi.log').read_text()
        print('PASS repeat install, both workers before DHCP, Wi-Fi retry and offline CC')
        mock('sleep','exec /bin/sleep "$@"')
        victim = record(state,'wire')[0]
        peer = record(state,'udp')[0]
        assert victim > 1 and Path(f'/proc/{victim}/comm').read_text().strip()=='s31-heartbeat'
        assert int(Path(f'/proc/{victim}/stat').read_text().split()[3])==record(state,'manager')[0]
        os.kill(victim,signal.SIGKILL)
        until(lambda:record(state,'wire')[1]==2)
        assert record(state,'udp')[0]==peer
        run('restart')
        assert 's31-heartbeat running' in run('status')
        if os.environ.get('S31_LONG_TEST'):
            assert 'Combined CPU' in run('measure')
        if os.environ.get('S31_COMMAND_TEST'):
            for name in ('build-command.sh','auth.zig','command.h'):
                shutil.copy(original/name,deploy.HERE/name)
            subprocess.run(['sh','build-command.sh'],cwd=deploy.HERE,check=True)
            before=hook.read_bytes()
            assert 'Upload mismatch' in run('setup',False,corrupt=True)
            assert not (app/'command.conf').exists()
            assert 's31-heartbeat running' in run('status')
            def ready():
                try:
                    return command.request('127.0.0.1',key,'ping')['reply']=='pong'
                except OSError:
                    return False
            run('setup')
            until(ready)
            assert 'Wi-Fi commands=on' in run('status')
            assert 'disable before' in run('uninstall',False)
            assert 'disable before' in run('install',False)
            assert (app/'command.conf').stat().st_mode & 0o777 == 0o600
            assert command.request('127.0.0.1',key,'stop demo.sh confirm')['error']=='not_allowed'
            original_key=key
            key=secrets.token_bytes(32)
            assert 'Different key' in run('setup',False)
            key=original_key
            assert ready()
            run('setup',allowed=['demo.sh'])
            until(ready)
            assert (app/'command.conf').read_text().endswith('demo.sh\n')
            assert 's31-heartbeat running' in run('restart')
            until(ready)
            run('disable')
            assert 'Wi-Fi commands=off' in run('status')
            assert not (app/'command.conf').exists() and not ready()
            assert (app/'s31-rack.bin').read_bytes()==(deploy.HERE/'s31-rack.bin').read_bytes()
            assert before==hook.read_bytes()
            print('PASS opt-in, policy, persisted restart, disable, boot hook unchanged')
        run('uninstall')
        assert not app.exists() and old==hook.read_bytes() and ntp.read_text()=='ENABLED=1\n'
        print('PASS heartbeat recovery, restart, uninstall, exact v3 Wi-Fi hook restoration')
    finally:
        if state.is_dir():
            (state/'stop').touch()
            until(lambda:not (state/'manager').exists())
        deploy.HERE = command_setup.HERE = original


if __name__=='__main__':
    if not uid or Path('/dev/gpiochip0').exists() or not shutil.which(QEMU):
        raise SystemExit('Use a non-root Linux host, QEMU and no physical GPIO.')
    with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1',31331))
        simulate(Path(tmp),sock)
