"""Watch one ESP32-S31 from Windows or Linux. No passwords or web UI required.

    python s31-watch.py BOARD_IPV4
    python s31-watch.py BOARD_IPV4 --no-ping --ssh-every 30
    python s31-watch.py BOARD_IPV4 --http

Normal mode checks ICMP and occasionally opens a fresh SSH connection just
to read the server greeting. Dropbear may record each as a pre-auth exit.
No credentials, Control Center URL or token are used. --http adds the old
dashboard check on port 8080. Nothing is installed on the board.
"""
import argparse
import datetime
import http.client
import ipaddress
import os
import re
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def check(board, service, timeout=3.0):
    stamp = datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")
    start = time.monotonic()
    if service == "PING":
        return ping(board, stamp, start)
    phase = "connect"
    tcp = "-"
    port = 8080 if service == "HTTP" else 22
    ok = False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect((board, port))
            tcp = str(round(1000 * (time.monotonic() - start)))
            if service == "HTTP":
                phase = "send"
                request = ("GET /health HTTP/1.1\r\nHost: " + board +
                           ":8080\r\nConnection: close\r\n\r\n")
                sock.sendall(request.encode("ascii"))
                phase = "headers"
                with http.client.HTTPResponse(sock) as response:
                    response.begin()
                    detail = "status=" + str(response.status)
                    if response.status == 200:
                        phase = "body"
                        ok = response.read(3) == b"ok\n"
                        if not ok:
                            detail += " unexpected_body"
            else:
                phase = "greeting"
                line = bytearray()
                deadline = time.monotonic() + timeout
                while len(line) < 256 and b"\n" not in line:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise TimeoutError
                    sock.settimeout(left)
                    chunk = sock.recv(256 - len(line))
                    if not chunk:
                        break
                    line.extend(chunk)
                ok = line.startswith(b"SSH-") and b"\n" in line
                detail = "greeting_received" if ok else "missing_or_invalid_greeting"
    except (socket.timeout, TimeoutError):
        detail = phase + "_timeout"
    except (OSError, http.client.HTTPException, ValueError) as err:
        detail = phase + "_" + type(err).__name__
        code = getattr(err, "winerror", None) or getattr(err, "errno", None)
        if code is not None:
            detail += "_" + str(code)
    elapsed = round(1000 * (time.monotonic() - start))
    state = "OK" if ok else "FAIL"
    return ok, (f"{stamp} {service} {state} {detail} "
                f"tcp_ms={tcp} total_ms={elapsed}")


def ping(board, stamp, start):
    windows = os.name == 'nt'
    if windows:
        cmd = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                            "PING.EXE"), "-4", "-n", "1", "-w", "1500", board]
    else:
        cmd = ["ping", "-n", "-c", "1", board]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=2.5)
        # Windows may return code 0 for "Destination host unreachable".
        ok = result.returncode == 0 and (
            not windows or re.search(rb"\bttl\s*=\s*\d+", result.stdout, re.I) is not None)
        detail = "echo_reply" if ok else "no_echo_reply"
    except subprocess.TimeoutExpired:
        ok, detail = False, "echo_timeout"
    except OSError as err:
        ok, detail = None, "ping_unavailable_" + type(err).__name__
    status = {True: "OK", False: "FAIL", None: "SKIP"}[ok]
    return ok, f"{stamp} PING {status} {detail} total_ms={round(1000*(time.monotonic()-start))}"


def monitor(args, out):
    board = str(args.board)
    enabled = ([] if args.no_ping else ["PING"]) + (["HTTP"] if args.http else [])
    previous = {}
    due = 0.0

    def record(service, result):
        ok, line = result
        old = previous.get(service)
        if old is False and ok is True:
            line += " RECOVERED"
        print(line, flush=True)
        print(line, file=out, flush=True)
        previous[service] = ok
        return old != ok

    with ThreadPoolExecutor(max_workers=3) as pool:
        while True:
            now = time.monotonic()
            jobs = {s: pool.submit(check, board, s) for s in enabled}
            ssh = pool.submit(check, board, "SSH") if now >= due else None
            changed = False
            for service, job in jobs.items():
                changed |= record(service, job.result())
            if previous.get("PING", True) is None and "PING" in enabled:
                enabled.remove("PING")
            if changed and ssh is None:
                ssh = pool.submit(check, board, "SSH")
            if ssh is not None:
                record("SSH", ssh.result())
                # During an SSH outage, look for recovery on the next sample.
                due = now + (args.ssh_every if previous["SSH"] else 5)
            if args.once:
                return int(any(v is not True for v in previous.values()))
            target = now + 5 if enabled else due
            time.sleep(max(0.1, target - time.monotonic()))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("board", type=ipaddress.IPv4Address)
    parser.add_argument("--http", action="store_true", help="also test the original dashboard")
    parser.add_argument("--no-ping", action="store_true", help="skip ICMP if filtered")
    parser.add_argument("--ssh-every", type=int, default=60, metavar="SECONDS",
                        help="regular SSH check period (default 60, minimum 5)")
    parser.add_argument("--once", action="store_true", help="one round, then exit")
    args = parser.parse_args()
    if not 5 <= args.ssh_every <= 86400:
        parser.error("--ssh-every must be between 5 and 86400")
    log = Path("s31-watch-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".log")
    print("Logging to", log.resolve(), flush=True)
    print("Checks:", "ping" if not args.no_ping else "", "HTTP" if args.http else "",
          "SSH greeting. Ctrl+C stops.")
    with log.open("x", encoding="utf-8") as out:
        return monitor(args, out)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
