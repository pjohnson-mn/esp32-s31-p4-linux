/* JSON schema 1. Times are monotonic unless stated. Counters are cumulative. */
#include <dirent.h>
#include <sys/statvfs.h>
#include <sys/utsname.h>
#include <sys/resource.h>
#include <stdarg.h>
#include <time.h>
#include <limits.h>
static char json[12288];
static size_t used;
static long long stamp;
static int overflow;

static long long millis(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (long long)t.tv_sec*1000 + t.tv_nsec/1000000;
}
static void emit(const char *fmt,...) __attribute__((format(printf,1,2)));
static void emit(const char *fmt,...)
{
    if (overflow) return;
    va_list ap;
    va_start(ap,fmt);
    int n=vsnprintf(json+used,sizeof json-used,fmt,ap);
    va_end(ap);
    if (n<0 || (size_t)n>=sizeof json-used) overflow=1;
    else used+=(size_t)n;
}
static void quote(const char *s)
{
    emit("\"");
    for (;*s;s++) {
        unsigned char c=*s;
        if (c=='"' || c=='\\') emit("\\%c",c);
        else emit("%c",c<32 || c>126?'?':c);
    }
    emit("\"");
}
static void field(const char *key,long long v)
{
    emit(",\"%s\":",key);
    if (v>=0) emit("%lld",v);
    else emit("null");
}
#include "radio.h"

static const char *params[]={"legacy_mbps","data_6m","tx_amsdu_advertised",
    "eapol_basic","eapol_basic_submitted","legacy_submitted","data_6m_submitted"};
#define LEN(x) (sizeof(x)/sizeof((x)[0]))
static int paramfd[LEN(params)],tempfd=-1;
static char temp_path[160],model[128];
static struct utsname un;
static void init_metrics(void)
{
    uname(&un);
    FILE *f=fopen("/proc/device-tree/model","r");
    if (f) { (void)fgets(model,sizeof model,f); fclose(f); }
    for(size_t i=0;i<LEN(params);i++) paramfd[i]=-1;
    DIR *d=opendir("/sys/module");
    if (d) {
        struct dirent *e;
        while ((e=readdir(d))) {
            if (strncmp(e->d_name,"esp32",5)) continue;
            for(size_t i=0;i<LEN(params);i++) {
                char name[384];
                snprintf(name,sizeof name,"/sys/module/%s/parameters/%s",e->d_name,params[i]);
                if (paramfd[i]<0) paramfd[i]=open(name,O_RDONLY|O_CLOEXEC);
            }
        }
        closedir(d);
    }
    const char *paths[]={"/sys/class/thermal/thermal_zone%d/temp",
        "/sys/class/hwmon/hwmon%d/temp1_input","/sys/bus/iio/devices/iio:device%d/in_temp_input"};
    for(size_t i=0;i<LEN(paths);i++) for(int j=0;j<4;j++) {
        snprintf(temp_path,sizeof temp_path,paths[i],j);
        tempfd=open(temp_path,O_RDONLY|O_CLOEXEC);
        if (tempfd>=0) return;
    }
    temp_path[0]=0;
}
static long long readval(int fd)
{
    char b[40],*end;
    if(fd<0 || lseek(fd,0,SEEK_SET)<0) return LLONG_MIN;
    ssize_t n=read(fd,b,sizeof b-1);
    if(n<=0) return LLONG_MIN;
    b[n]=0;
    if (*b=='Y') return 1;
    if (*b=='N') return 0;
    long long x=strtoll(b,&end,10);
    return end==b?LLONG_MIN:x;
}
static long long readpath(const char *path)
{
    int fd=open(path,O_RDONLY|O_CLOEXEC);
    if(fd<0) return -1;
    long long x=readval(fd);
    close(fd);
    return x;
}
static void memory(void)
{
    const char *keys[]={"MemTotal","MemAvailable","MemFree","Buffers","Cached",
         "Slab","Dirty","Shmem","SwapTotal","SwapFree","SReclaimable"};
    FILE *f=fopen("/proc/meminfo","r");
    char b[256],name[64]; long long val;
    emit(",\"memory_kib\":{");
    int first=1;
    if (f) {
        while(fgets(b,sizeof b,f)) if(sscanf(b,"%63[^:]: %lld",name,&val)==2)
            for(size_t i=0;i<LEN(keys);i++) if(!strcmp(name,keys[i])) {
                emit("%s\"%s\":%lld",first?"":",",keys[i],val);
                first=0;
                break;
            }
        fclose(f);
    }
    emit("}");
}
static long long speed(long long now,long long old,long long dt)
{
    return dt>0 && old>=0 && now>=old ? (now-old)*1000/dt:-1;
}
static void cpus(long long dt)
{
    static long long prior[3][8],last_irq=-1,last_ctxt=-1;
    long long irq=-1,ctxt=-1,running=-1,blocked=-1,forks=-1;
    char b[1024];
    FILE *f=fopen("/proc/stat","r");
    emit(",\"cpu\":{");
    int first=1;
    if (f) {
        while(fgets(b,sizeof b,f)) {
            if(!strncmp(b,"intr ",5)) irq=atoll(b+5);
            if(!strncmp(b,"ctxt ",5)) ctxt=atoll(b+5);
            if(!strncmp(b,"procs_running ",14)) running=atoll(b+14);
            if(!strncmp(b,"procs_blocked ",14)) blocked=atoll(b+14);
            if(!strncmp(b,"processes ",10)) forks=atoll(b+10);
            if(strncmp(b,"cpu",3)) continue;
            char name[16]; long long a[8],diff[8],total=0;
            if(sscanf(b,"%15s %lld %lld %lld %lld %lld %lld %lld %lld",
                name,a,a+1,a+2,a+3,a+4,a+5,a+6,a+7)!=9) continue;
            int k=!strcmp(name,"cpu")?0:!strcmp(name,"cpu0")?1:!strcmp(name,"cpu1")?2:-1;
            if(k<0) continue;
            for(int i=0;i<8;i++) {
                diff[i]=a[i]>=prior[k][i]?a[i]-prior[k][i]:0;
                total+=diff[i];
                prior[k][i]=a[i];
            }
            emit("%s\"%s\":",first?"":",",k?name:"all"); first=0;
            if(!dt || !total) { emit("null"); continue; }
            double pct=100.0/total;
            emit("{\"busy\":%.1f,\"user\":%.1f,\"system\":%.1f,\"irq\":%.1f,"
                 "\"softirq\":%.1f,\"wait\":%.1f,\"idle\":%.1f,\"steal\":%.1f}",
                 (total-diff[3]-diff[4])*pct,(diff[0]+diff[1])*pct,diff[2]*pct,
                 diff[5]*pct,diff[6]*pct,diff[4]*pct,diff[3]*pct,diff[7]*pct);
        }
        fclose(f);
    }
    emit("}");
    field("irq_s",speed(irq,last_irq,dt));
    field("ctxt_s",speed(ctxt,last_ctxt,dt));
    last_irq=irq; last_ctxt=ctxt;
    field("runnable",running); field("blocked",blocked); field("forks",forks);
    f=fopen("/proc/loadavg","r");
    if(f) {
        double a,c,d;
        int n,m;
        if(fscanf(f,"%lf %lf %lf %d/%d",&a,&c,&d,&n,&m)==5)
            emit(",\"load\":[%.2f,%.2f,%.2f],\"tasks\":%d",a,c,d,m);
        fclose(f);
    }
}
static void events(long long dt)
{
    static long long prev[4]={-1,-1,-1,-1};
    long long vals[4]={-1,-1,-1,-1};
    const char *names[]={"mac_irq_s","radio_irq_s","net_rx_softirq_s","net_tx_softirq_s"};
    char b[512];
    for(int i=0;i<2;i++) {
        FILE *f=fopen(i?"/proc/softirqs":"/proc/interrupts","r");
        if(!f) continue;
        while(fgets(b,sizeof b,f)) {
            char *p=strchr(b,':');
            if(!p) continue;
            int k=i?(strstr(b,"NET_RX:")?2:strstr(b,"NET_TX:")?3:-1):
                (strstr(b,"esp32s31-radio")?(strstr(b," 120 ")?0:1):-1);
            long long a,c;
            if(k>=0 && sscanf(p+1,"%lld %lld",&a,&c)==2) {
                if(vals[k]<0) vals[k]=0;
                vals[k]+=a+c;
            }
        }
        fclose(f);
    }
    for(int i=0;i<4;i++) {
        field(names[i],speed(vals[i],prev[i],dt));
        prev[i]=vals[i];
    }
}
static void network(long long dt)
{
    static long long prev_rx=-1,prev_tx=-1;
    FILE *f=fopen("/proc/net/dev","r");
    char b[512];
    long long v[12],rx=-1,tx=-1;
    emit(",\"net\":{\"interface\":\"wlan0\"");
    field("carrier",readpath("/sys/class/net/wlan0/carrier"));
    field("mtu",readpath("/sys/class/net/wlan0/mtu"));
    if(f) {
        while(fgets(b,sizeof b,f)) {
            char *p=strstr(b,"wlan0:");
            if(!p) continue;
            p+=6;
            int i=0;
            for(;i<12;i++) {
                char *q;
                v[i]=strtoll(p,&q,10);
                if(p==q) break;
                p=q;
            }
            if(i!=12) break;
            rx=v[0]; tx=v[8];
            field("rx_bytes",rx); field("tx_bytes",tx);
            field("rx_packets",v[1]); field("tx_packets",v[9]);
            field("rx_errors",v[2]); field("tx_errors",v[10]);
            field("rx_drops",v[3]); field("tx_drops",v[11]);
            break;
        }
        fclose(f);
    }
    field("rx_Bps",speed(rx,prev_rx,dt)); field("tx_Bps",speed(tx,prev_tx,dt));
    prev_rx=rx; prev_tx=tx;
    emit("}");
}
static void storage(void)
{
    static struct {long long total,avail; int valid;} disk[3];
    static long long due;
    const char *paths[]={"/mnt","/persist","/tmp"};
    if(stamp>=due) {
        memset(disk,0,sizeof disk);
        FILE *f=fopen("/proc/mounts","r");
        char b[512],path[128],type[32];
        if(f) {
            while(fgets(b,sizeof b,f)) {
                if(sscanf(b,"%*s %127s %31s",path,type)!=2) continue;
                for(int i=0;i<3;i++) if(!strcmp(paths[i],path) &&
                      !strcmp(type,i==2?"tmpfs":"jffs2")) {
                    struct statvfs v;
                    if(statvfs(path,&v)==0) {
                        disk[i].valid=1;
                        disk[i].total=(long long)v.f_blocks*v.f_frsize;
                        disk[i].avail=(long long)v.f_bavail*v.f_frsize;
                    }
                }
            }
            fclose(f);
        }
        due=stamp+30000;
    }
    emit(",\"storage\":{");
    for(int i=0;i<3;i++) {
        emit("%s\"%s\":",i?",":"",paths[i]);
        if(disk[i].valid) emit("{\"total\":%lld,\"available\":%lld}",disk[i].total,disk[i].avail);
        else emit("null");
    }
    emit("}");
}
static void sample(const char *ip)
{
    long long now=millis();
    if(used && now-stamp<3000) return;
    long long dt=used?now-stamp:0;
    stamp=now; used=0; overflow=0;
    emit("{\"schema\":1,\"hostname\":"); quote(un.nodename);
    emit(",\"model\":");quote(model);
    emit(",\"kernel\":");quote(un.release);
    emit(",\"arch\":");quote(un.machine);
    emit(",\"ip\":");quote(ip);
    field("uptime_s",readpath("/proc/uptime"));
    field("sample_ms",now); field("interval_ms",dt);
    cpus(dt);
    events(dt);
    memory();
    network(dt);
    radio();
    storage();
    emit(",\"driver\":{");
    for(size_t i=0;i<LEN(params);i++) {
        long long v=readval(paramfd[i]);
        emit("%s\"%s\":",i?",":"",params[i]);
        if (v==LLONG_MIN) emit("null"); else emit("%lld",v);
    }
    emit("},\"temp_mc\":");
    long long temp=readval(tempfd);
    if(temp==LLONG_MIN) emit("null"); else emit("%lld",temp);
    emit(",\"temp_source\":");quote(temp_path);
    struct rusage u;
    if(!getrusage(RUSAGE_SELF,&u)) {
        field("server_peak_kib",u.ru_maxrss);
        field("server_cpu_ms",((long long)u.ru_utime.tv_sec+u.ru_stime.tv_sec)*1000+
            (u.ru_utime.tv_usec+u.ru_stime.tv_usec)/1000);
    }
    field("collect_ms",millis()-stamp);
    emit("}\n");
    if(overflow) used=0;
}
