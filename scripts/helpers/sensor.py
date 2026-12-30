#!/usr/bin/python3
"""Small read-only Linux monitor for the ESP32-S31. No pip packages needed."""
import os
import sys
import time


def temperature_path():
    # Only use processed readings reported in millidegrees Celsius.
    for base, prefix, leaf in (
        ("/sys/class/thermal", "thermal_zone", "temp"),
        ("/sys/class/hwmon", "hwmon", "temp1_input"),
        ("/sys/bus/iio/devices", "iio:device", "in_temp_input"),
    ):
        try:
            for name in sorted(os.listdir(base)):
                path = base + "/" + name + "/" + leaf
                if name.startswith(prefix) and os.access(path, os.R_OK):
                    return path
        except OSError:
            pass


def temperature(path):
    if path:
        try:
            with open(path) as f:
                return round(float(f.read()) / 1000, 1)
        except (OSError, ValueError):
            pass


def signal_dbm():
    # Prefer the cheap kernel read. Some mac80211 builds only provide iw.
    try:
        with open("/proc/net/wireless") as f:
            for line in f:
                fields = line.split()
                if fields and fields[0] == "wlan0:":
                    level = float(fields[3])
                    if -127 <= level < 0:
                        return level
    except (OSError, ValueError, IndexError):
        pass
    try:
        with os.popen("iw dev wlan0 link 2>/dev/null") as f:
            for line in f.read().splitlines():
                if line.strip().startswith("signal:"):
                    return float(line.split()[1])
    except (OSError, ImportError, AttributeError, ValueError, IndexError):
        pass


def available_ram():
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return round(int(line.split()[1]) / 1024, 1)


def cpu_snapshot():
    cores = {}
    with open("/proc/stat") as f:
        for line in f:
            if not line.startswith("cpu"):
                break
            name, *counts = line.split()
            if name in ("cpu0", "cpu1"):
                ticks = list(map(int, counts[:8]))
                cores[name] = (sum(ticks), ticks[3] + ticks[4])
    return cores


def busy(before, after, core):
    if core in before and core in after:
        elapsed = after[core][0] - before[core][0]
        idle = after[core][1] - before[core][1]
        if elapsed > 0:
            return round(100 * (elapsed - idle) / elapsed, 1)


def main(args):
    if any(a not in ("--watch", "--once", "--json") for a in args) or (
        "--watch" in args and "--once" in args
    ):
        print("Usage: python3 sensor.py [--once | --watch] [--json]")
        return 0 if args == ["--help"] else 2

    path = temperature_path()
    if "--json" in args:
        import json
    else:
        print("Temperature source:", path or "unavailable", flush=True)
        print(" Uptime(s)   CPU0 %   CPU1 %   RAM avail MiB   Wi-Fi dBm   Temp C", flush=True)

    previous = cpu_snapshot()
    remaining = 1 if "--once" in args else 5
    time.sleep(0.5)
    while remaining > 0 or "--watch" in args:
        current = cpu_snapshot()
        with open("/proc/uptime") as f:
            uptime = int(float(f.read().split()[0]))
        row = dict(uptime_s=uptime,
                   cpu0_pct=busy(previous, current, "cpu0"),
                   cpu1_pct=busy(previous, current, "cpu1"),
                   ram_available_mib=available_ram(),
                   wifi_dbm=signal_dbm(), temp_c=temperature(path))
        if "--json" in args:
            print(json.dumps(row), flush=True)
        else:
            values = ["--" if v is None else str(v) for v in row.values()]
            print("{:>10} {:>8} {:>8} {:>15} {:>11} {:>8}".format(*values), flush=True)
        previous = current
        remaining -= 1
        if remaining > 0 or "--watch" in args:
            time.sleep(2)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print(file=sys.stderr)
