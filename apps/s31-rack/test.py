"""Run on Linux/WSL with QEMU user mode. No physical board or GPIO needed."""
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent
QEMU = os.getenv("QEMU", "qemu-riscv32")


def record(d, name):
    try:
        return [int(x) for x in (d/name).read_text().split()]
    except FileNotFoundError:
        return [0]*4


def until(check, timeout=14):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(.05)
    raise AssertionError("timed out waiting for worker")


def main():
    if os.geteuid() == 0 or Path("/dev/gpiochip0").exists():
        raise SystemExit("Run unprivileged on a host without /dev/gpiochip0.")
    with tempfile.TemporaryDirectory() as folder, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        d = Path(folder)
        sock.bind(("127.0.0.1", 31331))
        sock.settimeout(5)
        cmd = [QEMU, "-cpu", "rv32,d=false", str(ROOT/"s31-rack.bin"), "watch", "127.0.0.1", "1"]
        for args in [cmd[:-1]+["5"], cmd[:-2]+["224.0.0.1","2"]]:
            assert subprocess.run(args, cwd=d).returncode == 2
        with subprocess.Popen(cmd, cwd=d) as watcher:
            try:
                def packet():
                    raw = sock.recv(4096)
                    assert len(raw) <= 512
                    p = json.loads(raw)
                    assert p["slot"] == p["v"] == 1
                    assert re.fullmatch("[0-9a-f]{16}",p["session"])
                    assert 0 <= p["mem_avail_kib"] <= p["mem_total_kib"]
                    assert p["uptime_s"] >= 0
                    return p
                first = packet()
                t = time.monotonic()
                assert first["seq"] == 1 and "cpu_pct" not in first
                assert subprocess.run(cmd,cwd=d,timeout=3).returncode == 2
                second = packet()
                assert second["session"] == first["session"] and second["seq"] == 2
                assert 0 <= second["cpu_pct"] <= 100 and 2.5 < time.monotonic()-t < 4.5
                assert record(d,"wire")[3] == 10  # real missing GPIO
                print("PASS datagrams, singleton lock, telemetry despite missing GPIO")
                child = record(d,"udp")[0]
                assert child > 1 and Path(f"/proc/{child}/comm").read_text().strip()=="s31-telemetry"
                assert int(Path(f"/proc/{child}/stat").read_text().split()[3])==watcher.pid
                os.kill(child,signal.SIGKILL)
                until(lambda: record(d,"udp")[1] >= 2)
                new = packet()
                assert new["seq"] == 1 and new["session"]!=first["session"]
                assert record(d,"wire")[1] >= 2 and record(d,"udp")[3]==137
                print("PASS independent retries, fresh sender session")
            finally:
                (d/"stop").touch()
                try:
                    watcher.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    watcher.kill()
                    raise
        assert watcher.returncode == 0 and not (d/"manager").exists()
        assert not record(d,"udp")[0] and not record(d,"wire")[0]
        print("PASS clean stop")


if __name__ == "__main__":
    main()
