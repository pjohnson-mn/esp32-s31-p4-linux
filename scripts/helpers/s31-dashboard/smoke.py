"""Optional Linux host checks. Run bash build.sh --host first. Port 8080 must be free."""
import gzip
import http.client
import json
from pathlib import Path
import socket
import subprocess
import time

def get(url='/api/status',method='GET',host=None):
    c=http.client.HTTPConnection('127.0.0.1',8080,timeout=5)
    c.request(method,url,headers={'Host':host} if host else {})
    r=c.getresponse()
    body=r.read()
    c.close()
    return r.status,body

server=subprocess.Popen(['host-test/s31dash'])
try:
    time.sleep(.6)
    assert server.poll() is None
    with socket.create_connection(('127.0.0.1',8080)) as idle:
        assert get('/health')==(200,b'ok\n')
        assert get('/unknown')[0]==404 and get('/health','POST')[0]==405
        assert get('/','HEAD')==(200,b'') and get('/','GET','localhost:8080')[0]==403
        assert gzip.decompress(get('/')[1])==Path('index.html').read_bytes()
    x=get()[1]
    assert get()[1]==x and json.loads(x)['schema']==1
    time.sleep(3.2)
    s=json.loads(get()[1])
    assert s['interval_ms']>=3000 and 0<=s['cpu']['all']['busy']<=100
    print("Passed HTTP, page, cache and JSON checks")
finally:
    server.terminate()
    server.wait()
