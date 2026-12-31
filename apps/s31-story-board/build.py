"""Rebuild the single-file RV32 Linux executable. No downloads needed."""
from pathlib import Path
import hashlib, struct, os, subprocess, tempfile, math
here = Path(__file__).resolve().parent
os.chdir(here)
def verify(name, digest):
    data=Path(name).read_bytes()
    if hashlib.sha256(data).hexdigest()!=digest:
        raise SystemExit('Unexpected file: '+name)
    return data
verify('stories260K.bin','b0a507e7ad0f626624f17112325e66691f9076d622e1d3274d103d00299f2696')
tok=verify('tok512.bin','037cb335abb25d1fa9e8ecae30ed2a3a8ace9302862ebcdc05d51a6bbb10c312')
def f32(x):
    return struct.unpack('<f',struct.pack('<f',x))[0]
def tables():
    yield 'static const unsigned char pieces[512][8]={'
    off=4
    for i in range(512):
        score,n=struct.unpack_from('<fi',tok,off)
        assert 0<n<=7 and (i<259 or score==259-i)
        yield '{'+','.join(map(str,tok[off+8:off+8+n]))+'},'
        off+=8+n
    assert off==len(tok)
    yield '};'
    yield 'static const float rotation[512][4][2]={'
    for pos in range(512):
        pairs=[]
        for d in (1,10,100,1000):
            angle=f32(pos*f32(1/d))
            pairs.append('{%sf,%sf}'%(f32(math.cos(angle)).hex(),f32(math.sin(angle)).hex()))
        yield '{'+','.join(pairs)+'},'
    yield '};'
cc=os.getenv('S31_CC',str(Path.home()/'dev/esp32/s31/s31-daily-20261228-182859/out-buildroot-esp32s31/host/bin/riscv32-esp-linux-musl-gcc'))
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp)/'tables.h').write_text('\n'.join(tables())+'\n')
    with (Path(tmp)/'assets.h').open('w') as f:
        for name,path in [('home','index.html'),('css','lab.css'),('js','lab.js'),('svg','robot.svg')]:
            data=Path(path).read_bytes()
            f.write('static const unsigned char '+name+'[]={'+','.join(map(str,data))+'};\n')
    out=Path('s31story.new')
    subprocess.run([cc,'-I',tmp,'-std=gnu11','-O3','-Wall','-Wextra','-Werror','-ffp-contract=off',
                    '-ffreestanding','-fno-stack-protector','-fno-pie','-nostdlib','-static','-s',
                    '-mno-relax','-Wl,-e,_start,-z,noexecstack','story.c','-o',str(out)],check=True)
    b=out.read_bytes()
    if (b[:6]!=b'\x7fELF\x01\x01' or struct.unpack_from('<HH',b,16)!=(2,243)
        or struct.unpack_from('<I',b,36)[0]&6):
        raise SystemExit('Need RV32 Linux ELF with ILP32 ABI')
    out.replace('s31story')
    Path('SHA256SUMS').write_text(hashlib.sha256(b).hexdigest()+'  s31story\n')
    print(len(b),'bytes',Path('SHA256SUMS').read_text())
