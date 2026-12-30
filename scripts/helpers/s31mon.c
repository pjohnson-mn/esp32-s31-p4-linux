/* S31 RC1: read-only, two-core Linux monitor. No subprocesses or flash writes. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

typedef unsigned long long Count;
struct cpu { Count total, idle; };

static int snapshot(struct cpu core[2])
{
    FILE *f = fopen("/proc/stat", "r");
    if (!f) return 0;
    char line[512];
    int found = 0;
    while (found != 3 && fgets(line, sizeof line, f)) {
        if (strncmp(line, "cpu0 ", 5) && strncmp(line, "cpu1 ", 5)) continue;
        int i = line[3] - '0';
        Count u, n, s, idle, wait, irq, soft, steal;
        if (sscanf(line + 5, "%llu %llu %llu %llu %llu %llu %llu %llu",
                   &u, &n, &s, &idle, &wait, &irq, &soft, &steal) != 8) break;
        core[i].idle = idle + wait;
        core[i].total = u + n + s + idle + wait + irq + soft + steal;
        found |= 1 << i;
    }
    fclose(f);
    return found == 3;
}

static void print_busy(struct cpu a, struct cpu b)
{
    Count total = b.total - a.total, idle = b.idle - a.idle;
    if (b.total <= a.total || idle > total)
        printf("%8s", "--");
    else
        printf("%7llu%%", ((total - idle) * 100 + total / 2) / total);
}

static void print_ram(void)
{
    FILE *f = fopen("/proc/meminfo", "r");
    char line[160];
    unsigned long kib;
    if (f) {
        while (fgets(line, sizeof line, f)) {
            if (sscanf(line, "MemAvailable: %lu kB", &kib) == 1) {
                fclose(f);
                printf("%15lu\n", kib);
                return;
            }
        }
        fclose(f);
    }
    printf("%15s\n", "--");
}

int main(int argc, char **argv)
{
    int watch = argc == 2 && !strcmp(argv[1], "--watch");
    if (argc != 1 && !watch) {
        fputs("Usage: s31mon [--watch]\n", stderr);
        return 2;
    }
    struct cpu prev[2], now[2];
    if (!snapshot(prev)) goto failed;
    puts("    CPU0    CPU1  Available KiB");
    fflush(stdout);
    for (int left = 5; watch || left > 0; ) {
        sleep(2);
        if (!snapshot(now)) goto failed;
        for (int i = 0; i < 2; ++i) {
            print_busy(prev[i], now[i]);
            prev[i] = now[i];
        }
        print_ram();
        fflush(stdout);
        if (!watch) --left;
    }
    return 0;
failed:
    fputs("Cannot read cpu0 and cpu1 counters in /proc/stat\n", stderr);
    return 1;
}
