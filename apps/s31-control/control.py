"""S31 Control Center. The browser talks only to loopback. One OpenSSH stdio session carries all board traffic."""
import argparse, base64, hashlib, io, json, re, secrets, subprocess, sys, threading, time, webbrowser, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from ipaddress import IPv4Address
from discovery import report

ROOT = Path(__file__).resolve().parent
LIMIT = 65536
TOKEN = secrets.token_urlsafe(32)
def name(s):
    if not isinstance(s,str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,47}',s):
        raise ValueError('Use a simple name starting with a letter or number, up to 48 characters.')
    return s

def decode(s,limit=LIMIT):
    data=base64.b64decode(s,validate=True)
    if len(data)>limit: raise ValueError('File exceeds size limit')
    return data

def package(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        items=z.infolist()
        if len(items)!=2 or any(i.file_size>LIMIT or i.flag_bits&1 or i.compress_type not in (0,8) for i in items):
            raise ValueError('Expected manifest.json and one unencrypted script, up to 64 KiB each')
        m=json.loads(z.read('manifest.json'))
        entry=name(m['entry'])
        if not entry.endswith(('.py','.sh')) or m['runtime']!=('python3' if entry.endswith('.py') else 'sh'):
            raise ValueError('Use a .py or .sh entry with matching runtime')
        if type(m.get('autostart',False))!=bool or m.get('restart','never') not in ('never','on-failure'):
            raise ValueError('Bad service policy')
        if m.get('restart_delay',5)!=5: raise ValueError('The restart delay is fixed at 5 seconds')
        source=z.read(entry)
        if b'\0' in source: raise ValueError('Expected a UTF-8 script')
        return dict(name=entry,text=source.decode('utf-8-sig').replace('\r\n','\n'),
                    auto=m.get('autostart',False),retry=m.get('restart')=='on-failure')

class Link:
    def __init__(self,cmd,cwd):
        self.lock=threading.RLock()
        self.p=subprocess.Popen(cmd,cwd=cwd,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        if self.call('hello')!=b'cc1': raise RuntimeError('Unexpected supervisor version')
    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=3)
        except (OSError,subprocess.TimeoutExpired):
            self.p.kill()
    def call(self,op,file='x',data=b''):
        if len(data)>LIMIT: raise ValueError('64 KiB maximum per file')
        with self.lock:
            self.p.stdin.write(f'{op} {name(file)} {len(data)}\n'.encode()+data)
            self.p.stdin.flush()
            header=self.p.stdout.readline(128)
            if not re.fullmatch(rb'[01] [0-9]{1,5}\n',header):
                raise RuntimeError('Session closed or invalid response. Restart the PC launcher.')
            ok,n=map(int,header.split())
            if n>LIMIT: raise RuntimeError('Invalid length')
            data=self.p.stdout.read(n)
            if len(data)!=n: raise RuntimeError('Incomplete response. Reconnect and check status.')
            if not ok: raise ValueError(data.decode(errors='replace'))
            return data
    def run(self,q):
        op=q['op']; file=name(q.get('name','x'))
        if op=='package': return package(decode(q['data'],100000))
        if op=='status':
            result=json.loads(self.call(op))
            result['ip']=self.board
            return result
        if op in ('list','processes'):
            rows=[x.split('\t') for x in self.call(op).decode(errors='replace').splitlines()]
            if op=='list':
                return [dict(name=f,size=int(s),pid=int(p),state=t,auto=a=='1',retry=r=='1',age=int(d))
                        for f,s,p,t,a,r,d in sorted(rows)]
            return dict(at=time.monotonic(),rows=rows)
        if op=='hardware': return report(self.call(op))
        if op in ('kernel','log'): return self.call(op,file).decode(errors='replace')
        if op=='read':
            data=self.call(op,file)
            return dict(data=base64.b64encode(data).decode(),rev=hashlib.sha256(data).hexdigest())
        if op in ('start','stop','restart'): self.call(op,file)
        elif op=='policy':
            if type(q['auto'])!=bool or type(q['retry'])!=bool: raise ValueError('Invalid policy')
            self.call(op,file,('%d%d'%(q['auto'],q['retry'])).encode())
        elif op in ('create','save','remove','rename'):
            with self.lock:
                if op!='create':
                    prev=self.call('read',file)
                    if hashlib.sha256(prev).hexdigest()!=q['rev']: raise ValueError('File changed. Reopen it first.')
                if op=='rename':
                    new=name(q['new'])
                    if any(x['name']==file and (x['pid'] or x['auto'] or x['retry'] or x['state']=='Retry pending') for x in self.run(dict(op='list'))):
                        raise ValueError('Stop the app and clear its policies before renaming')
                    self.call('create',new,prev)
                    try: self.call('remove',file)
                    except ValueError:
                        self.call('remove',new)
                        raise
                else:
                    data=b'' if op=='remove' else decode(q['data'])
                    self.call(op,file,data)
                    return dict(rev=hashlib.sha256(data).hexdigest())
        else: raise ValueError('Unknown action')
        return True

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def setup(self):
        super().setup()
        self.connection.settimeout(15)
    def send(self,status,data,mime='application/json'):
        if not isinstance(data,bytes): data=json.dumps(data).encode()
        self.send_response(status)
        for k,v in [('Content-Type',mime),('Content-Length',str(len(data))),('Cache-Control','no-store'),
            ('Referrer-Policy','no-referrer'),('X-Content-Type-Options','nosniff'),
            ('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")]:
            self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('Host')!=self.server.host: return self.send(403,{})
        if self.path in ('/','/ui.js','/dashboard.js'):
            path='index.html' if self.path=='/' else self.path[1:]
            return self.send(200,(ROOT/path).read_bytes(),'text/html; charset=utf-8' if self.path=='/' else 'text/javascript; charset=utf-8')
        self.send(404,{})
    def do_POST(self):
        if (self.path!='/api' or self.headers.get('Host')!=self.server.host or
            self.headers.get('Origin')!='http://'+self.server.host or
            not secrets.compare_digest(self.headers.get('X-S31','').encode(),TOKEN.encode()) or
            self.headers.get('Content-Type')!='application/json'):
            return self.send(403,dict(error='Open the current link printed by the launcher.'))
        try:
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<=150000: raise ValueError('Request too large or empty')
            q=json.loads(self.rfile.read(n))
            result=self.server.link.run(q)
            self.send(200,dict(result=result))
        except (KeyError,ValueError,TypeError,zipfile.BadZipFile) as e: self.send(400,dict(error=str(e)))
        except Exception as e: self.send(502,dict(error=str(e)))

def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board',type=IPv4Address)
    parser.add_argument('--install',action='store_true')
    parser.add_argument('--replace',action='store_true')
    parser.add_argument('--shutdown',action='store_true')
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    ip=str(args.board)
    if args.replace and not args.install: parser.error('Use --replace with --install')
    if args.install and args.shutdown: parser.error('Stop before installing')
    if args.install:
        binary=ROOT/'dist'/'s31cc'
        b=binary.read_bytes()
        if b[:6]!=b'\x7fELF\x01\x01' or b[18:20]!=b'\xf3\0' or (binary.parent/'SHA256SUMS').read_text().strip()!=hashlib.sha256(b).hexdigest()+'  s31cc':
            parser.error('Missing or invalid RV32 build. Run bash build.sh from WSL.')
        subprocess.run([sys.executable,str(ROOT/'s31-put.py'),str(binary),'--dir','apps','--host',ip]+(['--replace'] if args.replace else []),check=True)
    # Mount the known RC1 Python partition as root before running any apps.
    script="""set -e
cd /
test -f /mnt/apps/s31cc && test ! -L /mnt/apps/s31cc || { echo 'Install s31cc first' >&2; exit 1; }
[ -x /mnt/apps/s31cc ] || chmod 700 /mnt/apps/s31cc
python3 --version >&2 || echo 'Python unavailable. Shell apps can still run.' >&2
exec /mnt/apps/s31cc """+ip
    ssh=['ssh','-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20',
         '-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','root@'+ip]
    if args.shutdown:
        subprocess.run(ssh+['exec /mnt/apps/s31cc '+ip+' --shutdown'],check=True)
        return
    link=Link(ssh+[script],ROOT)
    link.board=ip
    try:
        with ThreadingHTTPServer(('127.0.0.1',0),Handler) as http:
            http.link=link
            http.host='127.0.0.1:'+str(http.server_port)
            url='http://'+http.host+'/#'+TOKEN
            print('Private local URL (keep this window open):',url,flush=True)
            print('Ctrl+C closes the PC console. Managed apps continue on the S31.',flush=True)
            if not args.no_browser: webbrowser.open(url)
            http.serve_forever()
    finally: link.close()

if __name__=='__main__':
    try: run()
    except KeyboardInterrupt: pass
    except (OSError,RuntimeError,subprocess.CalledProcessError,ValueError) as e: sys.exit(str(e))
