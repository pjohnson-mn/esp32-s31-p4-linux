"""Use only on Linux with a host build. No access to a real S31."""
import tempfile,time,threading,os,sys,subprocess,base64,urllib.request,urllib.error,shutil
from control import *

def expect_error(fn):
    try: fn()
    except ValueError: return
    raise AssertionError("Expected rejection")

def session():
    l=Link([str(ROOT/'host-test'/'s31cc'),'127.0.0.1'],work)
    l.board='127.0.0.1'
    return l

def waitfor(fn):
    for i in range(100):
        if fn(): return
        time.sleep(.08)
    raise AssertionError('Timeout')

def verify(l):
    def row():return next(f for f in l.run(dict(op='list')) if f['name']=='demo.sh')
    assert l.run(dict(op='status'))['schema']==1
    assert l.run(dict(op='processes'))['rows']
    for s in ['../x','/tmp/foo','a b','.policy','x\n','-i','a'*49]:expect_error(lambda:l.call('read',s))
    expect_error(lambda:l.call('create','big',b'a'*65537))
    l.call('create','big',b'a'*65536)
    assert l.call('read','big')==b'a'*65536
    l.call('remove','big')
    (work/'store'/'link').symlink_to('/dev/null')
    expect_error(lambda:l.call('save','link',b'x'))
    expect_error(lambda:l.call('read','link'))
    expect_error(lambda:l.call('remove','link'))
    l.call('create','demo.sh',(ROOT/'examples/heartbeat.sh').read_bytes())
    expect_error(lambda:l.call('create','demo.sh',b''))
    expect_error(lambda:l.run(dict(op='save',name='demo.sh',rev='old',data='')))
    l.call('start','demo.sh')
    waitfor(lambda:b'Hello' in l.call('log','demo.sh'))
    pid=row()['pid']
    assert pid>0
    for op in ['start','remove','save']:expect_error(lambda:l.call(op,'demo.sh'))
    l.call('restart','demo.sh')
    waitfor(lambda:row()['pid'] not in (pid,0))
    l.call('stop','demo.sh')
    waitfor(lambda:not row()['pid'])
    l.call('policy','demo.sh',b'10')
    l.call('create','counter.py',b'print("x"*12000+"END")')
    l.call('start','counter.py')
    waitfor(lambda:b'END' in l.call('log','counter.py'))
    assert len(l.call('log','counter.py'))==8192
    l.call('create','fail.sh',b'exit 2\n')
    l.call('policy','fail.sh',b'01')
    l.call('start','fail.sh')
    waitfor(lambda:b'Retry pending' in l.call('list'))
    waitfor(lambda:l.call('log','fail.sh').count(b'started')>=2)
    l.call('stop','fail.sh')
    print('PASS operations, policies, limits and retries')
    l.call('shutdown')
    l.close()
    time.sleep(.4)
    l=session()
    waitfor(lambda:row()['pid']>0)
    assert row()['auto']
    l.call('stop','demo.sh')
    waitfor(lambda:row()['pid']==0)
    l.call('remove','demo.sh')
    print('PASS policy persistence across supervisor restart')
    return l

def browser(l):
    from playwright.sync_api import sync_playwright
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as http, sync_playwright() as pw:
        http.link=l
        http.host='127.0.0.1:'+str(http.server_port)
        url='http://'+http.host+'/'
        threading.Thread(target=http.serve_forever,daemon=True).start()
        for origin,token in [(url[:-1],'bad'),('http://example.invalid',TOKEN)]:
            try:urllib.request.urlopen(urllib.request.Request(url+'api',b'{}',{'Content-Type':'application/json','Origin':origin,'X-S31':token}))
            except urllib.error.HTTPError as e:assert e.code==403
            else:raise AssertionError('unauthenticated')
        b=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox'])
        p=b.new_page(viewport=dict(width=1350,height=810))
        p.set_default_timeout(6000)
        errors=[]
        p.on('pageerror',lambda e: errors.append(str(e)))
        p.on('dialog',lambda d:d.accept())
        try:
            p.goto(url+'#'+TOKEN)
            p.wait_for_function('document.querySelector("#status").textContent==="Live"')
            p.click('#inspectBtn');p.wait_for_selector('#panels article')
            p.click('#appsBtn');p.click('#new')
            p.fill('#filename','pulse.sh')
            p.fill('#src',(ROOT/'examples/heartbeat.sh').read_text())
            p.click('#write')
            def action(s): p.locator('#applist tr').filter(has_text='pulse.sh').get_by_role('button',name=s,exact=True).click()
            action('Start');time.sleep(.3);action('Logs')
            p.wait_for_function('document.querySelector("#output").textContent.includes("Hello")')
            p.click('#appsBtn');action('Stop');time.sleep(.3)
            with p.expect_file_chooser() as chooser:p.click('#install')
            chooser.value.set_files(str(ROOT/'examples/memory.zip'))
            p.wait_for_selector('#src')
            p.click('#write')
            p.wait_for_selector('#applist tr:has-text("memory.py")')
            p.click('#filesBtn')
            p.locator('#filelist tr').filter(has_text='memory.py').get_by_text('Edit').click()
            p.fill('#src','print("tested")');p.click('#write')
            waitfor(lambda:l.call('read','memory.py')==b'print("tested")')
            p.click('#processesBtn');p.wait_for_selector('#proclist td')
            p.click('#appsBtn')
            p.screenshot(path=str(ROOT.parent/'apps.png'))
            if '--hardware' in sys.argv:
                p.click('#hardwareBtn');p.wait_for_selector('#inventory td')
                with p.expect_download() as d:p.click('#export')
                assert 'interfaces' in json.loads(d.value.path().read_bytes())
                p.screenshot(path=str(ROOT.parent/'hardware.png'))
            p.set_viewport_size(dict(width=390,height=820))
            for view in ['apps','overview','inspect','files','processes','logs']+(['hardware'] if '--hardware' in sys.argv else []):
                p.click('#'+view+'Btn')
                assert p.evaluate('document.body.scrollWidth<=innerWidth'),view
            assert not errors,errors
            print('PASS browser, access checks, editor, app, logs, ZIP, process list, responsive layout')
        except Exception:
            print(errors,p.locator('body').inner_text()[:1500])
            raise
        finally:b.close();http.shutdown()

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        work=Path(d)
        l=session()
        try:
            l=verify(l)
            if '--browser' in sys.argv: browser(l)
        finally:
            if l.p.poll() is None:
                try:l.call('shutdown')
                finally:l.close()
