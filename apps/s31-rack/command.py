#!/usr/bin/env python3
"""Python client for SC01. Setup and disable use SSH. All other actions use TCP."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import struct
import subprocess
import sys
import time

import deploy

HERE = Path(__file__).resolve().parent
PORT = 31332
READ = ('ping', 'caps', 'status', 'apps')
WRITE = ('start', 'stop', 'restart')
APP = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,44}\.(?:sh|py)')


def read_key(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_size > 66:
        raise ValueError('Expected a small regular key file.')
    if os.name == 'posix' and (st.st_mode & 0o077 or st.st_uid != os.getuid()):
        raise ValueError('Use an owner-only key file (chmod 600).')
    raw = path.read_bytes()
    if not re.fullmatch(rb'[0-9a-f]{64}(?:\r?\n)?', raw):
        raise ValueError('Expected 64 lowercase hexadecimal digits in the key file.')
    return bytes.fromhex(raw.decode('ascii'))


def get_key(path, create=False):
    if create and not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_CREAT|os.O_WRONLY|os.O_EXCL, 0o600), 'wb') as f:
            f.write(secrets.token_hex(32).encode()+b'\n')
    return read_key(path)


def frame(body):
    return struct.pack('!H', len(body)) + body


def exact(s, n, deadline):
    data = bytearray()
    while len(data) < n:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Response deadline exceeded')
        s.settimeout(remaining)
        block = s.recv(n-len(data))
        if not block:
            raise ConnectionError('Connection closed. Check authorization, addresses and key.')
        data.extend(block)
    return bytes(data)


def request(board, key, command, *, port=PORT):
    """One request per connection. Never retry a command implicitly."""
    raw = command.encode('ascii')
    if not 1 <= len(raw) <= 80 or len(key) != 32:
        raise ValueError('Invalid command length or key length')
    deadline = time.monotonic()+12
    with socket.create_connection((str(board),port),timeout=4) as s:
        hello = exact(s,20,deadline)
        if hello[:4] != b'SC01':
            raise ValueError('Unexpected protocol version')
        query = frame(secrets.token_bytes(16)+raw)
        tag = hmac.digest(key,b'Q'+hello+query,'sha256')
        s.sendall(query+tag)
        header = exact(s,2,deadline)
        size = int.from_bytes(header,'big')
        if not 1 <= size <= 4096:
            raise ValueError('Response too large or empty')
        body = exact(s,size,deadline)
        tag = exact(s,32,deadline)
        expected = hmac.digest(key,b'R'+hello+query+header+body,'sha256')
        if not hmac.compare_digest(expected,tag):
            raise ValueError('Response authentication failed')
        reply = json.loads(body.decode('ascii'))
        if type(reply) is not dict or type(reply.get('ok')) is not bool:
            raise ValueError('Unexpected response schema')
        return reply


def text_command(action, app, confirm):
    if action in WRITE:
        if not app or not APP.fullmatch(app) or confirm != app:
            raise ValueError(f'Use {action} APP --confirm APP with the same exact filename.')
        return f'{action} {app} confirm'
    if action not in READ or app or confirm:
        raise ValueError('This action takes no application name or confirmation.')
    return action


def provision(args, key):
    from command_setup import payload
    script = payload(args.action, args.board, key, args.pc, args.allow_app)
    cmd = ['ssh','-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20',
           '-o','ServerAliveInterval=15','-o','ForwardAgent=no','-o','ClearAllForwardings=yes',
           'root@'+str(args.board),'sh -s']
    if subprocess.run(cmd,input=script).returncode:
        raise RuntimeError('Setup did not complete. Check deploy.py status before retrying.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=deploy.ipv4)
    p.add_argument('action',choices=('setup','disable')+READ+WRITE)
    p.add_argument('app',nargs='?')
    p.add_argument('--allow-app',action='append',default=[],metavar='SCRIPT',
                   help='During setup allow this exact installed script. Repeat for more.')
    p.add_argument('--pc',type=deploy.ipv4,help='PC source IP at setup, default from the SSH connection')
    p.add_argument('--key-file',type=Path,help='Per-board secret file, outside the checkout')
    p.add_argument('--confirm',metavar='SCRIPT',help='Repeat the exact app name for a state change')
    args=p.parse_args()
    if args.action!='setup' and (args.allow_app or args.pc):
        p.error('Only setup accepts --pc or --allow-app')
    if args.action in ('setup','disable') and (args.app or args.confirm):
        p.error('Unexpected positional app or --confirm')
    path=args.key_file or Path.home()/'.s31-rack'/(str(args.board)+'.key')
    if args.action=='disable':
        provision(args,None)
        return
    if args.action=='setup' and HERE.parents[1] in path.resolve().parents:
        p.error('Keep the key outside the checkout')
    key=get_key(path,create=args.action=='setup')
    if args.action=='setup':
        provision(args,key)
        print('Checking the live TCP listener...')
        for attempt in range(5):
            try:
                result=request(args.board,key,'caps')
                break
            except (OSError,ValueError):
                if attempt==4:
                    raise RuntimeError('Installed but TCP proof failed. Check source IP, routing, key and deploy.py status.')
                time.sleep(1)
    else:
        text=text_command(args.action,args.app,args.confirm)
        try:
            result=request(args.board,key,text)
        except (OSError,ValueError):
            if args.action in WRITE:
                print('Outcome uncertain. Check apps before any retry.',file=sys.stderr)
            raise
    print(json.dumps(result,indent=2))
    if not result['ok']:
        sys.exit(1)


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,RuntimeError) as exc:
        sys.exit(str(exc))
