import os
import time

print("Memory monitor running as UID", os.getuid())
while True:
    with open("/proc/meminfo", "r") as stream:
        for line in stream:
            if line.startswith("MemAvailable:"):
                print(line.strip())
                break
    time.sleep(10)
