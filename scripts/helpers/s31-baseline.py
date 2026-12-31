"""Compare idle accounting with fixed work on each S31 core. Python 3.8+ and OpenSSH.
Run on your PC: python s31-baseline.py BOARD_IPV4 [--idle-only] [--seconds 30]
Uses one existing trusted host key. No software installation, flash or radio changes.
Idle windows bracket short CPU tests. Only test children receive an affinity mask.
"""
import argparse
import hashlib
import ipaddress
import re
import shutil
import statistics
import subprocess
import sys

# Keep samples on the board in shell memory until both intervals are finished.
# Device identities are compared there and never printed. No timer addresses leave it.
REMOTE = r"""
set -eu
export LC_ALL=C
seconds=@SECONDS@
bench=@BENCH@
die() { echo "S31: $*" >&2; exit 1; }
[ "$(cat /sys/devices/system/cpu/online)" = '0-1' ] || die 'Expected two online CPUs.'
link() {
    iw dev wlan0 link | awk '
        /^Connected to / {id=$3}
        $1=="freq:" {f=int($2)}
        $1=="signal:" {s=int($2)}
        END {if(!id || !f)exit 1; print id,f,s+0}'
}
base=$(link) || die 'No active wlan0 link.'
key="${base% *}"
check_link() {
    here=$(link) || die 'Lost wlan0 link. Discard this run.'
    [ "${here% *}" = "$key" ] || die 'AP or channel changed. Discard this run.'
}
params=
for name in legacy_mbps data_6m idle_poll_active mac_irq_fast mac_irq_stats; do
    for path in /sys/module/*/parameters/"$name"; do
        [ -r "$path" ] || continue
        read -r val < "$path" || continue
        params="$params $name=$val"
    done
done
echo "LINK ${base#* } $params"
for name in s31dash s31cc; do
    ids=$(pidof "$name" 2>/dev/null || :)
    echo "PROCS $name $ids"
done
snap() {
    read -r before rest < /proc/uptime
    echo "BEGIN $before"
    cat /proc/stat /proc/interrupts /proc/softirqs /proc/net/dev
    if [ -r /proc/timer_list ]; then
        awk '$1=="cpu:" {c=$2}
             $1~/^[.]nr_events:?$/ && c~/^[01]$/ {print "HRE",c,$NF}
             $1~/^[.]hres_active:?$/ && c~/^[01]$/ {print "HRA",c,$NF}' /proc/timer_list 2>/dev/null || :
    fi
    read -r after rest < /proc/uptime
    echo "END $after"
}
# Each measurement streams 4 MiB of zeros through a pipe, using no scratch file.
run_work() {
    read -r t0 rest < /proc/uptime
    digest=$(taskset "$1" sh -c 'dd if=/dev/zero bs=8192 count=512 2>/dev/null | sha256sum') || die 'Worker failed.'
    read -r t1 rest < /proc/uptime
    [ "${digest%% *}" = '@DIGEST@' ] || die 'Wrong byte count or checksum from worker.'
    echo "WORK $1 $t0 $t1"
}
if [ "$bench" = 1 ]; then
    if taskset 1 sh -c : 2>/dev/null && taskset 2 sh -c : 2>/dev/null &&
       command -v sha256sum >/dev/null && command -v dd >/dev/null; then
        taskset 1 sh -c 'dd if=/dev/zero bs=8192 count=8 2>/dev/null | sha256sum' >/dev/null
    else
        echo 'SKIP No usable taskset or worker commands. Idle measurements only.'
        bench=0
    fi
fi
sleep 4
a=$(snap)
sleep "$seconds"
b=$(snap)
check_link
trials=
if [ "$bench" = 1 ]; then
    for mask in 1 2 2 1; do
        row=$(run_work "$mask") || die 'Work comparison failed. Try --idle-only.'
        trials="$trials
$row"
    done
fi
check_link
sleep 5
c=$(snap)
sleep "$seconds"
d=$(snap)
check_link
printf '%s\n' "$a" "$b" "$trials" "$c" "$d" "FINAL ${here#* }"
"""


def command(seconds, bench):
    digest = hashlib.sha256(bytes(4 * 1024 * 1024)).hexdigest()
    return (REMOTE.replace('@SECONDS@', str(seconds)).replace('@BENCH@', str(int(bench)))
            .replace('@DIGEST@', digest))


def parse(data):
    snaps, work, info = [], [], []
    snap = None
    for row in data.splitlines():
        f = row.split()
        if not f:
            continue
        k = f[0]
        if k == 'BEGIN':
            snap = dict(start=float(f[1]))
        elif k == 'END' and snap is not None:
            snap['end'] = float(f[1])
            snaps.append(snap)
            snap = None
        elif k == 'WORK':
            work.append((int(f[1]) - 1, float(f[3]) - float(f[2])))
        elif k in ('LINK', 'FINAL'):
            info.append(f'{k} {f[1]} MHz, {f[2]} dBm ' + ' '.join(f[3:]))
        elif k == 'PROCS':
            info.append(f'{f[1]} processes: {len(f)-2}')
        elif k == 'SKIP':
            info.append(row)
        elif snap is not None:
            if k in ('cpu0', 'cpu1'):
                snap[k] = tuple(map(int, f[1:9]))
            elif k in ('SCHED:', 'TIMER:', 'NET_RX:', 'NET_TX:', 'IPI0:', 'IPI1:'):
                snap[k[:-1]] = tuple(map(int, f[1:3]))
            elif k in ('HRE', 'HRA'):
                snap[k + f[1]] = int(f[2])
            elif k == 'wlan0:':
                snap['packets'] = (int(f[2]), int(f[10]))
            elif k == 'ctxt':
                snap['ctxt'] = int(f[1])
            elif len(f) >= 6 and f[3] == 'esp-intmtx' and 'esp32s31-radio' in row:
                snap['src' + f[4]] = tuple(map(int, f[1:3]))
            elif 'riscv-timer' in f:
                snap['timer_line'] = tuple(map(int, f[1:3]))
    if len(snaps) != 4 or not any(x.startswith('FINAL ') for x in info):
        raise ValueError('Incomplete run. Discard the measurements.')
    if work and ([x[0] for x in work] != [0, 1, 1, 0] or min(t for _, t in work) <= 0):
        raise ValueError('Invalid work timings.')
    return snaps, work, info


def window(a, b, label):
    width = max(s['end']-s['start'] for s in (a,b))
    sec = (b['start']+b['end']-a['start']-a['end']) / 2
    if sec <= 0 or min(s['end']-s['start'] for s in (a,b)) < 0:
        raise ValueError('Uptime went backwards.')
    print(f'{label}: {sec:.2f}s (largest snapshot {width:.2f}s)')
    if width > sec * .05:
        print('  Warning: wide snapshots. Repeat with a longer interval.')
    def rate(k, idx=None):
        if k not in a or k not in b:
            return '-'
        delta = b[k]-a[k] if idx is None else b[k][idx]-a[k][idx]
        return f'{delta/sec:.1f}' if delta >= 0 else 'reset'
    busy = []
    for i in (0, 1):
        k = 'cpu' + str(i)
        d = [x-y for x,y in zip(b[k],a[k])]
        ticks = sum(d)
        if len(d)!=8 or min(d)<0 or ticks<=0:
            raise ValueError('Invalid per-CPU counters. Repeat the test.')
        user, nice, syscpu, idle, wait, irq, soft, steal = [v*100/ticks for v in d]
        busy.append(100-idle)
        print(f'  {k}: busy {100-idle:.1f}%  user+nice {user+nice:.1f}%  sys {syscpu:.1f}%'
              f'  IRQ {irq:.1f}%  soft {soft:.1f}%  wait {wait:.1f}%  steal {steal:.1f}%'
              f'  ticks/s {ticks/sec:.1f}')
    print(f'  Both cores: {statistics.mean(busy):.2f}% non-idle')
    def pair(k):
        return rate(k,0) + '/' + rate(k,1)
    hr = [rate('HRE'+str(i)) if a.get('HRA'+str(i),1) and b.get('HRA'+str(i),1)
          else 'off' for i in (0,1)]
    print('  CPU0/CPU1 per second  (- = unavailable)')
    print(f"  hrtimer {'/'.join(hr)}  riscv-timer {pair('timer_line')}  SCHED {pair('SCHED')}  TIMER soft {pair('TIMER')}")
    print(f"  MAC120 {pair('src120')}  radio122 {pair('src122')}  IPI0 {pair('IPI0')}  IPI1 {pair('IPI1')}")
    print(f"  NET_RX {pair('NET_RX')}  NET_TX {pair('NET_TX')}  wlan0 packets RX/TX {pair('packets')}  context switches {rate('ctxt')}/s")
    return busy


def report(output):
    snaps, work, info = parse(output)
    print('\n'.join(info))
    window(snaps[0], snaps[1], 'Quiet A')
    if work:
        print('4 MiB fixed work, elapsed including task startup: ' +
              '  '.join(f'CPU{i} {t:.2f}s' for i,t in work))
        x,y = [statistics.mean(t for j,t in work if i==j) for i in (0,1)]
        print(f'Mean CPU0 {x:.3f}s  CPU1 {y:.3f}s  CPU0/CPU1 time ratio {x/y:.2f}x')
    window(snaps[2], snaps[3], 'Quiet B')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('board', type=ipaddress.IPv4Address)
    parser.add_argument('--seconds', type=int, default=30, help='each quiet interval (15 to 300)')
    parser.add_argument('--idle-only', action='store_true', help='omit all timed and warmup jobs')
    args = parser.parse_args()
    if not 15 <= args.seconds <= 300:
        parser.error('--seconds must be 15 to 300')
    ssh = shutil.which('ssh')
    if not ssh:
        parser.error('Windows OpenSSH client or Linux ssh required')
    print(f'Two {args.seconds}s quiet intervals. Allow time for login, settling and measurements.',flush=True)
    cmd = [ssh, '-T', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=20',
           '-o', 'ServerAliveInterval=0', 'root@'+str(args.board), 'sh -s']
    proc = subprocess.run(cmd, input=command(args.seconds,not args.idle_only).encode('ascii'),stdout=subprocess.PIPE)
    if proc.returncode:
        sys.exit('SSH or the board test failed. Check the message above. No result used.')
    try:
        report(proc.stdout.decode('ascii',errors='replace'))
    except (ValueError, KeyError, IndexError) as err:
        sys.exit(f'Cannot validate the board counters: {err}')


if __name__ == '__main__':
    main()
