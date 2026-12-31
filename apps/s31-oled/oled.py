"""Short Linux status demo for the S31 and a 128x64 SSD1306 at 0x3c."""
import os
import sys
import time

# Five columns per glyph, least significant bit at the top.
FONT = {
    '0':'3e5149453e', '1':'00427f4000', '2':'6251494946', '3':'2241494936',
    '4':'1814127f10', '5':'2745454539', '6':'3e49494930', '7':'0161190503',
    '8':'3649494936', '9':'064949493e', ' ':'0000000000', ':':'0036360000',
    'A':'7e0909097e', 'C':'3e41414122', 'I':'00417f4100', 'L':'7f40404040',
    'M':'7f020c027f', 'N':'7f0204087f', 'P':'7f09090906', 'R':'7f09192946',
    'S':'2649494932', 'U':'3f4040403f', 'X':'6314081463', '%':'2313086462',
    'D':'7f4141221c', 'H':'7f0808087f',
}
FONT = {k: bytes.fromhex(v) for k,v in FONT.items()}


def render(cpu, ram, uptime):
    buf = bytearray(1024)

    def pixel(x, y):
        buf[128 * (y // 8) + x] |= 1 << (y % 8)

    def text(x, y, string, scale=1):
        for ch in string:
            for col, bits in enumerate(FONT[ch]):
                for row in range(7):
                    if bits & (1 << row):
                        for dx in range(scale):
                            for dy in range(scale):
                                pixel(x + col*scale + dx, y + row*scale + dy)
            x += 6*scale

    text(11, 1, 'S31 LINUX', 2)
    for y, label, value in ((16, 'CPU', cpu), (32, 'RAM', ram)):
        text(2, y+4, label)
        text(25, y+4, '%3d%%' % value)
        # 15 segments of 4 pixels with one column of space between them.
        for i in range(15):
            height = 10 if i < round(value * 15 / 100) else 2
            for x in range(52+i*5, 56+i*5):
                for j in range(height):
                    pixel(x, y+12-j)
    hours, rest = divmod(uptime, 3600)
    minutes, seconds = divmod(rest, 60)
    text(2, 52, 'UP')
    stamp = ('%02d:%02d:%02d' % (hours, minutes, seconds) if hours < 100
             else '%4dD%02dH' % (hours // 24, hours % 24))
    text(29, 49, stamp, 2)
    return buf


def update(write, frame, previous):
    # A failed write invalidates the position. Stop instead of retrying a suffix.
    count = payload = 0

    def window(left, right, top, bottom):
        nonlocal count, payload
        write(bytes([0, 0x21, left, right, 0x22, top, bottom]))
        count += 1
        data = bytearray()
        for page in range(top, bottom+1):
            data.extend(frame[128*page+left:128*page+right+1])
        for i in range(0, len(data), 30):
            write(b'\x40' + data[i:i+30])
            count += 1
        payload += len(data)

    if previous is None:
        window(0, 127, 0, 7)
    else:
        # Each row occupies two consecutive 8-pixel SSD1306 pages.
        for page in range(0, 8, 2):
            a = page * 128
            if frame[a:a+256] == previous[a:a+256]:
                continue
            changed = [i % 128 for i in range(a, a+256) if frame[i] != previous[i]]
            window(min(changed), max(changed), page, page+1)
    return count, payload


def ticks():
    with open('/proc/stat') as f:
        fields = [int(x) for x in f.readline().split()[1:9]]
    return sum(fields), fields[3]+fields[4]


def memory():
    with open('/proc/meminfo') as f:
        m = {k: int(v.split()[0]) for k,v in (line.split(':',1) for line in f)
             if k in ('MemTotal', 'MemAvailable')}
    return round(100*(m['MemTotal']-m['MemAvailable'])/m['MemTotal'])


def main():
    import fcntl
    fd = os.open('/dev/i2c-0', os.O_RDWR)
    write_no = 0

    def write(packet):
        nonlocal write_no
        write_no += 1
        try:
            if os.write(fd, packet) != len(packet):
                raise OSError('short OLED write')
        except OSError:
            print('Failed at write %d (%d bytes)' % (write_no, len(packet)),
                  file=sys.stderr)
            raise

    try:
        fcntl.ioctl(fd, 0x0703, 0x3c)  # I2C_SLAVE, never force a claimed address
        if sys.argv[1:] == ['--off']:
            write(b'\x00\xae')
            return
        if sys.argv[1:]:
            raise SystemExit('Usage: oled.py [--off]')
        old_total, old_idle = ticks()
        previous = None
        time.sleep(1)
        # Internal charge pump, 64 rows, horizontal addressing, modest contrast.
        write(bytes.fromhex('00 ae a8 3f da 12 40 d3 00 a1 c8 a4 a6 8d 14 81 20 20 00'))
        try:
            for i in range(15):
                total, idle = ticks()
                span = total-old_total
                cpu = round(100*(span-(idle-old_idle))/max(1,span))
                old_total, old_idle = total, idle
                with open('/proc/uptime') as f:
                    up = int(float(f.read().split()[0]))
                frame = render(max(0, min(cpu, 100)), memory(), up)
                start = time.monotonic()
                writes, data_bytes = update(write, frame, previous)
                ms = (time.monotonic()-start)*1000
                if previous is None:
                    write(b'\x00\xaf')
                previous = frame
                print('frame=%d writes=%d data=%d bytes transfer=%.1f ms' %
                      (i+1, writes, data_bytes, ms), flush=True)
                time.sleep(2)
        finally:
            write(b'\x00\xae')
    finally:
        os.close(fd)


if __name__ == '__main__':
    main()
