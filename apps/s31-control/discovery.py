"""Read-only inventory, also works before installing the Control Center."""
import argparse, datetime, json, subprocess
from ipaddress import IPv4Address
from pathlib import Path

NOTES={
'GPIO':'A gpiochip still needs line ownership and header mapping checks.',
'I2C':'Adapter names do not establish which pins are routed. No address sweep was performed.',
'SPI':'Linux can register a controller without exposing spidev. Exclude flash and PSRAM buses.',
'UART':'A tty may be a placeholder or console. Keep the recovery console free.',
'PWM':'A pwmchip does not establish a free channel or routed output.',
'ADC':'An IIO device alone does not establish ADC support. No sample values were read.',
'Timers':'Clock sources and events describe kernel timing. User timers need a separate test.',
'Interrupts':'Kernel interrupt counters do not establish GPIO edge event support.'}

def report(data):
    system={}; rows={k:[] for k in NOTES}
    raw=data.decode('utf-8','replace')
    for line in raw.splitlines():
        parts=line.split('\t',2)
        if len(parts)!=3: continue
        key,kind,value=parts
        if key=='System':system[kind]=value.strip()
        if key in rows:rows[key].append(dict(source=kind,value=value.strip()))
    result={}
    for key,entries in rows.items():
        kinds={e['source'] for e in entries}
        verdict=next((label for k,label in [('device','Device node found'),('channel','Voltage channel exposed'),('class','Linux class found'),('proc','IRQ table present'),('candidate','IIO device only'),('tree','Device tree only')] if k in kinds),'No matching path')
        trees=[e['value'] for e in entries if e['source']=='tree']
        if verdict=='Device tree only' and all('status=disabled' in t for t in trees):
            verdict='Disabled in tree'
        if kinds=={'console-candidate'}: verdict='USB serial only'
        note=NOTES[key]
        if key=='GPIO':
            ranges=[]
            for e in entries:
                if e['source']!='reserved':continue
                try:b=bytes.fromhex(e['value'])
                except ValueError:continue
                if len(b)%8:continue
                for i in range(0,len(b),8):
                    start=int.from_bytes(b[i:i+4],'big')
                    count=int.from_bytes(b[i+4:i+8],'big')
                    if count:ranges.append(f'{start}–{start+count-1}')
            if ranges:note='Reserved GPIO ranges in device tree: '+', '.join(ranges)+'. '+note
        result[key]=dict(observation=verdict,note=note,evidence=entries)
    return dict(schema=1,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),system=system,
                complete=system.get('complete')=='yes',interfaces=result,raw=raw)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=IPv4Address)
    a=p.parse_args()
    data=subprocess.run(['ssh','-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20',
            'root@'+str(a.board),'sh -s'],input=Path(__file__).with_name('discover.sh').read_bytes(),
            stdout=subprocess.PIPE,check=True).stdout
    r=report(data)
    path=Path('s31-hardware-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.json')
    with path.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
    for k,v in r['interfaces'].items():print(f"{k:12} {v['observation']}")
    print('Saved',path.resolve())
    if not r['complete']:raise SystemExit('Partial inventory. Check SSH and shell output.')
