"""S31 RC1: compare CPU accounting at rest and under fixed per-core work.
Run from Windows: python s31-accounting.py BOARD_IPV4
One trusted SSH connection. No package install or Wi-Fi/IRQ configuration.
Only benchmark children use taskset. No files are written on the board.
"""
import argparse
import hashlib
import ipaddress
import shutil
import statistics
import subprocess
import sys

SCRIPT = r"""
set -eu
export LC_ALL=C
fail() { echo "Test stopped: $*" >&2; exit 1; }
[ "$(cat /sys/devices/system/cpu/online)" = "0-1" ] || fail 'Expected two online cores'
link() {
    iw dev wlan0 link | awk '
    /^Connected to / {id=$3}
    $1=="freq:" {f=int($2)}
    $1=="signal:" {s=int($2)}
    END {if(!id || !f) exit 1; print id,f,s+0}'
}
startlink=$(link) || fail 'No associated AP'
check_link() {
    cur=$(link) || fail 'Lost link'
    [ "${cur% *}" = "${startlink% *}" ] || fail 'AP or frequency changed'
}
taskset 1 sh -c : && taskset 2 sh -c : || fail 'Cannot pin test workers'
# Keep the result in shell variables until the test finishes. Use builtins
# around /proc/stat, so a slow read of any other file cannot stretch its window.
mac_read() {
    read -r im0 rest < /proc/uptime
    mac=NA
    while read -r irq n0 n1 ctl src desc; do
        case "$ctl/$src/$desc" in
            esp-intmtx/120/*esp32s31-radio*) mac="$n0,$n1"; break ;;
        esac
    done < /proc/interrupts
    read -r im1 rest < /proc/uptime
}
sample() {
    if [ "$1" = before ]; then mac_read; fi
    read -r t0 rest < /proc/uptime
    { read -r agg; read -r c0; read -r c1; } < /proc/stat
    read -r t1 rest < /proc/uptime
    if [ "$1" = after ]; then mac_read; fi
    snap="$t0 $t1 $im0 $im1 $mac
$c0
$c1"
}
result=
# Each pair uses identical bytes. No temporary block, background writer or
# unbounded stress loop. On error, discard the partial run.
for phase in quietA cpu0A cpu1A cpu1B cpu0B quietB; do
    check_link
    sleep 3
    sample before
    first=$snap
    read -r begin rest < /proc/uptime
    case "$phase" in
        quiet*) sleep 20 ;;
        cpu*)
            case "$phase" in cpu0*) mask=1 ;; cpu1*) mask=2 ;; esac
            hash=$(taskset "$mask" sh -c 'dd if=/dev/zero bs=8192 count=1024 2>/dev/null | sha256sum') || fail 'Worker failed'
            [ "${hash%% *}" = "@DIGEST@" ] || fail 'Worker checksum mismatch'
            ;;
    esac
    read -r finish rest < /proc/uptime
    sample after
    check_link
    result="$result
PHASE $phase $begin $finish ${cur#* }
$first
$snap"
done
printf '%s\n' "$result" DONE
"""
PHASES = ['quietA', 'cpu0A', 'cpu1A', 'cpu1B', 'cpu0B', 'quietB']


def script():
    return SCRIPT.replace('@DIGEST@', hashlib.sha256(bytes(8388608)).hexdigest())


def snapshot(lines):
    a, b, x, y, mac = next(lines).split()
    a, b, x, y = map(float, (a, b, x, y))
    if not (x <= y <= a <= b or a <= b <= x <= y):
        raise ValueError('Bad timestamp order')
    cpus = []
    for i in (0, 1):
        fields = next(lines).split()
        if fields[0] != 'cpu'+str(i) or len(fields) < 9:
            raise ValueError('Unexpected CPU list')
        cpus.append(tuple(map(int,fields[1:9])))
    count = None if mac == 'NA' else sum(map(int,mac.split(',')))
    return (a+b)/2, b-a, (x+y)/2, count, cpus


def report(output):
    lines = iter(line.strip() for line in output.splitlines() if line.strip())
    rows = []
    jobs = [[], []]
    channels = set()
    for phase in PHASES:
        header = next(lines).split()
        if header[:2] != ['PHASE',phase] or len(header)!=6:
            raise ValueError('Bad phase or unexpected remote output')
        start,end = map(float,header[2:4])
        channels.add(int(header[4]))
        a,b = snapshot(lines),snapshot(lines)
        dt = b[0]-a[0]
        if dt <= 0 or end <= start or a[0] > start or b[0] < end:
            raise ValueError('Bad test duration')
        mac = '-'
        if a[3] is not None and b[3] is not None and b[3]>=a[3] and b[2]>a[2]:
            mac = f'{(b[3]-a[3])/(b[2]-a[2]):.1f}'
        width = max(a[1],b[1])
        metrics = []
        for i in (0,1):
            delta = [last-first for first,last in zip(a[4][i],b[4][i])]
            if min(delta)<0 or sum(delta)<=0:
                raise ValueError('Counter decreased or stopped')
            user,nice,system,idle,wait,irq,soft,steal = delta
            # All are USER_HZ ticks per second of board uptime, not percentages
            # normalized by a possibly incomplete total.
            metrics.append('/'.join(f'{v/dt:.1f}' for v in
                                    (sum(delta),idle,user+nice+system,irq+soft)))
        if phase.startswith('cpu'):
            jobs[int(phase[3])].append(end-start)
        flag = ' *' if width > .02*dt or dt-(end-start) > .05*dt else ''
        rows.append(f'{phase:7} {end-start:6.2f} {dt:6.2f} {metrics[0]:>24} {metrics[1]:>24} {mac:>7} {int(header[5]):4} {width:5.2f}{flag}')
    if next(lines)!='DONE' or len(channels)!=1:
        raise ValueError('Incomplete run or channel change')
    print(f'Link {channels.pop()} MHz. Each core: total/idle/(user+nice+sys)/(IRQ+soft) ticks per second.')
    print('Phase    job_s span_s                     CPU0                     CPU1   MAC/s  dBm read_s')
    print('\n'.join(rows))
    avg0,avg1 = map(statistics.mean,jobs)
    print(f'8 MiB mean elapsed: CPU0 {avg0:.3f}s, CPU1 {avg1:.3f}s. CPU0/CPU1 {avg0/avg1:.2f}x.')
    print('job_s includes startup or sleep. span_s brackets the job. read_s is the widest stat read.')
    print('Wait and steal are included in totals. A dash means no MAC rate. * = wide boundary, repeat.')


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('board',type=ipaddress.IPv4Address)
    args=p.parse_args()
    ssh=shutil.which('ssh')
    if not ssh:
        p.error('Install the OpenSSH client first.')
    print('Two quiet windows and four short per-core jobs. Allow about two minutes.',flush=True)
    cmd=[ssh,'-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20',
         '-o','ServerAliveInterval=0','root@'+str(args.board),'sh -s']
    r=subprocess.run(cmd,input=script().encode('ascii'),stdout=subprocess.PIPE)
    if r.returncode:
        sys.exit('Test or SSH failed. No partial measurement used.')
    try:
        report(r.stdout.decode('ascii',errors='replace'))
    except (ValueError,StopIteration,IndexError) as exc:
        sys.exit('Incomplete or inconsistent board output. Discard this run. '+str(exc))


if __name__=='__main__':
    main()
