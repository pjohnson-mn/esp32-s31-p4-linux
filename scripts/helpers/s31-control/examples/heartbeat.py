"""S31 Control Center boot test. Output goes only to the supervisor log."""
import os
import time

EXPECTED_UID = 61031
PERIOD = 10


def main():
    uid = os.getuid()
    euid = os.geteuid()
    if uid != EXPECTED_UID or euid != EXPECTED_UID:
        raise SystemExit(
            f"STOP expected UID {EXPECTED_UID}, got UID {uid} EUID {euid}"
        )

    # Monotonic time is unaffected by the NTP jump from 1970.
    started = time.monotonic()
    pid = os.getpid()
    parent = os.getppid()
    beat = 0
    while True:
        beat += 1
        age = int(time.monotonic() - started)
        print(
            f"beat={beat} pid={pid} uid={uid} parent={parent} "
            f"started_at={int(started)}s age={age}s",
            flush=True,
        )
        time.sleep(PERIOD)


if __name__ == "__main__":
    main()
