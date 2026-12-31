"""Simulate RC1 without accessing the host's I2C, overlays or kernel log."""
import contextlib
import io
import unittest
from unittest.mock import mock_open, patch
import oled


class Benchmark(unittest.TestCase):
    def setUp(self):
        self.rate = 100000
        self.saved = 0
        self.sda = 4
        self.clock = 0.0
        self.opened = False
        self.packets = {100000: [], 400000: []}
        self.changes = []
        self.failure = ''
        self.log = io.StringIO()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contextlib.redirect_stdout(self.log))
        stack.enter_context(contextlib.redirect_stderr(self.log))
        for name, value in [
            ('subprocess.check_output', self.output),
            ('subprocess.check_call', self.change),
            ('oled.time.sleep', lambda _: None),
            ('oled.time.monotonic', lambda: self.clock),
            ('oled.os.path.exists', lambda _: True),
            ('oled.os.open', self.open), ('oled.os.close', self.close),
            ('oled.os.write', self.write), ('fcntl.ioctl', lambda *a: None),
            ('signal.signal', lambda *a: None),
            ('builtins.open', mock_open(read_data='ESP32-S31 I2C\n')),
        ]:
            stack.enter_context(patch(name, value))

    def output(self, args):
        if args == ['dmesg']:
            rate = 100000 if self.failure == 'stale' else self.rate
            return b'esp32s31-i2c 20385000.i2c: %d Hz master, version 0x2505060' % rate
        self.assertEqual(args, ['esp32-overlay', 'describe', 'i2c0'])
        return (f'profile i2c0\nactive {int(bool(self.rate))}\nsaved {self.saved}\n'
                f'current_known 1\nroute i2c0.scl 35 5 - matrix-bidirectional\n'
                f'route i2c0.sda 36 {self.sda} - matrix-bidirectional\n'
                f'parameter clock-frequency 100000 {self.rate} - 100000,400000,1000000\n').encode()

    def change(self, args):
        self.assertFalse(self.opened)
        self.assertEqual(args[0], 'esp32-overlay')
        self.assertEqual(args[2], 'i2c0')
        self.assertEqual(args[-1], '--volatile')
        if args[1] == 'remove':
            self.assertTrue(self.rate)
            self.rate = 0
        else:
            self.assertEqual(args[1:5], ['apply','i2c0','i2c0.sda=4','i2c0.scl=5'])
            self.assertFalse(self.rate)
            target = int(args[5].split('=')[1])
            if (target == 400000 and self.failure == 'apply' or
                    target == 100000 and self.failure == 'restore'):
                raise RuntimeError('overlay failure')
            self.rate = target
        self.changes.append(self.rate)

    def open(self, path, mode):
        self.assertEqual(path, '/dev/i2c-0')
        self.opened = True
        return 77

    def close(self, fd):
        self.assertEqual(fd, 77)
        self.opened = False

    def write(self, fd, buf):
        self.assertTrue(self.opened)
        self.assertLessEqual(len(buf), 31)
        packets = self.packets[self.rate]
        packets.append(bytes(buf))
        if len(packets) == 45 and self.failure == str(self.rate):
            raise TimeoutError('simulated timeout')
        self.clock += 9 * (len(buf)+1) / self.rate
        return len(buf)

    def test_same_packets(self):
        oled.benchmark()
        self.assertEqual(self.changes, [0,400000,0,100000])
        self.assertEqual(self.packets[100000][:-1], self.packets[400000])
        self.assertEqual(self.packets[100000][-1], bytes([0, 0xae]))
        self.assertEqual(len(self.packets[400000]), 1+36+1+10*(36+7)+1)
        self.assertIn('full 4.00x, partial 4.00x', self.log.getvalue())

    def test_fast_failure_restores(self):
        for fault in ('400000', 'apply', 'stale'):
            self.failure = fault
            with self.assertRaises((TimeoutError, RuntimeError)):
                oled.benchmark()
            self.assertEqual(self.rate, 100000)
            self.assertFalse(self.opened)
            self.assertNotIn('speedup', self.log.getvalue())

    def test_restore_failure_is_reported(self):
        self.failure = 'restore'
        with self.assertRaises(RuntimeError):
            oled.benchmark()
        self.assertIn('RESTORE UNCONFIRMED', self.log.getvalue())
        self.assertNotIn('speedup', self.log.getvalue())

    def test_preflight(self):
        for self.rate, self.sda, self.saved in [(0,4,0), (100000,36,0), (100000,4,1), (400000,4,0)]:
            with self.assertRaises(RuntimeError):
                oled.benchmark()
        self.assertFalse(self.changes)
        self.assertFalse(self.packets[100000])

    def test_baseline_timeout_does_not_switch(self):
        self.failure = '100000'
        with self.assertRaises(TimeoutError):
            oled.benchmark()
        self.assertFalse(self.changes)
        self.assertFalse(self.opened)


if __name__ == '__main__':
    unittest.main()
