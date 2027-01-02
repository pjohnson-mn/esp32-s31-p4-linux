"""Exercise the release ELF and a test-only link to the real host cc1 supervisor."""
import hmac
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager

import command
import command_setup
from test import QEMU, until

ROOT=Path(__file__).resolve().parent
LOOP='127.0.0.1'


def check_rejected(fn):
    try:
        fn()
    except (ConnectionError,ValueError):
        return
    raise AssertionError('Unexpected acceptance')


@contextmanager
def rack(folder,key,allowed=(),cc_fd=None):
    cfg=folder/'mnt/apps/s31-rack/command.conf'
    cfg.parent.mkdir(parents=True,exist_ok=True)
    cfg.write_text('\n'.join([key.hex(),LOOP,LOOP,*allowed])+'\n')
    cfg.chmod(0o600)
    binary=ROOT/'s31-rack-command.bin'
    fds=()
    if cc_fd is not None:
        # The locked-down test host only supports socketpairs. Preserve cc1
        # framing and SO_PEERCRED. Substitute just the connect in a test copy.
        for name in ('rack.c','auth.zig','build-command.sh'):
            shutil.copy(ROOT/name,folder/name)
        h=(ROOT/'command.h').read_text()
        h=h.replace('int fd=sc(socket,1,1|NONBLOCK,0);',f'int fd=sc(dup,{cc_fd},0,0);')
        h=h.replace('if(sc(connect,fd,&addr,sizeof addr)||','(void)addr; if(')
        (folder/'command.h').write_text(h)
        subprocess.run(['sh','build-command.sh'],cwd=folder,check=True)
        binary=folder/'s31-rack-command.bin'
        fds=(cc_fd,)
    (folder/'stop').unlink(missing_ok=True)
    with subprocess.Popen([QEMU,'-L',str(folder),'-cpu','rv32,d=false',str(binary),
                           'watch',LOOP,'1'],cwd=folder,pass_fds=fds) as p:
        try:
            def ready():
                try:
                    return command.request(LOOP,key,'ping')['reply']=='pong'
                except OSError:
                    return False
            until(ready,10)
            yield
        finally:
            (folder/'stop').touch()
            try:
                p.wait(timeout=6)
            except subprocess.TimeoutExpired:
                p.kill()
                raise
        assert p.returncode==0


def exchange(key,nonce=None):
    with socket.create_connection((LOOP,command.PORT),timeout=3) as s:
        banner=command.exact(s,20,time.monotonic()+3)
        if nonce is None:
            query=command.frame(secrets.token_bytes(16)+b'ping')
            msg=query+hmac.digest(key,b'Q'+banner+query,'sha256')
            for b in msg:
                s.sendall(bytes([b]))
            deadline=time.monotonic()+3
            n=int.from_bytes(command.exact(s,2,deadline),'big')
            assert b'pong' in command.exact(s,n,deadline)
            command.exact(s,32,deadline)
            return msg
        s.sendall(nonce)
        assert not s.recv(1024)


def bad_reply(key):
    with socket.socket() as listener:
        listener.bind((LOOP,0))
        listener.listen(1)
        def server():
            with listener.accept()[0] as s:
                s.sendall(b'SC01'+secrets.token_bytes(16))
                command.exact(s,54,time.monotonic()+3)
                s.sendall(command.frame(b'{"ok":true}')+bytes(32))
        t=threading.Thread(target=server,daemon=True)
        t.start()
        check_rejected(lambda:command.request(LOOP,key,'ping',port=listener.getsockname()[1]))
        t.join(timeout=4)
        assert not t.is_alive()


def run():
    if os.geteuid()==0 or Path('/dev/gpiochip0').exists():
        raise SystemExit('Run unprivileged on Linux without a GPIO device')
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        key=command.get_key(folder/'pc.key',True)
        assert len(key)==32 and command.get_key(folder/'pc.key')==key
        def ask(s):
            return command.request(LOOP,key,s)
        with rack(folder,key):
            assert ask('caps')['commands']==['ping','caps','status']
            assert ask('status')['slot']==1
            assert ask('apps')['error']=='cc_unavailable'
            assert ask('start demo.sh confirm')['error']=='not_allowed'
            check_rejected(lambda:command.request(LOOP,secrets.token_bytes(32),'ping'))
            msg=exchange(key)
            exchange(key,msg)
            exchange(key,b'\xff\xff')
            assert ask('ping')['reply']=='pong'
            print('PASS release RV32, fragmented request, new challenge, wrong key, read-only policy, no CC')
        bad_reply(key)
        check_rejected(lambda:command.text_command('start','demo.sh','different.sh'))
        check_rejected(lambda:command_setup.payload('setup','192.0.2.1',key,None,['bad name.sh']))
        print('PASS response verification, client confirmation and configuration checks')

        cc=ROOT.parent/'s31-control'
        build=folder/'cc'
        build.mkdir()
        for name in ('control.c','metrics.h','radio.h','hardware.h','emulate.h','discover.sh','build.sh'):
            shutil.copy(cc/name,build/name)
        subprocess.run(['bash','build.sh','--host'],cwd=build,check=True,env=dict(os.environ,EMULATE='1'))
        store=folder/'store'
        store.mkdir()
        (store/'demo.sh').write_text('sleep 90\n')
        (store/'other.py').write_text('print(1)\n')
        link,relay=socket.socketpair()
        with link, relay, subprocess.Popen([str(build/'host-test/s31cc'),LOOP],cwd=folder,
                                          stdin=relay,stdout=relay) as ccproc:
            relay.close()
            try:
                with rack(folder,key,['demo.sh'],link.fileno()):
                    caps=ask('caps')
                    assert caps['cc'] and 'restart' in caps['commands'],caps
                    def apps():
                        result=ask('apps')
                        assert result['ok'],result
                        return {a['name']:a for a in result['apps']}
                    initial=apps()
                    assert initial['demo.sh']['control'] and not initial['other.py']['control']
                    (store/'later.sh').write_text('echo hello\n')
                    assert 'later.sh' in apps()
                    assert ask('start other.py confirm')['error']=='not_allowed'
                    assert ask('start demo.sh')['error']=='invalid_command'
                    assert apps()['demo.sh']['state']=='Stopped'
                    for action in ('start','restart','stop'):
                        q=command.text_command(action,'demo.sh','demo.sh')
                        assert ask(q)['accepted']
                        state='Stopped' if action=='stop' else 'Running'
                        until(lambda:apps()['demo.sh']['state']==state,7)
                    print('PASS dynamic app discovery, named permissions, confirmation, start, restart, stop')
            finally:
                link.close()
                ccproc.wait(timeout=8)


if __name__=='__main__':
    run()
