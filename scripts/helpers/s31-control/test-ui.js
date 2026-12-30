// Offline unit tests of the UI state transitions using minimal element stubs.
const fs=require('fs'),vm=require('vm'),assert=require('node:assert');
class E {
 constructor(id){this.id=id;this.tag={};this.value='';this.children=[];this.classList={toggle(){}};this.hidden=['inspect','notice'].includes(id);this.clientWidth=535;this.clientHeight=205;this.style={};this.offsetWidth=120}
 append(...els){this.children.push(...els)}
 replaceChildren(...els){this.children=els}
 querySelector(k){return this.tag[k]??=new E(k)}
 setAttribute(k,v){this[k]=v}
 getBoundingClientRect(){return {left:0}}
 async click(){if(this.onclick)await this.onclick()}
 focus(){}
 contains(){return false}
 get options(){return this.children}
 createTHead(){return this}
 createTBody(){return this}
 insertRow(){let r=new E('tr');this.append(r);return r}
 insertCell(){let d=new E('td');this.append(d);return d}
}
async function test(){
 const html=fs.readFileSync('index.html','utf8'),preview=fs.readFileSync('S31-Control-Preview.html','utf8');
 const doc=new E('root'),el=id=>doc.querySelector(id);
 const sections=Array.from(html.matchAll(/<section[^>]+id="(\w+)"/g),m=>el(m[1]));
 const nav=Array.from(html.matchAll(/id="(\w+Btn)"/g),m=>el(m[1]));
 for(const id of ['cpu','net'])el(id).nextElementSibling=new E('tip');
 el('pace').value='5';
 const env={document:{getElementById:el,createElement:e=>new E(e),querySelector:el,querySelectorAll:k=>k==='nav button'?nav:sections,addEventListener(){}},window:{addEventListener(){}},URL,Blob,AbortController,setTimeout(){},clearTimeout(){},console,Option:E,TextDecoder,TextEncoder,structuredClone,btoa,atob};
 vm.createContext(env);
 const s=preview.split('<script>')[1].split('</script>')[0];
 vm.runInContext(s,env);
 await new Promise(setImmediate);
 assert.equal(el('status').textContent,'Demo');
 assert(!/NaN|undefined/.test(el('cpu').innerHTML+el('net').innerHTML));
 await el('inspectBtn').click();assert.equal(el('panels').children.length,9);
 await el('appsBtn').click();assert.equal(el('applist').children[0].children.length,3);
 await el('new').click();assert.equal(el('filename').value,'hello.py');
 await el('write').click();assert.equal(el('applist').children[0].children.length,4);
 await el('filesBtn').click();assert.equal(el('filelist').children[0].children.length,4);
 await el('processesBtn').click();assert(el('proclist').children[0].children.length>=3);
 await el('logsBtn').click();assert(el('output').textContent);
 await el('hardwareBtn').click();assert.equal(el('inventory').children[0].children.length,9);
 await el('overviewBtn').click();assert(!el('overview').hidden);
 assert.equal(el('message').textContent,'');
 console.log('PASS offline UI state transitions for seven tabs and editor');
}
test().catch(e=>{console.error(e);process.exitCode=1})
