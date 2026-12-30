'use strict';
const token=location.hash.slice(1)||sessionStorage.getItem('s31');
if(token){sessionStorage.setItem('s31',token);history.replaceState(null,'','/')}
const by=id=>document.getElementById(id);
let current='overview',items=[],dirty=false,revision=null,back='apps',older,processRows=[],inventory=null;
async function rpc(op,extra={},signal){
 const r=await fetch('/api',{method:'POST',headers:{'X-S31':token||'', 'Content-Type':'application/json'},body:JSON.stringify({op,...extra}),signal});
 const data=await r.json();if(!r.ok)throw Error(data.error||'Could not connect');return data.result;
}
function msg(t='',err=false){let el=by('message');el.hidden=!t;el.classList.toggle('warn',err);el.textContent=t}
function act(fn){return async function(){
 if(this.busy)return;this.busy=true;msg();
 try{await fn()}catch(e){msg(e.message,true)}finally{this.busy=false}
}}
function click(id,fn){by(id).onclick=act(fn)}
function btn(t,fn,cl='',off=false){let b=document.createElement('button');b.textContent=t;b.onclick=act(fn);b.className=cl;b.disabled=off;return b}
function elem(tag,t,cl=''){const x=document.createElement(tag);x.textContent=t;x.className=cl;return x}
function table(id,heads,rows,empty){
 const root=by(id);root.replaceChildren();
 if(!rows.length){root.append(elem('p',empty||'No matching items.','notes'));return}
 const t=document.createElement('table'),h=t.createTHead().insertRow(),b=t.createTBody();
 for(let s of heads)h.append(elem('th',s));
 for(let row of rows){const tr=b.insertRow();for(let cell of row)tr.insertCell().append(...[cell].flat())}
 root.append(t)
}
function download(name,b){
 let a=document.createElement('a');a.download=name;a.href=URL.createObjectURL(b);a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
const raw=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function enc(v){if(v.length>65536)throw Error('64 KiB maximum');return btoa(Array.from(v,x=>String.fromCharCode(x)).join(''))}
function checkDirty(){return !dirty||confirm('Discard unsaved changes?')}
async function show(id,skip=false){
 if(!skip&&!checkDirty())return;
 dirty=false;current=id;
 document.querySelectorAll('main>section').forEach(x=>x.hidden=x.id!==id);
 document.querySelectorAll('nav button').forEach(x=>x.setAttribute('aria-pressed',x.id===(id==='editor'?back:id)+'Btn'));
 if(id==='overview')charts();
 if(id==='inspect'&&last)details(last);
 if(id==='logs')await loadItems();
 if(id==='hardware'&&!inventory)await discover();
 await refreshTab(true)
}
document.querySelectorAll('nav button').forEach(b=>click(b.id,()=>show(b.id.slice(0,-3))));
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=''}};
async function refreshTab(force=false){
 try{
 if(current==='apps'||current==='files'){
   if(force||!by(current).contains(document.activeElement)||document.activeElement.tagName!=='INPUT')await loadItems()
 }else if(current==='logs'&&(force||by('follow').checked))await logs();
 else if(current==='processes')await procs();
 }catch(e){msg(e.message,true)}
}
async function command(op,name){
 await rpc(op,{name});await loadItems();msg(name+' · '+op+' requested')
}
function checkbox(f,key,label){
 const c=document.createElement('input');c.type='checkbox';c.checked=f[key];c.setAttribute('aria-label',label+' '+f.name);
 c.onchange=async()=>{c.disabled=true;try{await rpc('policy',{name:f.name,auto:f.auto,retry:f.retry,[key]:c.checked});f[key]=c.checked;msg('Saved policy for '+f.name)}catch(e){c.checked=!c.checked;msg(e.message,true)}finally{c.disabled=false}};
 return c
}
async function loadItems(){
 items=await rpc('list');
 const apps=items.filter(f=>f.state!=='File');
 by('counts').textContent=apps.filter(f=>f.pid).length+' running · '+apps.length+' installed · 16 slots';
 const select=by('source'),before=select.value;
 if(Array.from(select.options).slice(1).map(o=>o.value).join('/')!==apps.map(f=>f.name).join('/')){
 select.replaceChildren(new Option('Kernel',''),...apps.map(f=>new Option(f.name,f.name)));select.value=before}
 table('applist',['Script','Status','PID','Uptime','Auto','Retry','Actions'],apps.map(f=>{
   const k=f.name,active=f.pid||f.state==='Retry pending';
   return [k,elem('span',f.state,f.pid?'tag':f.state==='Stopped'?'small':'warn'),f.pid||'—',f.pid?duration(f.age):'—',
   checkbox(f,'auto','Start automatically'),checkbox(f,'retry','Retry'),[
    btn(active?'Stop':'Start',()=>command(active?'stop':'start',k),active?'':'primary'),
    btn('Restart',()=>command('restart',k),'',!f.pid),btn('Logs',async()=>{select.value=k;await show('logs')}),
    btn('Edit',()=>edit(f),'',!!active)]]
 }),'Create a Python or shell script, upload one in Files, or import the included memory.zip example.');
 table('filelist',['Name','Bytes','Status','Actions'],items.map(f=>{
 const name=f.name,off=!!f.pid||f.state==='Retry pending';
 return [name,f.size.toLocaleString(),f.state,[
 btn('Edit',()=>edit(f),'',off),
 btn('Download',async()=>download(name,new Blob([raw((await rpc('read',{name})).data)]))),
 btn('Rename',async()=>{const v=prompt('New filename',name);if(!v||v===name)return;const {rev}=await rpc('read',{name});await rpc('rename',{name,new:v,rev});await loadItems()},'',off),
 btn('Remove',async()=>{const {rev}=await rpc('read',{name});if(confirm('Permanently remove '+name+' and its policy?')){await rpc('remove',{name,rev});await loadItems()}},'danger',off)]]
 }),'No files yet. Upload examples/heartbeat.sh to get started.')
}
async function edit(f=null,pkg=null){
 let body=pkg?.text??(current==='apps'?'print("Hello from the S31")\n':'');
 revision=null;
 if(f){
   let r=await rpc('read',{name:f.name});
   body=new TextDecoder('utf-8',{fatal:true}).decode(raw(r.data));
   if(body.includes('\0'))throw Error('Binary file. Use Download.');
   revision=r.rev
 }
 back=current;by('filename').value=f?.name||pkg?.name||(back==='apps'?'hello.py':'notes.txt');
 by('filename').disabled=!!f;by('src').value=body;
 by('auto').checked=!!pkg?.auto;by('retry').checked=!!pkg?.retry;
 by('write').textContent=pkg?'Install script':'Save file';
 await show('editor');highlight();dirty=!!pkg;by('src').focus()
}
function highlight(){
 const s=by('src').value,p=by('paint');p.replaceChildren();
 const re=/#.*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b(?:if|for|while|do|done|in|fi|then|else|elif|break|from|import|return|try|except|def|class|function|with|as|echo|print|sleep|True|False|None|and|or|not|continue|export|exit|[0-9]+)\b/g;
 let i=0;
 for(const m of s.matchAll(re)){
   p.append(s.slice(i,m.index),elem('span',m[0],m[0][0]==='#'?'comment':/^['"]/.test(m[0])?'str':/^\d/.test(m[0])?'num':'kw'));i=m.index+m[0].length
 }
 p.append(s.slice(i)+'\n');by('src').onscroll();
 by('size').textContent=new TextEncoder().encode(s).length.toLocaleString()+' / 65,536 bytes · UTF-8 · LF';
 by('policies').hidden=!!revision||!(/\.(py|sh)$/).test(by('filename').value)
}
by('src').onscroll=()=>{by('paint').scrollTop=by('src').scrollTop;by('paint').scrollLeft=by('src').scrollLeft};
by('src').oninput=by('filename').oninput=()=>{dirty=true;highlight()};
by('src').onkeydown=e=>{if(e.key==='Tab'){e.preventDefault();e.target.setRangeText('    ',e.target.selectionStart,e.target.selectionEnd,'end');e.target.oninput()}};
click('cancel',()=>show(back));
click('write',async()=>{
 const name=by('filename').value,data=enc(new TextEncoder().encode(by('src').value));
 const apply=!by('policies').hidden&&(by('auto').checked||by('retry').checked);
 if(apply&&by('auto').checked&&!confirm('Start this script automatically on future supervisor launches?'))return;
 const r=await rpc(revision?'save':'create',{name,data,rev:revision});
 revision=r.rev;dirty=false;
 try{if(apply)await rpc('policy',{name,auto:by('auto').checked,retry:by('retry').checked})}
 catch(e){await show(back,true);throw Error('File saved. Policy failed. '+e.message)}
 await show(back,true);msg(name+' saved. '+(/\.(py|sh)$/.test(name)?'Use Applications to start it.':''))
});
click('new',()=>edit());click('newfile',()=>edit());click('reload',loadItems);
function pick(zip){
 const input=by('picker');input.accept=zip?'.zip':'';input.value='';
 input.onchange=act(async()=>{
   const f=input.files[0];if(!f)return;
   if(f.size>(zip?100000:65536))throw Error('File too large');
   const bytes=new Uint8Array(await f.arrayBuffer());
   if(zip){const data=btoa(Array.from(bytes,x=>String.fromCharCode(x)).join(''));return edit(null,await rpc('package',{data}))}
   await rpc('create',{name:f.name,data:enc(bytes)});await loadItems();msg('Uploaded '+f.name)
 });input.click()
}
click('install',()=>pick(true));click('upload',()=>pick(false));
async function logs(){
 const name=by('source').value;
 const output=await rpc(name?'log':'kernel',name?{name}:{});
 if(name!==by('source').value)return;
 by('output').textContent=output||'No output yet.';if(by('follow').checked)by('output').scrollTop=by('output').scrollHeight
}
by('source').onchange=act(async()=>{by('output').textContent='';await logs()});
async function procs(){
 const now=await rpc('processes'),t=now.at-(older?.at||now.at),map=new Map(older?.rows.map(r=>[r[0]+':'+r[5],+r[4]]));
 processRows=now.rows.map(([pid,comm,state,rss,cpu,start])=>{
 const d=cpu-map.get(pid+':'+start);return [pid,comm,state,n(+rss,' KiB'),t>0&&d>=0?d/(10*t):-1,n(cpu/1000,' s',2)]
 }).sort((a,b)=>b[4]-a[4]||a[0]-b[0]);older=now;drawProcs()
}
function drawProcs(){
 const key=by('filter').value.toLowerCase();
 table('proclist',['PID','Process','State','Resident','CPU','CPU time'],processRows.filter(r=>(r[0]+' '+r[1]).toLowerCase().includes(key)).map(r=>r.map((c,i)=>i===4?(c<0?'—':n(c,'%',1)):c)))
}
by('filter').oninput=drawProcs;
async function discover(){
 by('export').disabled=true;by('inventory').textContent='Reading kernel metadata…';
 inventory=await rpc('hardware');
 if(!inventory.complete)msg('Report incomplete. Try the standalone discovery command.',true);
 table('inventory',['Interface','Linux evidence','What to verify'],Object.entries(inventory.interfaces).map(([k,v])=>[
 k,[elem('span',v.observation,v.evidence.length?'tag':'small'),
 elem('p',v.evidence.filter(x=>x.source!=='info').slice(0,3).map(x=>x.value).join(' · '),'notes')],v.note]));
 by('evidence').textContent=inventory.raw;by('export').disabled=false
}
click('probe',discover);
click('export',()=>download('s31-hardware-'+Date.now()+'.json',new Blob([JSON.stringify(inventory,null,2)],{type:'application/json'})));
