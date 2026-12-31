"""Linux host regression for idle Control Center CPU after relay disconnect."""
import os
import socket
import struct
import tempfile
import time
from pathlib import Path
from control import Link, ROOT


def supervisor_pid(work):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.connect(str(work / 'store' / '.cc.sock'))
        return struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]


def ticks(pid):
    fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    return int(fields[11]) + int(fields[12])


def measure(pid, label):
    time.sleep(0.2)
    t0 = time.monotonic()
    a = ticks(pid)
    time.sleep(2)
    b = ticks(pid)
    elapsed = time.monotonic() - t0
    cpu = (b - a) / os.sysconf('SC_CLK_TCK') / elapsed * 100
    fd0 = Path(f'/proc/{pid}/fd/0')
    stdin = os.readlink(fd0) if fd0.exists() else 'closed'
    print(f'{label}: {cpu:.2f}% of one core over {elapsed:.2f}s, stdin={stdin}', flush=True)
    return cpu < 5 and stdin == '/dev/null'


def test_idle():
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cmd = [str(ROOT / 'host-test' / 's31cc'), '127.0.0.1']
        link = Link(cmd, work)
        try:
            emulated = os.environ.get('EMULATE') == '1'
            if emulated:
                # The emulated listener lives only while the parent relay is open.
                parent = link.p.pid
                for path in Path('/proc').glob('[0-9]*/stat'):
                    try:
                        if int(path.read_text().rsplit(')', 1)[1].split()[1]) == parent:
                            pid = int(path.parent.name)
                            break
                    except (ProcessLookupError, FileNotFoundError, PermissionError):
                        continue
                else:
                    raise RuntimeError('No supervisor process')
            else:
                link.close()
                pid = supervisor_pid(work)
            initial = measure(pid, 'No application jobs')
            if not emulated:
                link = Link(cmd, work)
            link.call('create', 'empty.sh', b'exit 0\n')
            link.call('remove', 'empty.sh')
            if not emulated:
                link.close()
            removed = measure(pid, 'After removal')
            if not emulated:
                link = Link(cmd, work)
            assert link.call('hello') == b'cc1'
            assert initial and removed, 'Idle CPU high or control service lost stdin'
        finally:
            if link.p.poll() is not None:
                link = Link(cmd, work)
            try:
                link.call('shutdown')
            finally:
                link.close()


if __name__ == '__main__':
    test_idle()
