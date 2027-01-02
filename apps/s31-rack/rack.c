// S31 rack monitor. One small watcher and two independently restarted workers.
// Linux RV32 ILP32, no C library. UAPI structures come from the target headers.
#include <asm/unistd.h>
#include <linux/gpio.h>
#include <linux/in.h>
#include <linux/prctl.h>
#include <linux/fcntl.h>
#include <linux/wait.h>
#include <asm/siginfo.h>
#include <asm/signal.h>

typedef unsigned int U;
typedef unsigned char Byte;
typedef struct { long long sec,ns; } Time;
_Static_assert(sizeof(long)==4 && sizeof(struct sockaddr_in)==16,"RV32 Linux required");
asm(".global _start\n_start:\n lw a0,0(sp)\n addi a1,sp,4\n call run\n li a7,93\n ecall\n");
static long call6(long n,long a,long b,long c,long d,long e,long f){
    register long id asm("a7")=n,x asm("a0")=a,y asm("a1")=b,z asm("a2")=c;
    register long j asm("a3")=d,k asm("a4")=e,l asm("a5")=f;
    asm volatile("ecall":"+r"(x):"r"(id),"r"(y),"r"(z),"r"(j),"r"(k),"r"(l):"memory");
    return x;
}
#define sc(n,a,b,c) call6(__NR_##n,(long)(a),(long)(b),(long)(c),0,0,0)
static U len(const char *p){U n=0;while(p[n])n++;return n;}
static int same(const char *p,const char *q){
    while(*p && *p==*q){p++;q++;}return *p==*q;
}
static void logline(const char *s){
    int left=len(s);
    while(left>0){
        int k=sc(write,1,s,left);
        if(k==-4)continue;
        if(k<=0)return;
        s+=k;left-=k;
    }
}
static char *add(char *p,const char *s){while(*s)*p++=*s++;*p=0;return p;}
static char *num(char *p,U u){
    char b[10];int i=0;
    do{b[i++]='0'+u%10;u/=10;}while(u);
    while(i)*p++=b[--i];
    *p=0;return p;
}
static int error(const char *name,long result){
    char b[100];char *p=add(b,name);
    if(result<0)p=num(add(p," errno="),(U)-result);
    add(p,"\n");logline(b);return 1;
}
static int value(const char *p,U max){
    U n=0;
    if(!*p)return -1;
    for(;*p;p++){
        if(*p<'0'||*p>'9')return -1;
        n=10*n+(*p-'0');if(n>max)return -1;
    }
    return (int)n;
}
static int drop_root(void){
    if(sc(geteuid,0,0,0)!=0)return 0;
    if(sc(setgroups,0,0,0)||sc(setgid,61031,0,0)||sc(setuid,61031,0,0)
        ||sc(geteuid,0,0,0)!=61031)return error("Cannot drop root",0);
    return 0;
}
static int wait_seconds(int seconds){
    Time t={seconds,0};
    long rc=call6(__NR_clock_nanosleep_time64,1,0,(long)&t,0,0,0);
    return rc?error("sleep",rc):0;
}
static struct gpio_v2_line_request request={
    .offsets={6},.consumer="s31-rack",.config={.flags=GPIO_V2_LINE_FLAG_OUTPUT},.num_lines=1
};
static int parent_pid;
static int ready(const char *name){
    // UID changes clear the parent-death signal. Arm after dropping privileges.
    if(drop_root() || sc(prctl,PR_SET_PDEATHSIG,SIGKILL,0) ||
       sc(getppid,0,0,0)!=parent_pid || sc(chdir,"/",0,0))return 1;
    return sc(prctl,PR_SET_NAME,name,0)!=0;
}
static int wire(void){
    int fd=sc(openat,AT_FDCWD,"/dev/gpiochip0",O_RDONLY);
    if(fd<0)return 10;
    int rc=sc(ioctl,fd,GPIO_V2_GET_LINE_IOCTL,&request);
    sc(close,fd,0,0);
    if(rc<0)return rc==-16?11:12;
    if(ready("s31-heartbeat"))return 13;
    struct gpio_v2_line_values v={.bits=0,.mask=1};
    for(;;){
        if(wait_seconds(1))return 14;
        v.bits^=1;
        if(sc(ioctl,request.fd,GPIO_V2_LINE_SET_VALUES_IOCTL,&v)<0)return 15;
    }
}
static char buf[2048];
static int snapshot(const char *path){
    int fd=sc(openat,-100,path,0);
    if(fd<0)return 0;
    int n=sc(read,fd,buf,sizeof buf-1);
    sc(close,fd,0,0);
    if(n<1)return 0;
    buf[n]=0;return 1;
}
// Unsigned subtraction also handles a tick counter passing 2^32.
static int cpu(void){
    static U old_total,old_idle;
    static int valid;
    if(!snapshot("/proc/stat")||buf[0]!='c'||buf[1]!='p'||buf[2]!='u'||buf[3]!=' ')return -1;
    char *p=buf+4;
    U total=0,idle=0;
    for(int i=0;i<8;i++){
        while(*p==' ')p++;
        if(*p<'0'||*p>'9')return -1;
        U x=0;
        while(*p>='0'&&*p<='9')x=10*x+(*p++-'0');
        total+=x;if(i==3||i==4)idle+=x;
    }
    U ticks=total-old_total,rest=idle-old_idle;
    int ok=valid && ticks && ticks<40000000u && rest<=ticks;
    old_idle=idle;old_total=total;valid=1;
    return ok?(int)(((ticks-rest)*100+ticks/2)/ticks):-1;
}
static U field(const char *key){
    for(char *p=buf;*p;){
        const char *q=key;
        while(*q&&*q==*p){q++;p++;}
        if(!*q){
            while(*p==' ')p++;
            if(*p<'0'||*p>'9')break;
            U n=0;while(*p>='0'&&*p<='9')n=n*10+(*p++-'0');
            if(*p==' ')return n;
            break;
        }
        while(*p&&*p!='\n')p++;
        if(*p)p++;
    }
    return ~0u;
}
static int address(const char *ip,struct sockaddr_in *to){
    Byte *bytes=(Byte *)&to->sin_addr;
    for(int i=0;i<4;i++){
        if(*ip<'0'||*ip>'9')return 0;
        U n=0;
        while(*ip>='0'&&*ip<='9'){n=10*n+(*ip++-'0');if(n>255)return 0;}
        bytes[i]=n;
        if(i<3&&*ip++!='.')return 0;
    }
    return !*ip&&bytes[0]&&bytes[0]<224;
}
static int udp(const char *ip,int slot){
    static struct sockaddr_in to={.sin_family=2,.sin_port=__builtin_bswap16(31331)};
    if(!address(ip,&to))return error("Bad receiver address",0);
    if(ready("s31-telemetry"))return 21;
    Byte random[8];char session[17];const char *hex="0123456789abcdef";
    int n=sc(getrandom,random,8,0);
    if(n!=8)return error("getrandom",n);
    for(int i=0;i<8;i++){session[2*i]=hex[random[i]>>4];session[2*i+1]=hex[random[i]&15];}
    session[16]=0;
    int fd=sc(socket,2,2|2048,0); // IPv4, datagram, nonblocking
    if(fd<0)return error("socket",fd);
    for(U seq=1;;seq++){
        Time t;
        int rc=sc(clock_gettime64,7,&t,0); // CLOCK_BOOTTIME
        if(rc<0)return error("uptime",rc);
        char packet[512];
        char *p=num(add(packet,"{\"v\":1,\"slot\":"),slot);
        p=add(add(p,",\"session\":\""),session);
        p=num(add(p,"\",\"seq\":"),seq);
        p=num(add(p,",\"uptime_s\":"),(U)t.sec);
        int busy=cpu();
        if(busy>=0)p=num(add(p,",\"cpu_pct\":"),busy);
        if(snapshot("/proc/meminfo")){
            U total=field("MemTotal:"),avail=field("MemAvailable:");
            if(total&&total!=~0u&&avail<=total){
                p=num(add(p,",\"mem_total_kib\":"),total);
                p=num(add(p,",\"mem_avail_kib\":"),avail);
            }
        }
        p=add(p,"}");
        long size=p-packet;
        long sent=call6(__NR_sendto,fd,(long)packet,size,0,(long)&to,sizeof to);
        // A link loss must not end the service or create a backlog.
        if(sent!=size){
            sc(close,fd,0,0);
            fd=sc(socket,2,2|2048,0);
            if(fd<0)return 22;
        }
        if(wait_seconds(3))return 23;
    }
}

typedef struct {
    const char *record;
    int pid;
    U launches,failures,retry,last_code;
} Worker;
#ifdef S31_COMMAND
#include "command.h"
static Worker workers[]={{.record="wire"},{.record="udp"},{.record="command"}};
#else
static Worker workers[]={{.record="wire"},{.record="udp"}};
#endif
enum { WORKER_COUNT=sizeof workers/sizeof workers[0] };

// The launcher has changed into a root-only directory on /run.
// Each record contains PID, start count, exit count and last exit/signal code.
static int record(const Worker *w){
    char line[80];
    char *p=num(line,w->pid);
    p=num(add(p," "),w->launches);
    p=num(add(p," "),w->failures);
    p=num(add(p," "),w->last_code);
    p=add(p,"\n");
    int f=call6(__NR_openat,AT_FDCWD,(long)"new",O_WRONLY|O_CREAT|O_TRUNC|O_NOFOLLOW,0600,0,0);
    if(f<0)return 1;
    int rc=sc(write,f,line,p-line);
    sc(close,f,0,0);
    return rc!=p-line || call6(__NR_renameat2,AT_FDCWD,(long)"new",AT_FDCWD,(long)w->record,0,0);
}
static int reap(Worker *w,int stop){
    siginfo_t info;
    info.si_pid=0;
    long rc=call6(__NR_waitid,P_PID,w->pid,(long)&info,WEXITED|(stop?0:WNOHANG),0,0);
    if(rc==-4)return 0;
    if(rc<0)return -1;
    if(!info.si_pid)return 0;
    w->pid=0;
    w->last_code=(info.si_code==CLD_EXITED?0:128)+info.si_status;
    if(!stop){w->failures++;w->retry=3;}
    return record(w)?-1:1;
}
static int supervise(const char *ip,int slot){
    if(sc(setsid,0,0,0)<0 && sc(getsid,0,0,0)!=sc(getpid,0,0,0))return 3;
    int lock=call6(__NR_openat,AT_FDCWD,(long)"lock",O_RDWR|O_CREAT|O_NOFOLLOW,0600,0,0);
    if(lock<0 || sc(flock,lock,LOCK_EX|LOCK_NB,0))return 2;
    if(sc(prctl,PR_SET_NAME,"s31-rack",0))return 3;
    parent_pid=sc(getpid,0,0,0);
    Worker manager={.record="manager",.pid=parent_pid,.launches=1};
#ifdef S31_COMMAND
    if(record(workers+2))return 4;
#endif
    if(record(workers)||record(workers+1)||record(&manager))return 4;
    for(;;){
        int rc=sc(faccessat,AT_FDCWD,"stop",0);
        if(!rc)break;
        if(rc!=-2)return 5;
        for(int i=0;i<WORKER_COUNT;i++){
            Worker *w=&workers[i];
            if(w->pid && reap(w,0)<0)return 6;
            if(w->pid)continue;
            if(w->retry){w->retry--;continue;}
            // clone with no shared flags is fork on RV32.
            int pid=call6(__NR_clone,SIGCHLD,0,0,0,0,0);
            if(!pid){
                sc(close,lock,0,0);
#ifdef S31_COMMAND
                if(i==2)return command_service(ip,slot);
#endif
                return i?udp(ip,slot):wire();
            }
            if(pid<0){w->retry=3;w->last_code=30;w->failures++;}
            else {w->pid=pid;w->launches++;}
            if(record(w))return 7;
        }
        if(wait_seconds(2))return 8;
    }
    // Only signal our own unreaped children. Never signal a PID read from disk.
    for(int i=0;i<WORKER_COUNT;i++){
        Worker *w=&workers[i];
        if(w->pid){
            sc(kill,w->pid,SIGTERM,0);
            while(w->pid)if(reap(w,1)<0)return 9;
        }
    }
    sc(unlinkat,AT_FDCWD,"manager",0);
    return 0;
}
int run(int argc,char **argv){
    struct sockaddr_in check;
    if(argc!=4||!same(argv[1],"watch")||!address(argv[2],&check))return 2;
    int slot=value(argv[3],4);
    return slot>0?supervise(argv[2],slot):2;
}
