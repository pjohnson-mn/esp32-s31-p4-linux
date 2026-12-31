'use strict';
const $=id=>document.getElementById(id);

let running=false, greedy=false, online=false, stopped=false, marks=[], chart=[], latest=0;
let count=0, first=null, max=96, runSeed=0, pending=false;
const pairs=['limit','temp','k'];
function fail(message=''){
  $('error').textContent=message; $('error').hidden=!message;
}
function telemetry(e){
  if(!('cpu0' in e))return;
  for(const i of [0,1,'a']){
    const v=i==='a'?e.appcpu:e['cpu'+i];
    $('c'+i).textContent=v==null?'—':(v/10).toFixed(1)+'%';
    $('m'+i).value=v??0;
  }
  const mib=(v,dec)=>v==null?'—':(v/1024).toFixed(dec);
  $('avail').textContent=mib(e.available,1)+' / '+mib(e.total,1)+' MiB';
  $('rss').textContent=mib(e.rss,2)+' MiB';
  $('peak').textContent=mib(e.peak,2)+' MiB';
}
async function call(path,body){
  const opts={cache:'no-store',credentials:'omit'};
  if(path!=='status')opts.method='POST';
  if(path==='generate'){
    const b=new Uint8Array(8+body.prompt.length);
    b.set([body.prompt.length,body.limit-1,body.temp,body.k]);
    let seed=body.seed;
    if(seed==null){
      const words=new Uint32Array(1);
      do{crypto.getRandomValues(words);}while(!words[0]);
      seed=words[0];
    }
    new DataView(b.buffer).setUint32(4,seed,true);
    b.set(new TextEncoder().encode(body.prompt),8);
    opts.body=b;opts.headers={'Content-Type':'application/octet-stream'};
  }
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),12000);
  let r;
  try{r=await fetch('/'+path,{...opts,signal:controller.signal});}
  finally{clearTimeout(timer);}
  if(!r.ok)throw Error((await r.json()).error||'Check the board connection.');
  return r;
}
function ready(ok){
  online=ok;
  $('link').classList.toggle('ok',ok);
  $('network').textContent=ok?'S31 connected':'S31 offline';
  if(!running)$('generate').disabled=!ok;
}
let checking=false;
const disconnected='Board unreachable. Check Wi-Fi and Story Lab on port 8081.';
async function status(){
  if(running||checking||document.hidden)return;
  checking=true;
  try{
    const data=await (await call('status')).json();
    if(running)return;
    ready(data.online);telemetry(data);
    if($('error').textContent===disconnected)fail();
    $('uid').textContent='UID '+data.uid;
    $('network').textContent=data.busy?'S31 busy':'S31 connected';
    $('generate').disabled=data.busy||!online;
  }catch(e){if(!running){ready(false);fail(disconnected);}}
  finally{checking=false;}
}
document.addEventListener('visibilitychange',status);
function update(){
  const raw=$('prompt').value;
  $('prompt').setCustomValidity(/^[ -~]*$/.test(raw)?'':'Use one line with printable ASCII characters.');
  $('chars').textContent=raw.length+' / 160';
  $('greedy').setAttribute('aria-pressed',String(greedy));
  $('sample').setAttribute('aria-pressed',String(!greedy));
  for(const id of ['temp','k'])$(id).disabled=$(id+'Slide').disabled=greedy;
  $('random').disabled=greedy;
  $('seed').disabled=greedy||$('random').checked;
  $('seed').placeholder=greedy?'0 · deterministic':'New seed each run';
  $('seed').setCustomValidity(!$('seed').disabled && !(+$('seed').value>=1 && +$('seed').value<=4294967295)?'Use an integer from 1 to 4294967295.':'');
  if($('empty').hidden===false)$('max').textContent=' / '+$('limit').value;
}
for(const id of pairs){
  $(id+'Slide').oninput=()=>{$(id).value=$(id+'Slide').value;update();};
  $(id).oninput=()=>{if($(id).validity.valid)$(id+'Slide').value=$(id).value;update();};
}
$('prompt').oninput=$('seed').oninput=update;
$('sample').onclick=()=>{if(greedy)$('random').checked=true;greedy=false;update();};
$('greedy').onclick=()=>{greedy=true;$('random').checked=false;$('seed').value='';update();};
$('random').onchange=()=>{if($('random').checked)$('seed').value='';else $('seed').value=runSeed||42;update();};
function preset(name){
  if(!name)return;
  const lily=name==='lily', robot=name==='robot';
  greedy=lily;
  $('prompt').value=lily?'Once upon a time':name==='free'?'The tiny computer wanted to':'Once upon a time, a little robot';
  $('limit').value=lily?40:96;$('temp').value='0.80';$('k').value=12;
  $('random').checked=!robot&&!lily;$('seed').value=robot?'2236182566':'';
  pairs.forEach(id=>$(id+'Slide').value=$(id).value);
  $('examples').value='';update();
}
$('examples').onchange=e=>preset(e.target.value);
$('reset').onclick=()=>preset('default');
function plot(){
  const c=$('graph'),s=devicePixelRatio||1,w=c.clientWidth,h=c.clientHeight;
  if(!w||!h)return;
  c.width=w*s;c.height=h*s;
  const ctx=c.getContext('2d');
  ctx.scale(s,s);
  ctx.strokeStyle='#e9eae7';ctx.lineWidth=1;
  for(let i=0;i<4;i++){
    const y=.5+Math.floor((h-1)*i/3);
    ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();
  }
  if(!chart.length){$('axis').textContent='tokens/s';return;}
  const high=Math.max(...chart,1)*1.15;
  const end=running?Math.max(Math.min(max,24),count):Math.max(count,2);
  const x=i=>3+(w-6)*(i+1)/(end-1), y=r=>h-1-(h-3)*r/high;
  const trail=new Path2D();
  trail.moveTo(0,y(chart[0]));
  chart.forEach((r,i)=>trail.lineTo(x(i),y(r)));
  const last=x(chart.length-1);
  const fill=new Path2D(trail);
  fill.lineTo(last,h);fill.lineTo(0,h);fill.closePath();
  const grad=ctx.createLinearGradient(0,0,0,h);
  grad.addColorStop(0,'#ff652c40');grad.addColorStop(1,'#ff652c02');
  ctx.fillStyle=grad;ctx.fill(fill);
  ctx.strokeStyle='#ef5827';ctx.lineWidth=2;ctx.lineJoin='round';ctx.stroke(trail);
  ctx.fillStyle='#ef5827';ctx.beginPath();ctx.arc(last,y(chart.at(-1)),3,0,Math.PI*2);ctx.fill();
  $('axis').textContent='Latest '+chart.at(-1).toFixed(2)+' tok/s';
}
new ResizeObserver(plot).observe($('graph'));
function clean(){
  marks=[];chart=[];count=0;first=null;latest=0;
  $('words').textContent=$('prefix').textContent='';
  $('rate').textContent=$('elapsed').textContent=$('first').textContent='—';
  $('count').textContent='0';$('max').textContent=' / '+$('limit').value;
  $('state').textContent='Idle';$('details').textContent='No story history';
  $('story').hidden=true;$('empty').hidden=false;
  $('copy').disabled=$('clear').disabled=true;
  plot();
}
$('clear').onclick=()=>{clean();runSeed=0;fail();};
$('copy').onclick=async()=>{
  try{
    if(navigator.clipboard && window.isSecureContext)await navigator.clipboard.writeText($('story').textContent);
    else{
      const text=document.createElement('textarea');
      text.value=$('story').textContent;
      text.className='clip';document.body.append(text);
      try{text.select();if(!document.execCommand('copy'))throw Error('Copy unavailable');}
      finally{text.remove();}
    }
    $('copy').lastElementChild.textContent='Copied';
    setTimeout(()=>$('copy').lastElementChild.textContent='Copy',1500);
  }catch{fail('Clipboard unavailable. Select the story text and copy it manually.');}
};
function handle(e){
  telemetry(e);
  if(e.type==='error')throw Error(e.error);
  if(e.type==='start'){
    pending=false;runSeed=e.seed;
    $('details').textContent=e.prompt+' prompt tokens · Seed '+e.seed;
    $('state').textContent='Reading prompt…';
    $('generate').disabled=false;
    return;
  }
  latest=e.ms;
  if(e.type==='prefill')$('state').textContent='Reading prompt · '+e.done;
  if(e.type==='token'){
    count=e.count;marks.push(e.ms);
    if(count===1){first=e.ms;$('first').textContent=first;}
    if(!stopped)$('state').textContent='Generating…';
    const view=$('story'),follow=view.scrollHeight-view.scrollTop-view.clientHeight<40;
    $('words').append(document.createTextNode(e.text));
    if(follow)view.scrollTop=view.scrollHeight;
    if(count>1){
      const start=Math.max(0,count-9),span=e.ms-marks[start];
      chart.push(span>0?(count-1-start)*1000/span:0);
    }
  }
  $('count').textContent=count;
  $('elapsed').textContent=(latest/1000).toFixed(3);
  if(count>1&&latest>first)$('rate').textContent=(Math.floor(100000*(count-1)/(latest-first))/100).toFixed(2);
  if(e.type==='done')$('state').textContent=e.reason;
  plot();
}
function busy(on){
  running=on;pending=on;stopped=false;
  $('params').disabled=$('reset').disabled=on;
  $('generate').disabled=on||!online;
  $('generate').classList.toggle('running',on);
  $('action').setAttribute('href',on?'#halt':'#go');
  $('verb').textContent=on?'Stop':'Generate';
  $('story').classList.toggle('busy',on);
  $('state').classList.toggle('active',on);
  $('copy').disabled=on||!$('story').textContent;
  $('clear').disabled=on;
  plot();
}
$('setup').onsubmit=async e=>{
  e.preventDefault();
  if(running){
    if(stopped||pending)return;
    stopped=true;$('verb').textContent='Stopping…';$('generate').disabled=true;
    try{await call('stop');}catch(e){fail(e.message);}
    return;
  }
  if(!online)return;
  max=+$('limit').value;
  const data={prompt:$('prompt').value,limit:max,seed:greedy?0:$('random').checked?null:+$('seed').value,
    temp:greedy?80:Math.round(100*+$('temp').value),k:greedy?12:+$('k').value};
  fail();clean();busy(true);
  $('empty').hidden=true;$('story').hidden=false;
  $('prefix').textContent=data.prompt;$('state').textContent='Starting…';$('details').textContent='';
  if(matchMedia('(max-width:760px)').matches)$('generate').scrollIntoView({block:'start'});
  try{
    const reader=(await call('generate',data)).body.getReader();
    let buffer='',done=false;
    const decoder=new TextDecoder();
    for(;;){
      const next=await reader.read();
      if(next.done)break;
      buffer+=decoder.decode(next.value,{stream:true});
      const lines=buffer.split('\n');buffer=lines.pop();
      for(const line of lines){
        if(!line)continue;
        const msg=JSON.parse(line);handle(msg);
        if(msg.type==='done')done=true;
      }
    }
    if(!done)throw Error('Stream interrupted. Check Wi-Fi and the board.');
  }catch(e){fail(e.message);$('state').textContent='Interrupted';}
  finally{busy(false);status();}
};
$('prompt').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();if(!running)$('setup').requestSubmit();}};
window.addEventListener('pageshow',e=>{if(e.persisted){clean();preset('default');}});
update();status();setInterval(status,3000);
