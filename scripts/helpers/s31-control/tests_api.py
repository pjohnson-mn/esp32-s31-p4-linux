"""Integration tests against a fresh Linux host build in a temporary directory."""
from test import *
from discovery import report
import test
def http_tests(l):
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.link=l
        server.host='127.0.0.1:'+str(server.server_port)
        url='http://'+server.host
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def api(op,token=TOKEN,origin=url,**fields):
            body=json.dumps(dict(op=op,**fields)).encode()
            headers={'Origin':origin,'Content-Type':'application/json','X-S31':token}
            req=urllib.request.Request(url+'/api',body,headers)
            with urllib.request.urlopen(req,timeout=10) as r:return json.load(r)['result']
        def rejects(op,code=400,**fields):
            try:api(op,**fields)
            except urllib.error.HTTPError as e:assert e.code==code,(e.code,code)
            else:raise AssertionError(op)
        for f in ['/','/ui.js','/dashboard.js']:assert urllib.request.urlopen(url+f).status==200
        rejects('status',403,token='')
        rejects('list',403,origin='https://invalid.example')
        rejects('shutdown')
        rejects('create',name='../config',data='')
        assert api('status')['schema']==1
        assert api('processes')['rows']
        assert api('hardware')['complete']
        pkg=api('package',data=base64.b64encode((ROOT/'examples/memory.zip').read_bytes()).decode())
        assert pkg['name']=='memory.py'
        def code(s):return base64.b64encode(s.encode()).decode()
        rev=api('create',name='hello.py',data=code('print(1)'))['rev']
        rev2=api('save',name='hello.py',data=code('print(2)'),rev=rev)['rev']
        rejects('save',name='hello.py',data=code('print(3)'),rev=rev)
        api('rename',name='hello.py',new='hi.py',rev=rev2)
        api('start',name='hi.py')
        waitfor(lambda:'2\n' in api('log',name='hi.py'))
        waitfor(lambda:any(f['state']=='Exit 0' and f['name']=='hi.py' for f in api('list')))
        api('remove',name='hi.py',rev=rev2)
        rejects('read',name='hi.py')
        server.shutdown()
        print('PASS authenticated HTTP, static assets, package, rename, execution, stale edit, hardware and deletion')
def fixture():
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        script=(ROOT/'discover.sh').read_text()
        for prefix in ['/proc/','/sys/','/dev/']:script=script.replace(prefix,d+prefix)
        for path in ['dev/gpiochip0','sys/class/pwm/pwmchip0/npwm','sys/bus/iio/devices/iio:device0/name',
                     'proc/device-tree/soc/i2c@1/status','proc/interrupts','sys/class/tty/console/active']:
            f=root/path;f.parent.mkdir(exist_ok=True,parents=True);f.write_bytes(b'disabled\x00')
        prop=root/'proc/device-tree/soc/pinctrl@123/gpio-reserved-ranges'
        prop.parent.mkdir(parents=True)
        prop.write_bytes(bytes.fromhex('0000001a0000000700000021000000020000003a00000002'))
        inv=report(subprocess.check_output(['sh','-s'],input=script.encode()))
        assert inv['complete'] and len(inv['interfaces'])==8
        for k,v in {'ADC':'IIO device only','GPIO':'Device node found','I2C':'Disabled in tree',
                    'PWM':'Linux class found','SPI':'No matching path','Interrupts':'IRQ table present'}.items():
            assert inv['interfaces'][k]['observation']==v,k
        assert 'disabled' in inv['interfaces']['I2C']['evidence'][0]['value']
        assert '26–32, 33–34, 58–59' in inv['interfaces']['GPIO']['note']
        assert not report(b'')['complete']
        print('PASS empty, partial and simulated hardware inventory')
if __name__=='__main__':
    fixture()
    with tempfile.TemporaryDirectory() as d:
        test.work=Path(d)
        l=session()
        try:http_tests(l)
        finally:l.call('shutdown');l.close()
