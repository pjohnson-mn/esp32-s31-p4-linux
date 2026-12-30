
'use strict';
const $=id=>document.getElementById(id), set=(id,v)=>$(id).textContent=v;
const colors=['#4be1b2','#ad9cff','#64b8ff','#ffbd72'];
const titles=['CPU busy','Available RAM','Wi-Fi signal','Uptime'];
const icons=['M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3','M2 6h20v11H2zM6 10v3m4-3v3m4-3v3m4-3v3M5 17v3m4-3v3m6-3v3m4-3v3','M2 9Q12 0 22 9M5 13q7-7 14 0M9 17q3-3 6 0M12 20h.1','M12 3a9 9 0 1 0 .1 0M12 7v5l4 2'];
$('tiles').innerHTML=titles.map((title,i)=>'<article class="card tile" style="--accent:'+colors[i]+'"><div class="metric"><svg class="icon" viewBox="0 0 24 24"><path d="'+icons[i]+'"/></svg>'+title+'</div><div class="value" id="val'+i+'">—</div><div class="desc" id="desc'+i+'">Waiting for data</div><svg class="mini" id="mini'+i+'" aria-hidden="true"></svg></article>').join('');
let data=[],last=null,timer,paused=false,pending=false,failures=0;
const good=Number.isFinite;
const n=(x,suffix='',p=0)=>good(x)?x.toLocaleString('en-US',{minimumFractionDigits:p,maximumFractionDigits:p})+suffix:'—';
const div=(x,d)=>good(x)?x/d:null;
const duration=s=>good(s)?(s>=86400?Math.floor(s/86400)+'d ':'')+[Math.floor(s/3600)%24,Math.floor(s/60)%60,Math.floor(s)%60].map(v=>String(v).padStart(2,'0')).join(':'):'—';
const clock=()=>new Date().toLocaleTimeString('en-GB',{hour12:false});
function tile(i,v,unit,desc){
 const el=$('val'+i);el.textContent=v;
 if(unit&&v!=='—'){const tag=document.createElement('small');tag.textContent=unit;el.append(tag)}
 set('desc'+i,desc);
}
function list(el,rows){
 el.replaceChildren();
 for(const [key,val] of rows){
  const pair=document.createElement('div'),k=document.createElement('dt'),v=document.createElement('dd');
  k.textContent=key;v.textContent=val;pair.append(k,v);el.append(pair);
 }
}
function diskView(obj){
 const el=$('disks');el.replaceChildren();
 ['/mnt','/persist','/tmp'].forEach((key,i)=>{
  const x=obj[key],a=document.createElement('div');a.className='disk';
  const pct=x?.total?100*(1-x.available/x.total):null,unit=i===1?' KiB':' MiB',scale=i===1?1024:1048576;
  const size=v=>n(v/scale,'',i===1?0:1);
  a.innerHTML='<div class="spread"><span>'+key+'</span><span>'+(x?size(x.total-x.available)+' / '+size(x.total)+unit:'—')+'</span></div><div class="rail"><div style="width:'+(pct||0)+'%;background:'+(pct>90?colors[3]:colors[i])+'"></div></div><div class="desc">'+(x?size(x.available)+unit+' free · '+(i===2?'RAM disk':'JFFS2'):'Mount unavailable')+'</div>';
  el.append(a);
 });
}
function details(s){
 const r=s.radio,m=s.memory_kib,w=s.net,g=s.driver,b=['Off','On'];
 const cpu=c=>['busy','user','system','irq','softirq','wait','idle','steal'].map((k,i)=>[['Busy','User + nice','System','Hard IRQ','Soft IRQ','I/O wait','Idle','Steal'][i],n(c?.[k],'%',1)]);
 const groups=[
 ['Core 0',cpu(s.cpu.cpu0)],['Core 1',cpu(s.cpu.cpu1)],
 ['Scheduling',[['Tasks',n(s.tasks)],['Runnable',n(s.runnable)],['Blocked',n(s.blocked)],['Forks',n(s.forks)],['Interrupts/s',n(s.irq_s)],['Context switches/s',n(s.ctxt_s)],['NET_RX softirqs/s',n(s.net_rx_softirq_s)],['NET_TX softirqs/s',n(s.net_tx_softirq_s)]]],
 ['Memory · KiB',['MemTotal','MemAvailable','MemFree','Buffers','Cached','Dirty','Slab','SReclaimable','Shmem','SwapTotal','SwapFree'].map(k=>[k,n(m[k])])],
 ['Station counters',[['Connected',duration(r.connected_s)],['Inactive',n(r.inactive_ms,' ms')],['Average signal',n(r.avg_dbm,' dBm')],['Beacon signal',n(r.beacon_dbm,' dBm')],['Received packets',n(r.rx_packets)],['Sent packets',n(r.tx_packets)],['Retries',n(r.tx_retries)],['Failures',n(r.tx_failed)],['Beacons',n(r.beacon_rx)],['Beacon losses',n(r.beacon_loss)],['Retries this interval',n(r.retries_delta)],['Failures this interval',n(r.failures_delta)],['Lost this interval',n(r.beacon_loss_delta)],['Other RX drops',n(r.rx_drop_misc)]]],
 ['wlan0 totals',[['MTU',n(w.mtu)],...['rx','tx'].flatMap(dir=>['bytes','packets','errors','drops'].map(k=>[dir.toUpperCase()+' '+k,n(w[dir+'_'+k])]))]],
 ['S31 radio policy',[['Legacy rate',n(g.legacy_mbps,' Mbps')],['Force legacy',b[g.data_6m]||'—'],['TX A-MSDU',b[g.tx_amsdu_advertised]||'—'],['EAPOL basic',b[g.eapol_basic]||'—'],['EAPOL submitted',n(g.eapol_basic_submitted)],['Legacy submitted',n(g.legacy_submitted)],['6 Mbps subset',n(g.data_6m_submitted)]]],
 ['Hardware',[['Model',s.model||'—'],['Kernel',s.kernel],['Architecture',s.arch],['IP address',s.ip],['Temperature',n(div(s.temp_mc,1000),' °C',1)],['Sensor',s.temp_source||'—']]],
 ['Control supervisor',[['Sample cost',n(s.collect_ms,' ms')],['Sample interval',n(div(s.interval_ms,1000),' s',1)],['Peak RSS',n(s.server_peak_kib,' KiB')],['CPU time so far',n(s.server_cpu_ms,' ms')],['Samples held',n(data.length)],['API version',n(s.schema)]]]
 ];
 const root=$('panels');root.replaceChildren();
 for(const [title,rows] of groups){
  const box=document.createElement('article'),h=document.createElement('h2'),dl=document.createElement('dl');box.className='card';h.textContent=title;list(dl,rows);box.append(h,dl);root.append(box)
 }
 set('raw',JSON.stringify(s,null,2));
}
const delta=(total,diff)=>n(total)+(good(diff)?'  (+'+n(diff)+')':'');
function add(s){
 if(s.schema!==1 || !good(s.sample_ms)) throw Error('Unsupported API');
 if(last && s.sample_ms<last.sample_ms)data=[];
 if(!last||s.sample_ms!==last.sample_ms){
  data.push({t:s.sample_ms,label:clock(),a:s.cpu.cpu0?.busy,b:s.cpu.cpu1?.busy,c:s.cpu.all?.busy,
   mem:div(s.memory_kib.MemAvailable,1024),sig:s.radio.dbm,rx:div(s.net.rx_Bps,1024),tx:div(s.net.tx_Bps,1024),irq:s.irq_s});
  data=data.filter(d=>s.sample_ms-d.t<=600000).slice(-121);
 }
 last=s;
 const r=s.radio,m=s.memory_kib,w=s.net,c=s.cpu.all;
 set('hostname',s.hostname||'ESP32-S31');
 set('identity',[s.model||s.arch,'Linux '+s.kernel,s.ip].join('   ·   '));
 set('updated','Updated '+clock());
 tile(0,n(c?.busy,'',1),'%',c?'Both cores':'Sampling…');
 tile(1,n(div(m.MemAvailable,1024),'',1),'MiB','of '+n(div(m.MemTotal,1024),' MiB',1));
 tile(2,n(r.dbm),'dBm',r.channel?'Channel '+r.channel:'wlan0');
 tile(3,duration(s.uptime_s),'','Since boot');
 set('link',w.carrier===1?'Link up':w.carrier===0?'Link down':'Unknown');
 $('link').classList.toggle('warn',w.carrier!==1);
 list($('wifi'),[['Frequency',n(r.mhz,' MHz')],['TX / RX PHY',n(div(r.tx_100kbps,10),'',1)+' / '+n(div(r.rx_100kbps,10),' Mbps',1)],['TX retries',delta(r.tx_retries,r.retries_delta)],['TX failed',delta(r.tx_failed,r.failures_delta)],['Beacon loss',delta(r.beacon_loss,r.beacon_loss_delta)],['Connected',duration(r.connected_s)]]);
 diskView(s.storage);
 list($('kernel'),[['Load 1 / 5 / 15 min',s.load?s.load.map(x=>n(x,'',2)).join(' / '):'—'],['Interrupts/s',n(s.irq_s)],['MAC IRQ/s',n(s.mac_irq_s)],['Other radio IRQ/s',n(s.radio_irq_s)],['Context switches/s',n(s.ctxt_s)],['Temperature',n(div(s.temp_mc,1000),' °C',1)]]);
 set('cost','Collection '+n(s.collect_ms,' ms')+' · Peak RSS '+n(s.server_peak_kib,' KiB'));
 $('save').disabled=false;
 if(!$('overview').hidden) charts(); else if(!$('inspect').hidden) details(s);
}
function shape(points,col,id,H){
 let line='',area='',first=null,prev=null,marks='';
 function close(){
  if(!prev)return;
  area+=line.slice(first.i)+'L'+prev.x+' '+H+'L'+first.x+' '+H+'Z';
  prev=null;
 }
 for(const p of points){
  if(!good(p.y)){close();continue}
  if(prev&&p.gap)close();
  if(!prev)first={x:p.x,i:line.length};
  line+=(prev?'L':'M')+p.x+' '+p.y;
  prev=p;
 }
 if(prev)marks='<circle cx="'+prev.x+'" cy="'+prev.y+'" r="3" fill="'+col+'"/>';
 close();
 return '<defs><linearGradient id="'+id+'" x2="0" y2="1"><stop stop-color="'+col+'" stop-opacity=".21"/><stop offset="1" stop-color="'+col+'" stop-opacity="0"/></linearGradient></defs><path d="'+area+'" fill="url(#'+id+')"/><path d="'+line+'" fill="none" stroke="'+col+'" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'+marks;
}
function plot(id,series,unit){
 const el=$(id),W=el.clientWidth,H=el.clientHeight-24,L=38,R=W-8;
 if(W<100)return;
 let peak=Math.max(1,...data.flatMap(p=>series.map(x=>p[x[0]]||0)));
 const max=id==='cpu'?100:Math.pow(2,Math.ceil(Math.log2(peak)));
 const end=data.at(-1).t,start=Math.min(data[0].t,end-60000),gap=Number($('pace').value)*2500;
 const x=t=>L+(t-start)/(end-start)*(R-L);
 let svg='',text=(a,b,s,anchor)=>'<text x="'+a+'" y="'+b+'" text-anchor="'+anchor+'" fill="#8c9fb0" font-family="monospace" font-size="10.5">'+s+'</text>';
 for(let i=0;i<5;i++){
  const y=8+(H-8)*i/4,v=max*(4-i)/4;
  svg+='<path d="M'+L+' '+y+'H'+R+'" stroke="#283642" stroke-dasharray="3 4"/>'+text(L-6,y+3,+v.toFixed(2)+(id==='cpu'?'%':''),'end');
  const secs=Math.round((end-start)*(4-i)/4000);
  svg+=text(L+(R-L)*i/4,H+19,i===4?'now':'−'+secs+'s',i===0?'start':i===4?'end':'middle');
 }
 let lg='';
 for(const [key,title,col] of series){
  const pts=data.map((p,i)=>({x:+x(p.t).toFixed(1),y:good(p[key])?+(H-(H-8)*p[key]/max).toFixed(1):null,gap:i&&p.t-data[i-1].t>gap}));
  svg+=shape(pts,col,'fill'+key,H);
  lg+='<span><i class="dot" style="color:'+col+'"></i>'+title+' <b>'+n(data.at(-1)[key],unit,1)+'</b></span>';
 }
 if(!data.some(p=>series.some(([k])=>good(p[k])))) svg+=text((R+L)/2,H/2,id==='cpu'?'Waiting for second sample':'Waiting for wlan0 data','middle');
 $(id+'legend').innerHTML=lg;
 el.innerHTML=svg;
 const tip=el.nextElementSibling;
 tip.hidden=true;
 el.onpointermove=e=>{
  const px=e.clientX-el.getBoundingClientRect().left;
  const p=data.reduce((best,item)=>Math.abs(x(item.t)-px)<Math.abs(x(best.t)-px)?item:best);
  tip.textContent=p.label+'\n'+series.map(([k,title])=>title+'  '+n(p[k],unit||' KiB/s',1)).join('\n');
  tip.hidden=false;tip.style.left=Math.max(0,Math.min(W-tip.offsetWidth,px+12))+'px';
 };
 el.onpointerleave=()=>tip.hidden=true;
}
function charts(){
 if(!data.length)return;
 plot('cpu',[['a','CPU 0',colors[0]],['b','CPU 1',colors[1]]],'%');
 plot('net',[['rx','Receive',colors[2]],['tx','Transmit',colors[3]]],'');
 ['c','mem','sig'].forEach((key,i)=>{
  const el=$('mini'+i),values=data.slice(-25).map(v=>v[key]),nums=values.filter(good);
  el.innerHTML='';if(nums.length<2||!el.clientWidth)return;
  const hi=Math.max(...nums),lo=Math.min(...nums),w=el.clientWidth-6;
  el.innerHTML=shape(values.map((v,k)=>({x:3+w*k/(values.length-1),y:!good(v)?null:hi===lo?18:27-21*(v-lo)/(hi-lo)})),colors[i],'miniFill'+i,34);
 });
 document.querySelector('.range').textContent=Math.round((data.at(-1).t-data[0].t)/1000)+'s history';
}
window.addEventListener('resize',()=>{if(!$('overview').hidden)charts()});
function state(){
 const label=paused?'Paused':failures?'Offline':last?'Live':'Starting';
 set('status',label);$('status').classList.toggle('warn',label!=='Live');
 $('notice').hidden=!failures;
 set('notice',failures?(last?'Connection lost. Showing the last sample. ':'Waiting for the SSH session. ')+(paused?'Updates paused.':'Retrying automatically.'):'');
}
async function poll(){
 clearTimeout(timer);
 if(paused||document.hidden||pending)return;
 pending=true;
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),8000);
 try{
  add(await rpc('status',{},controller.signal));failures=0;
  await refreshTab();
 }catch(e){failures++}
 finally{
  clearTimeout(timeout);pending=false;state();
  if(!paused&&!document.hidden)timer=setTimeout(poll,Math.max(+$('pace').value,failures?10:0)*1000);
 }
}
$('pace').onchange=poll;
document.addEventListener('visibilitychange',poll);
$('pause').onclick=()=>{
 paused=!paused;$('pause').querySelector('span').textContent=paused?'Resume':'Pause';
 $('pause').querySelector('path').setAttribute('d',paused?'M3 1L14 8L3 15Z':'M3 2h3v12H3zm7 0h3v12h-3z');state();poll();
};
$('save').onclick=()=>{
 if(!last)return;
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(last,null,2)],{type:'application/json'}));a.download='s31-'+last.sample_ms+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
};
poll();
