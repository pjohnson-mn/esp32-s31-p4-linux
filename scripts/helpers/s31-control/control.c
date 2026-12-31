#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <sys/syscall.h>
#include <unistd.h>
#include "metrics.h"

#define MAXFILE 65536
#define MAXAPPS 16
#define LOGSIZE 8192
#define PATHLEN 49
#ifdef LOCAL_TEST
#define WORK "store"
#define SOCK ".cc.sock"
#else
#define WORK "/mnt/control"
#define SOCK "/tmp/s31-control.sock"
#endif
struct job {
    char name[PATHLEN],state[48],log[LOGSIZE];
    pid_t pid;
    int pipe,auto_on,retry,failures,stopping,relaunch;
    size_t count;
    long long started,due;
};
static struct job jobs[MAXAPPS];
static char buf[MAXFILE+1],out[MAXFILE+1],board[32];
static int quit;
static void fatal(const char *msg) {perror(msg);exit(1);}
static int xfer(int fd,void *p,size_t n,int writing){
    while(n){
        ssize_t k=writing?write(fd,p,n):read(fd,p,n);
        if(k<0 && errno==EINTR) continue;
        if(k<=0)return -1;
        p=(char *)p+k;n-=k;
    }
    return 0;
}
static int line(int fd,char *dst,size_t n){
    for(size_t i=0;i<n-1;i++){
        if(xfer(fd,dst+i,1,0))return -1;
        if(dst[i]=='\n'){dst[i]=0;return 0;}
    }
    return -1;
}
static void senddata(int fd,int ok,void *p,size_t n){
    char head[40];
    int l=snprintf(head,sizeof head,"%d %zu\n",ok,n);
    if(!xfer(fd,head,l,1))xfer(fd,p,n,1);
}
#define fail(s) do{senddata(fd,0,(void *)(s),strlen(s));return;}while(0)
#define done() do{senddata(fd,1,"",0);return;}while(0)
static int valid(const char *s){
    return *s && strlen(s)<PATHLEN && isalnum((unsigned char)*s) &&
        strspn(s,"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-")==strlen(s);
}
static int kind(const char *s){
    const char *ext=strrchr(s,'.');
    return !ext?0:!strcmp(ext,".py")?1:!strcmp(ext,".sh")?2:0;
}
static void clear_job(struct job *j){
    memset(j,0,sizeof *j);
    j->pipe=-1;
}
static struct job *lookup(const char *s,int add){
    struct job *empty=NULL;
    for(int i=0;i<MAXAPPS;i++){
        if(!strcmp(jobs[i].name,s))return &jobs[i];
        if(!jobs[i].name[0]&&!empty)empty=&jobs[i];
    }
    if(!empty||!add)return NULL;
    strcpy(empty->name,s);strcpy(empty->state,"Stopped");empty->pipe=-1;
    return empty;
}
static int regular(const char *s){
    struct stat st;
    return !lstat(s,&st)&&S_ISREG(st.st_mode)&&st.st_nlink==1&&st.st_uid==geteuid();
}
static int publish(const char *s,char *p,size_t n,int replace){
    struct statvfs v;
    if(statvfs(".",&v)||(unsigned long long)v.f_bavail*v.f_frsize<(unsigned long long)n+262144)return -1;
    char tmp[]=".stage-XXXXXX";
    int f=mkstemp(tmp);
    if(f<0)return -1;
    int rc=xfer(f,p,n,1)||fchmod(f,0644)||fsync(f);
    if(close(f))rc=1;
    if(!rc)rc=replace?rename(tmp,s):link(tmp,s);
    if(rc||!replace)unlink(tmp);
    return rc;
}
static void logadd(struct job *j,const char *p,size_t n){
    if(j->count+n>LOGSIZE){
        size_t drop=j->count+n-LOGSIZE;
        memmove(j->log,j->log+drop,j->count-drop);j->count-=drop;
    }
    memcpy(j->log+j->count,p,n);j->count+=n;
}
static void drain(struct job *j){
    char b[1024];
    if(j->pipe<0)return;
    for(int i=0;i<16;i++){
        ssize_t n=read(j->pipe,b,sizeof b);
        if(n<0)break;
        if(!n){close(j->pipe);j->pipe=-1;break;}
        logadd(j,b,n);
    }
}
static void launch(struct job *j){
    int p[2];
    j->due=0;j->stopping=0;j->relaunch=0;
    strcpy(j->state,"Start failed");
    if(!regular(j->name)||pipe2(p,O_CLOEXEC))return;
    pid_t pid=fork();
    if(pid<0){close(p[0]);close(p[1]);return;}
    if(!pid){
        if(setpgid(0,0)||dup2(p[1],1)<0||dup2(p[1],2)<0)_exit(126);
        close(p[0]);close(p[1]);signal(SIGPIPE,SIG_DFL);signal(SIGHUP,SIG_DFL);
        umask(077);
        char *env[]={"PATH=/usr/bin:/bin","HOME=/tmp","TMPDIR=/tmp","LC_ALL=C",NULL};
#ifndef LOCAL_TEST
        struct rlimit lim={0,0};
        if(setrlimit(RLIMIT_CORE,&lim))_exit(126);
        lim.rlim_cur=lim.rlim_max=16;
        if(setrlimit(RLIMIT_NPROC,&lim))_exit(126);
        lim.rlim_cur=lim.rlim_max=262144;
        if(setrlimit(RLIMIT_FSIZE,&lim))_exit(126);
        if(setgroups(0,NULL)||setgid(61031)||setuid(61031)||
           prctl(PR_SET_NO_NEW_PRIVS,1L,0L,0L,0L)){
            perror("Cannot drop privileges");_exit(126);
        }
#endif
        if(kind(j->name)==1){
            char *args[]={"python3","-B","-u",j->name,NULL};
            execve("/usr/bin/python3",args,env);
        }else{
            char *args[]={"sh",j->name,NULL};
            execve("/bin/sh",args,env);
        }
        perror("exec");_exit(127);
    }
    close(p[1]);setpgid(pid,pid);
    fcntl(p[0],F_SETFL,O_NONBLOCK);j->pipe=p[0];j->pid=pid;
    j->started=millis();strcpy(j->state,"Running");
    const char *mark="\n--- started ---\n";logadd(j,mark,strlen(mark));
}
static void stopjob(struct job *j,int again){
    j->due=0;j->relaunch=again;j->failures=0;
    if(j->pid){
        kill(-j->pid,SIGTERM);j->stopping=1;j->due=millis()+3000;
        strcpy(j->state,"Stopping");
    }else if(again)launch(j);
    else strcpy(j->state,"Stopped");
}
static void tick(void){
    int status;pid_t pid;
    while((pid=waitpid(-1,&status,WNOHANG))>0){
        for(int i=0;i<MAXAPPS;i++){
            struct job *j=&jobs[i];if(j->pid!=pid)continue;
            kill(-pid,SIGKILL);drain(j);
            if(j->pipe>=0)close(j->pipe);
            j->pipe=-1;j->pid=0;j->due=0;
            if(j->stopping){
                j->stopping=0;strcpy(j->state,"Stopped");
                if(j->relaunch&&!quit)launch(j);
            }else{
                snprintf(j->state,sizeof j->state,WIFEXITED(status)?"Exit %d":"Signal %d",
                         WIFEXITED(status)?WEXITSTATUS(status):WTERMSIG(status));
                if(status&&j->retry&&!quit){
                    if(millis()-j->started>60000)j->failures=0;
                    if(++j->failures<=3){
                        j->due=millis()+5000;
                        strcpy(j->state,"Retry pending");
                    }else strcpy(j->state,"Retry limit");
                }
            }
        }
    }
    for(int i=0;i<MAXAPPS;i++){
        struct job *j=&jobs[i];
        if(j->due&&millis()>=j->due){
            if(j->pid)kill(-j->pid,SIGKILL);
            else if(!quit)launch(j);
        }
    }
}
static size_t files(int init){
    DIR *d=opendir(".");if(!d)return 0;
    size_t n=0;struct dirent *e;
    while((e=readdir(d))){
        const char *s=e->d_name;
        struct stat st;
        if(!valid(s)||!regular(s)||lstat(s,&st))continue;
        struct job *j=kind(s)?lookup(s,1):NULL;
        if(init){
            if(j){
                char pol[64],v[2];snprintf(pol,sizeof pol,".%.48s.cfg",s);
                int f=open(pol,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
                if(f>=0){
                    if(read(f,v,2)==2){j->auto_on=v[0]=='1';j->retry=v[1]=='1';}
                    close(f);
                }
            }
        }else if(n+200<MAXFILE){
            n+=snprintf(out+n,200,"%s\t%lld\t%d\t%s\t%d\t%d\t%lld\n",s,
                (long long)st.st_size,j?j->pid:0,j?j->state:"File",j?j->auto_on:0,
                j?j->retry:0,j&&j->pid?(millis()-j->started)/1000:0LL);
        }
    }
    closedir(d);return n;
}
static size_t processes(void){
    DIR *d=opendir("/proc");if(!d)return 0;
    size_t n=0;struct dirent *e;
    while((e=readdir(d))&&n+256<MAXFILE){
        if(!isdigit((unsigned char)*e->d_name))continue;
        char path[64],b[1024];
        snprintf(path,sizeof path,"/proc/%d/stat",atoi(e->d_name));
        FILE *f=fopen(path,"r");if(!f)continue;
        int got=fgets(b,sizeof b,f)!=NULL;fclose(f);
        if(!got)continue;
        char *l=strchr(b,'('),*r=strrchr(b,')');
        if(!l||!r||r<=l)continue;
        *r=0;for(char *c=l+1;*c;c++)if(*c<' ')*c='?';
        unsigned long long cpu=0,start=0;long rss=0;char state=r[2];
        int k=3;
        for(char *v=strtok(r+2," ");v;v=strtok(NULL," "),k++){
            if(k==14||k==15)cpu+=strtoull(v,NULL,10);
            if(k==22)start=strtoull(v,NULL,10);
            if(k==24){rss=atol(v);break;}
        }
        n+=snprintf(out+n,256,"%d\t%.63s\t%c\t%ld\t%llu\t%llu\n",
            atoi(e->d_name),l+1,state,rss*(sysconf(_SC_PAGESIZE)/1024),
            cpu*1000/sysconf(_SC_CLK_TCK),start);
    }
    closedir(d);return n;
}
#include "hardware.h"
static void request(int fd){
    char h[120],cmd[20],s[PATHLEN],tail;
    unsigned n;
    if(line(fd,h,sizeof h)||sscanf(h,"%19s %48s %u%c",cmd,s,&n,&tail)!=3||
       n>MAXFILE||!valid(s)||xfer(fd,buf,n,0))fail("Bad request");
    buf[n]=0;
    if(!strcmp(cmd,"hello")){senddata(fd,1,"cc1",3);return;}
    if(!strcmp(cmd,"status")){
        sample(board);if(!used)fail("Sampling failed");
        senddata(fd,1,json,used);return;
    }
    if(!strcmp(cmd,"list")){senddata(fd,1,out,files(0));return;}
    if(!strcmp(cmd,"processes")){senddata(fd,1,out,processes());return;}
    if(!strcmp(cmd,"hardware")){senddata(fd,1,out,hardware());return;}
    if(!strcmp(cmd,"kernel")){
#ifdef SYS_syslog
        long k=syscall(SYS_syslog,3,out,16384);
        if(k>=0){senddata(fd,1,out,k);return;}
#endif
        fail("Kernel log unavailable on this system");
    }
    if(!strcmp(cmd,"shutdown")){quit=1;done();}
    struct job *j=kind(s)?lookup(s,0):NULL;
    int exists=regular(s);
    if(!strcmp(cmd,"read")){
        if(!exists)fail("No such file");
        int f=open(s,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
        if(f<0)fail("Open failed");
        struct stat st;
        int rc=fstat(f,&st)||st.st_size<0||st.st_size>MAXFILE||xfer(f,out,st.st_size,0);
        close(f);
        if(rc)fail("Read failed or file too large");
        senddata(fd,1,out,st.st_size);return;
    }
    if(!strcmp(cmd,"log")&&j){drain(j);senddata(fd,1,j->log,j->count);return;}
    if(!strcmp(cmd,"policy")&&j&&exists){
        if(n!=2||strspn(buf,"01")!=2)fail("Invalid policy");
        char p[64];snprintf(p,sizeof p,".%.48s.cfg",s);
        if(publish(p,buf,n,1))fail("Cannot save policy");
        j->auto_on=buf[0]=='1';j->retry=buf[1]=='1';
        if(!j->retry&&!j->pid&&j->due)stopjob(j,0);
        done();
    }
    if(j&&exists){
        if(!strcmp(cmd,"start")){
            if(j->pid)fail("Already running");
            stopjob(j,1);if(!j->pid)fail("Start failed");done();
        }
        if(!strcmp(cmd,"stop")){stopjob(j,0);done();}
        if(!strcmp(cmd,"restart")){stopjob(j,1);done();}
    }
    if(j&&(j->pid||j->due))fail("Stop this application first");
    if(!strcmp(cmd,"remove")&&exists){
        char p[64];snprintf(p,sizeof p,".%.48s.cfg",s);
        if(unlink(p)&&errno!=ENOENT)fail("Cannot remove policy");
        if(unlink(s))fail("Cannot remove file");
        if(j)clear_job(j);
        done();
    }
    if(!strcmp(cmd,"create")||!strcmp(cmd,"save")){
        int replace=!strcmp(cmd,"save");
        if(replace!=exists)fail("File already exists or went missing");
        if(!replace&&files(0)>12000)fail("File limit reached");
        if(kind(s)&&!j&&!(j=lookup(s,1)))fail("Limit of 16 apps reached");
        if(publish(s,buf,n,replace)){
            if(!exists&&j)clear_job(j);
            fail("Write failed. Check storage and 256 KiB reserve.");
        }
        done();
    }
    fail("Unknown action or file");
}
static struct sockaddr_un addr={.sun_family=AF_UNIX,.sun_path=SOCK};
#if defined(EMULATE) && defined(LOCAL_TEST)
#include "emulate.h"
#endif
static void supervisor(int ready){
    signal(SIGHUP,SIG_IGN);signal(SIGPIPE,SIG_IGN);
    if(setsid()<0)fatal("setsid");
    int null=open("/dev/null",O_RDWR);
    for(int i=0;i<3;i++)if(dup2(null,i)<0)_exit(1);
    if(null>2)close(null);
    int lock=open(".lock",O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600);
    if(lock<0||flock(lock,LOCK_EX|LOCK_NB))_exit(1);
    int sock=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
    if(sock<0)_exit(1);
    unlink(SOCK);
    if(bind(sock,(struct sockaddr*)&addr,sizeof addr)||listen(sock,4))_exit(1);
    /* fd 0 is the supervisor's stdin. Unused pipes must never refer to it. */
    for(int i=0;i<MAXAPPS;i++)jobs[i].pipe=-1;
    init_metrics();files(1);
    for(int i=0;i<MAXAPPS;i++)if(jobs[i].auto_on)launch(&jobs[i]);
    write(ready,"Y",1);close(ready);
    struct pollfd pf[MAXAPPS+1];
    while(!quit){
        tick();
        pf[0]=(struct pollfd){sock,POLLIN,0};int busy=0;
        for(int i=0;i<MAXAPPS;i++){
            int fd=jobs[i].pid ? jobs[i].pipe : -1;
            pf[i+1]=(struct pollfd){fd,POLLIN,0};
            if(jobs[i].pid||jobs[i].due)busy=1;
        }
        if(poll(pf,MAXAPPS+1,busy?500:-1)<0)continue;
        for(int i=0;i<MAXAPPS;i++)if(pf[i+1].revents)drain(&jobs[i]);
        if(pf[0].revents&POLLIN){
            int fd=accept4(sock,NULL,NULL,SOCK_CLOEXEC);
            if(fd>=0){
                struct timeval tv={4,0};
                setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv);
                setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof tv);
                struct ucred cred;socklen_t sz=sizeof cred;
                if(!getsockopt(fd,SOL_SOCKET,SO_PEERCRED,&cred,&sz)&&cred.uid==geteuid())request(fd);
                close(fd);
            }
        }
    }
    close(sock);unlink(SOCK);
    for(int i=0;i<MAXAPPS;i++)stopjob(&jobs[i],0);
    for(int i=0;i<40;i++){
        tick();int live=0;
        for(int k=0;k<MAXAPPS;k++)if(jobs[k].pid)live++;
        if(!live)break;
        usleep(100000);
    }
    _exit(0);
}
static int connect_local(void){
    int s=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
    if(s<0)fatal("socket");
    if(connect(s,(struct sockaddr*)&addr,sizeof addr)){int saved=errno;close(s);errno=saved;return -1;}
    struct ucred c;socklen_t len=sizeof c;
    if(getsockopt(s,SOL_SOCKET,SO_PEERCRED,&c,&len)||c.uid!=geteuid())fatal("peer");
    return s;
}
int main(int argc,char **argv){
    struct in_addr a;
    int stop_only=argc==3&&!strcmp(argv[2],"--shutdown");
    if((argc!=2&&!stop_only)||inet_pton(AF_INET,argv[1],&a)!=1)return 2;
    if(strlen(argv[1])>=sizeof board)return 2;
    strcpy(board,argv[1]);
    umask(077);
#ifndef LOCAL_TEST
    if(geteuid()!=0)return 2;
    FILE *m=fopen("/proc/mounts","r");char row[512];int mounted=0;
    if(m){
        while(fgets(row,sizeof row,m))if(!strncmp(row,"mtd:storage /mnt jffs2 rw",strlen("mtd:storage /mnt jffs2 rw")))mounted=1;
        fclose(m);
    }
    if(!mounted){fputs("RC1 storage unavailable\n",stderr);return 1;}
#endif
    if(stop_only&&access(WORK,F_OK)&&errno==ENOENT)return 0;
    if(mkdir(WORK,0700)&&errno!=EEXIST)fatal(WORK);
    struct stat st;
    if(lstat(WORK,&st)||!S_ISDIR(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&022))fatal("unsafe directory");
    if(chdir(WORK)||((st.st_mode&07777)!=0755&&chmod(".",0755)))fatal("workspace");
    int fd=connect_local();
    if(stop_only){
        if(fd<0){
            if(errno!=ENOENT&&errno!=ECONNREFUSED)fatal("check supervisor");
            puts("Already stopped");return 0;
        }
        char h[40];
        if(xfer(fd,"shutdown x 0\n",13,1)||line(fd,h,sizeof h)||strcmp(h,"1 0"))return 1;
        puts("Supervisor stopping. Wait five seconds before reconnecting.");return 0;
    }
    if(fd<0){
        int p[2];if(pipe2(p,O_CLOEXEC))fatal("ready");
        pid_t pid=fork();if(pid<0)fatal("fork");
        if(!pid){close(p[0]);supervisor(p[1]);}
        close(p[1]);char mark;
        if(read(p[0],&mark,1)!=1){fputs("Supervisor startup failed\n",stderr);return 1;}
        close(p[0]);fd=connect_local();
    }
    if(fd<0)fatal("connect");
    /* SSH stdio relay. Transfer a complete message before holding the service. */
    close(fd);
    char h[120],cmd[20],s[PATHLEN],tail;unsigned n;
    while(!line(0,h,sizeof h)){
        if(sscanf(h,"%19s %48s %u%c",cmd,s,&n,&tail)!=3||n>MAXFILE||xfer(0,buf,n,0))return 2;
        fd=connect_local();if(fd<0)return 1;
        strcat(h,"\n");
        if(xfer(fd,h,strlen(h),1)||xfer(fd,buf,n,1)||line(fd,h,sizeof h))return 1;
        int ok;
        if(sscanf(h,"%d %u",&ok,&n)!=2||n>MAXFILE||xfer(fd,buf,n,0))return 1;
        close(fd);senddata(1,ok,buf,n);
    }
    return 0;
}
