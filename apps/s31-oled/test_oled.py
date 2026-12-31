"""Run on the PC. No device access."""
import random
import oled

def test_updates():
    rng = random.Random(314)
    screen = bytearray([255]*1024)
    old = None
    for i in range(120):
        frame = oled.render(rng.randrange(101), rng.randrange(101), i*9001)
        packets = []
        writes, data = oled.update(packets.append, frame, old)
        assert writes == len(packets)
        assert all(1 < len(p) <= 31 for p in packets)
        if old is None:
            assert (writes, data) == (36, 1024)
        else:
            assert data <= 768
        indices = []
        for p in packets:
            if p[0] == 0:
                assert not indices
                _, c, left, right, r, top, bottom = p
                assert (c,r) == (0x21,0x22)
                assert 0 <= left <= right < 128 and 0 <= top <= bottom < 8
                indices = [128*y+x for y in range(top,bottom+1)
                           for x in range(left,right+1)]
            else:
                assert p[0] == 0x40
                for b in p[1:]:
                    screen[indices.pop(0)] = b
        assert not indices and screen == frame
        assert oled.update(packets.append, frame, frame) == (0,0)
        old = frame
    print('PASS full and partial writes, rendering, bounds and unchanged frames')


if __name__ == '__main__':
    test_updates()
