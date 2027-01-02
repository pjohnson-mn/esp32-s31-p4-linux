// Optional rack command worker. Included only in the command-enabled ELF.
// A private socketpair is the entire interface between the two processes.
// The TCP process has no privileges. Only the broker talks to Control Center.
#include <linux/un.h>
#include <asm/poll.h>
#include <asm/socket.h>

#ifndef COMMAND_CONFIG
#define COMMAND_CONFIG "/mnt/apps/s31-rack/command.conf"
#endif
#ifndef COMMAND_SOCKET
#define COMMAND_SOCKET "/tmp/s31-control.sock"
#endif
#define CMD_PORT 31332
enum { MAX_TEXT=80, MAX_JSON=4096, MAX_LIST=8192, MAX_NAMES=16, TAG=32,
       MSG_NOSIG=0x4000, NONBLOCK=2048, MAX_HEADER=20+2+16+MAX_TEXT };
extern void rack_mac(Byte *,const Byte *,const Byte *,U);
extern int rack_equal(const Byte *,const Byte *);

// Freestanding memory intrinsics required by the standard library object.
void *memcpy(void *dst,const void *src,U size){
    Byte *d=dst;const Byte *s=src;
    while(size--)*d++=*s++;
    return dst;
}
void *memset(void *dst,int c,U size){
    Byte *d=dst;
    while(size--)*d++=c;
    return dst;
}

static Byte command_key[32];
static struct sockaddr_in local,client_pc,client_s3;
static char permitted[MAX_NAMES][49];
static int permitted_n;

static int alnum_ascii(char c){
    return (c>='0'&&c<='9')||(c>='A'&&c<='Z')||(c>='a'&&c<='z');
}
static int app_name(const char *s){
    int n=len(s);
    if(n<4||n>48||!alnum_ascii(*s))return 0;
    for(int i=1;i<n;i++)
        if(!alnum_ascii(s[i])&&s[i]!='-'&&s[i]!='_'&&s[i]!='.')return 0;
    return same(s+n-3,".py")||same(s+n-3,".sh");
}
static int permitted_app(const char *s){
    for(int i=0;i<permitted_n;i++)if(same(permitted[i],s))return 1;
    return 0;
}
static char *split(char **cursor,char sep){
    char *p=*cursor,*item=p;
    while(*p&&*p!=sep)p++;
    if(!*p)return 0;
    *p=0;*cursor=p+1;
    return item;
}
static int policy(const char *s3){
    int f=sc(openat,AT_FDCWD,COMMAND_CONFIG,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(f<0)return -1;
    char data[1025];int n=sc(read,f,data,sizeof data);
    sc(close,f,0,0);
    if(n<68||n>1024||data[n-1]!='\n')return -1;
    data[n]=0;
    if((int)len(data)!=n)return -1;
    char *p=data,*k=split(&p,'\n'),*board=split(&p,'\n'),*pc=split(&p,'\n');
    if(!k||len(k)!=64||!board||!pc||!address(board,&local)||
       !address(pc,&client_pc)||!address(s3,&client_s3))return -1;
    for(int i=0;i<64;i++){
        int h=k[i]>='0'&&k[i]<='9'?k[i]-'0':
              k[i]>='a'&&k[i]<='f'?k[i]-'a'+10:-1;
        if(h<0)return -1;
        command_key[i/2]=i%2?command_key[i/2]+h:h*16;
    }
    while(*p){
        char *name=split(&p,'\n');
        if(!name||!app_name(name)||permitted_n==MAX_NAMES||permitted_app(name))return -1;
        add(permitted[permitted_n++],name);
    }
    return 0;
}
static U now_ms(void){
    Time t;
    if(sc(clock_gettime64,1,&t,0))sc(exit,41,0,0);
    return (U)t.sec*1000u+(U)t.ns/1000000u;
}
static int wait_io(int fd,short events,U until){
    int ms=(int)(until-now_ms());
    if(ms<=0)return -1;
    struct pollfd p={fd,events,0};
    Time timeout={ms/1000,(ms%1000)*1000000};
    long n=call6(__NR_ppoll_time64,(long)&p,1,(long)&timeout,0,0,0);
    return n==1&&(p.revents&events)?0:-1;
}
static long send_msg(int fd,const void *p,U n){
    return call6(__NR_sendto,fd,(long)p,n,MSG_NOSIG,0,0);
}
static int transfer(int fd,void *ptr,int n,int sending,U deadline){
    Byte *p=ptr;
    while(n>0){
        if(wait_io(fd,sending?POLLOUT:POLLIN,deadline))return -1;
        int done=sending?send_msg(fd,p,n):sc(read,fd,p,n);
        if(done==-4||done==-11)continue;
        if(done<=0)return -1;
        p+=done;n-=done;
    }
    return 0;
}

// Only a known, same-UID local server may receive the fixed cc1 requests.
static int cc_request(const char *op,const char *name,char *out,int limit){
    static struct sockaddr_un addr={.sun_family=1,.sun_path=COMMAND_SOCKET};
    int fd=sc(socket,1,1|NONBLOCK,0);
    if(fd<0)return -1;
    int answer=-1;
    U deadline=now_ms()+3500;
    struct {int pid;U uid,gid;} peer;
    U size=sizeof peer;
    if(sc(connect,fd,&addr,sizeof addr)||
       call6(__NR_getsockopt,fd,SOL_SOCKET,SO_PEERCRED,(long)&peer,(long)&size,0)||
       size!=sizeof peer||peer.uid!=(U)sc(geteuid,0,0,0))goto finish;
    char line[96];
    char *p=add(add(add(add(line,op)," "),name)," 0\n");
    if(transfer(fd,line,p-line,1,deadline))goto finish;
    // Read header and payload together when possible.
    int got=0;
    while(got<24){
        if(wait_io(fd,POLLIN,deadline))goto finish;
        int n=sc(read,fd,line+got,24-got);
        if(n<=0)goto finish;
        got+=n;
        for(int i=0;i<got;i++)if(line[i]=='\n'){
            if(i<3||line[1]!=' '||(line[0]!='1'&&line[0]!='0'))goto finish;
            line[i]=0;
            int bytes=value(line+2,limit),have=got-i-1;
            if(bytes<0||have>bytes)goto finish;
            memcpy(out,line+i+1,have);
            if(transfer(fd,out+have,bytes-have,0,deadline))goto finish;
            out[bytes]=0;
            answer=line[0]=='1'?bytes:-2;
            goto finish;
        }
    }
finish:
    sc(close,fd,0,0);
    return answer;
}
static void err_json(char *out,const char *error){
    add(add(add(out,"{\"ok\":false,\"error\":\""),error),"\"}");
}
static void apps_json(char *out){
    static char list[MAX_LIST+1];
    int n=cc_request("list","x",list,MAX_LIST);
    if(n<0){err_json(out,"cc_unavailable");return;}
    char *cursor=list,*q=add(out,"{\"ok\":true,\"apps\":[");
    int count=0;
    while(*cursor){
        char *row=split(&cursor,'\n');
        if(!row){err_json(out,"cc_format");return;}
        char *name=split(&row,'\t');
        if(!name||!app_name(name))continue;
        if(!split(&row,'\t')||!split(&row,'\t'))continue;
        char *state=split(&row,'\t');
        if(!state||same(state,"File"))continue;
        if(len(state)>47||count>=MAX_NAMES){err_json(out,"cc_format");return;}
        for(char *s=state;*s;s++)if(!alnum_ascii(*s)&&*s!=' '&&*s!='-'){
            err_json(out,"cc_format");return;
        }
        if(count++)q=add(q,",");
        q=add(add(q,"{\"name\":\""),name);
        q=add(add(q,"\",\"state\":\""),state);
        q=add(q,permitted_app(name)?"\",\"control\":true}":"\",\"control\":false}");
    }
    add(q,"]}");
}
static void dispatch(int slot,char *op,char *out){
    char temp[128];
    if(same(op,"ping")){add(out,"{\"ok\":true,\"reply\":\"pong\"}");return;}
    if(same(op,"caps")){
        int on=cc_request("hello","x",temp,127)==3&&same(temp,"cc1");
        char *q=num(add(out,"{\"ok\":true,\"version\":1,\"slot\":"),slot);
        q=add(q,on?",\"cc\":true":",\"cc\":false");
        q=add(q,",\"commands\":[\"ping\",\"caps\",\"status\"");
        if(on)q=add(q,",\"apps\"");
        if(on&&permitted_n)q=add(q,",\"start\",\"stop\",\"restart\"");
        add(q,"]}");return;
    }
    if(same(op,"status")){
        Time t;
        if(sc(clock_gettime64,7,&t,0)){err_json(out,"clock");return;}
        char *q=num(add(out,"{\"ok\":true,\"slot\":"),slot);
        q=num(add(q,",\"uptime_s\":"),(U)t.sec);
        if(snapshot("/proc/meminfo")){
            U total=field("MemTotal:"),avail=field("MemAvailable:");
            if(total&&total!=~0u&&avail<=total){
                q=num(add(q,",\"mem_total_kib\":"),total);
                q=num(add(q,",\"mem_avail_kib\":"),avail);
            }
        }
        add(q,"}");return;
    }
    if(same(op,"apps")){apps_json(out);return;}
    char *p=op,*verb=split(&p,' '),*name=split(&p,' ');
    if(!verb||!name||!app_name(name)||!same(p,"confirm")||
       !(same(verb,"start")||same(verb,"stop")||same(verb,"restart"))){
        err_json(out,"invalid_command");return;
    }
    if(!permitted_app(name)){err_json(out,"not_allowed");return;}
    int result=cc_request(verb,name,temp,127);
    if(result<0)err_json(out,result==-2?"cc_rejected":"outcome_unknown");
    else add(out,"{\"ok\":true,\"accepted\":true}");
}
static int bridge(int fd,int slot){
    char op[MAX_TEXT+1],out[MAX_JSON+1];
    for(;;){
        int n=sc(read,fd,op,sizeof op);
        if(n<=0||n>MAX_TEXT)return 42;
        for(int i=0;i<n;i++)if(op[i]<32||op[i]>126)return 43;
        op[n]=0;
        dispatch(slot,op,out);
        if(send_msg(fd,out,len(out))!=(int)len(out))return 44;
    }
}

// SC01 handles one authenticated request per TCP connection. HMAC covers
// direction, challenge, client ID, both lengths and the exact message bytes.
static int serve_one(int tcp,int ipc){
    Byte frame[1+MAX_HEADER+2+MAX_JSON+TAG],expected[TAG];
    Byte *hello=frame+1,*req=hello+20;
    memcpy(hello,"SC01",4);
    if(sc(getrandom,hello+4,16,0)!=16)return -1;
    U end=now_ms()+4000;
    if(transfer(tcp,hello,20,1,end)||transfer(tcp,req,2,0,end))return 0;
    int size=req[0]*256+req[1];
    if(size<17||size>16+MAX_TEXT||transfer(tcp,req+2,size+TAG,0,end))return 0;
    Byte *reply=req+2+size;
    frame[0]='Q';
    rack_mac(expected,command_key,frame,reply-frame);
    if(!rack_equal(expected,reply))return 0;
    for(int i=16;i<size;i++)if(req[2+i]<32||req[2+i]>126)return 0;
    if(send_msg(ipc,req+18,size-16)!=size-16||wait_io(ipc,POLLIN,now_ms()+5000))return -1;
    int n=sc(read,ipc,reply+2,MAX_JSON);
    if(n<=0)return -1;
    reply[0]=n>>8;reply[1]=n;
    frame[0]='R';
    rack_mac(reply+2+n,command_key,frame,(reply+2+n)-frame);
    transfer(tcp,reply,2+n+TAG,1,now_ms()+3000);
    return 0;
}
static int network(int ipc,int parent){
    // No root privilege while accepting or processing TCP. Distinct from the
    // account that runs scripts and the two monitoring workers.
    if(sc(geteuid,0,0,0)==0){
        if(sc(setgroups,0,0,0)||sc(setgid,61032,0,0)||sc(setuid,61032,0,0)||
           sc(geteuid,0,0,0)!=61032)return 45;
    }
    if(sc(prctl,PR_SET_NO_NEW_PRIVS,1,0)||sc(prctl,PR_SET_DUMPABLE,0,0)||
       sc(prctl,PR_SET_PDEATHSIG,SIGKILL,0)||sc(getppid,0,0,0)!=parent||
       sc(chdir,"/",0,0))return 46;
    int sock=sc(socket,2,1,0),yes=1;
    local.sin_family=2;local.sin_port=__builtin_bswap16(CMD_PORT);
    if(sock<0||call6(__NR_setsockopt,sock,SOL_SOCKET,SO_REUSEADDR,(long)&yes,4,0)
       ||sc(bind,sock,&local,sizeof local)||sc(listen,sock,3,0))return 47;
    if(sc(prctl,PR_SET_NAME,"s31-command",0))return 48;
    for(;;){
        struct sockaddr_in from;
        U n=sizeof from;
        int tcp=call6(__NR_accept4,sock,(long)&from,(long)&n,NONBLOCK,0,0);
        if(tcp==-4||tcp==-103)continue;
        if(tcp<0)return 49;
        if(n==sizeof from && (from.sin_addr.s_addr==client_s3.sin_addr.s_addr||
                              from.sin_addr.s_addr==client_pc.sin_addr.s_addr)){
            if(serve_one(tcp,ipc)<0)return 50;
        }
        sc(close,tcp,0,0);
    }
}
static int command_service(const char *s3,int slot){
    int pair[2];
    if(sc(prctl,PR_SET_PDEATHSIG,SIGKILL,0)||sc(getppid,0,0,0)!=parent_pid||
       sc(prctl,PR_SET_DUMPABLE,0,0)||sc(prctl,PR_SET_NAME,"s31-cmd-bridge",0))return 31;
    if(policy(s3))return 32;
    if(call6(__NR_socketpair,1,5,0,(long)pair,0,0))return 33; // AF_UNIX, SOCK_SEQPACKET
    int parent=sc(getpid,0,0,0);
    int pid=call6(__NR_clone,SIGCHLD,0,0,0,0,0);
    if(pid<0)return 34;
    if(!pid){
        sc(close,pair[0],0,0);
        return network(pair[1],parent);
    }
    sc(close,pair[1],0,0);
    // Listener exit closes the private socket. The rack watcher then restarts
    // this pair independently, including when the board did not have an IP.
    int rc=bridge(pair[0],slot);
    siginfo_t info;
    info.si_pid=0;
    if(!call6(__NR_waitid,P_PID,pid,(long)&info,WEXITED|WNOHANG,0,0)&&info.si_pid
       &&info.si_code==CLD_EXITED)return info.si_status;
    return rc;
}
