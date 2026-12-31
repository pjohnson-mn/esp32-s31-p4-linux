// Small single-threaded RV32 Linux HTTP server. Every file served is compiled in.
// The fixed descriptor pool handles idle browser sockets during inference.
#include "assets.h"
typedef unsigned short US;
enum { PORT=8081, SLOTS=8, BUF=4608, MAXBODY=8+MAX_PROMPT, READ=1, WRITE=4 };
static long sys6(long n,long a,long b,long c,long d,long e,long f){
    register long id asm("a7")=n, x asm("a0")=a, y asm("a1")=b, z asm("a2")=c;
    register long p asm("a3")=d, q asm("a4")=e, r asm("a5")=f;
    asm volatile("ecall":"+r"(x):"r"(id),"r"(y),"r"(z),"r"(p),"r"(q),"r"(r):"memory");
    return x;
}
void *memset(void *d,int v,unsigned n){Byte *p=d;while(n--)*p++=v;return d;}
void *memcpy(void *d,const void *s,unsigned n){Byte *p=d;const Byte *q=s;while(n--)*p++=*q++;return d;}
static int starts(const char *p,const char *s){
    while(*s)if(*p++!=*s++)return 0;
    return 1;
}
static int same(const char *p,const char *s){return starts(p,s)&&!p[length(s)];}
static void closefd(int fd){syscall3(57,fd,0,0);}
typedef struct {char data[1000];int n;} Str;
static void put(Str *s,char c){if(s->n<(int)sizeof s->data)s->data[s->n++]=c;}
static void add(Str *s,const char *p){while(*p)put(s,*p++);}
static void num(Str *s,U v){
    if(v>9)num(s,v/10);
    put(s,'0'+v%10);
}
static void metric(Str *s,const char *name,int value){
    add(s,",\"");add(s,name);add(s,"\":");
    if(value<0)add(s,"null");else num(s,value);
}
// Read a bounded prefix only. Both per-CPU rows precede the long IRQ row.
static char proc[4096];
static int readproc(const char *name){
    int fd=sys6(56,-100,(long)name,0,0,0,0);
    proc[0]=0;if(fd<0)return 0;
    long r=syscall3(63,fd,(long)proc,sizeof(proc)-1);
    closefd(fd);if(r<=0)return 0;
    proc[r]=0;return 1;
}
static char *row(const char *label){
    char *p=proc;
    while(*p){
        if(starts(p,label))return p+length(label);
        while(*p&&*p!='\n')p++;
        if(*p)p++;
    }
    return 0;
}
static int field(const char *label){
    char *p=row(label);if(!p)return -1;
    while(*p==' '||*p=='\t')p++;
    if(*p<'0'||*p>'9')return -1;
    U x=0;while(*p>='0'&&*p<='9')x=x*10+*p++-'0';
    return x>2147483647u?-1:(int)x;
}
typedef struct {U all,idle;int ready,used;} Cpu;
static Cpu cores[2]={{0,0,0,-1},{0,0,0,-1}};
static U sampled,prior_cpu;
static int cpu_valid,app_cpu=-1;
static void process_sample(U now){
    // Optional CLOCK_PROCESS_CPUTIME_ID. One full core is 100.0%.
    long long t[2];
    U span=now-sampled;
    app_cpu=-1;
    if(syscall3(403,2,(long)t,0)){cpu_valid=0;return;}
    U cpu=(U)t[0]*1000+(U)t[1]/1000000;
    U spent=cpu-prior_cpu;
    if(cpu_valid && span>=950 && span<3600000 && spent<=span+50)
        app_cpu=(spent*1000+span/2)/span;
    prior_cpu=cpu;cpu_valid=1;
}
static int available=-1,total=-1,rss=-1,peak=-1;
static void sample_cpu(Cpu *c,const char *label){
    char *p=row(label);U sum=0,idle=0;
    c->used=-1;
    if(!p){c->ready=0;return;}
    for(int i=0;i<8;i++){
        while(*p==' '||*p=='\t')p++;
        if(*p<'0'||*p>'9'){c->ready=0;return;}
        U x=0;while(*p>='0'&&*p<='9')x=x*10+*p++-'0';
        sum+=x;if(i==3||i==4)idle+=x;
    }
    U delta=sum-c->all,rest=idle-c->idle;
    if(c->ready&&delta&&rest<=delta&&delta<4000000)
        c->used=((delta-rest)*1000+delta/2)/delta;
    c->all=sum;c->idle=idle;c->ready=1;
}
static void sample(void){
    U now=ms();if(sampled&&now-sampled<950)return;
    process_sample(now);sampled=now;
    readproc("/proc/stat");sample_cpu(cores,"cpu0 ");sample_cpu(cores+1,"cpu1 ");
    readproc("/proc/meminfo");available=field("MemAvailable:");total=field("MemTotal:");
    readproc("/proc/self/status");rss=field("VmRSS:");peak=field("VmHWM:");
}
static void metrics(Str *s){
    metric(s,"appcpu",app_cpu);metric(s,"cpu0",cores[0].used);metric(s,"cpu1",cores[1].used);
    metric(s,"available",available);metric(s,"total",total);
    metric(s,"rss",rss);metric(s,"peak",peak);
}
typedef struct {
    int fd,mode,used,head,amount,sent,remaining;
    U since;
    const Byte *extra;
    char buf[BUF+1];
} Client;
static Client clients[SLOTS];
typedef struct {
    Client *owner;
    int ids[MAX_PROMPT+2],n,pos,token,limit,k,temp,count,stop;
    U seed,start,lastsample;
} Job;
static Job job;
enum {INPUT,OUTPUT,STREAM};
static void clear_bytes(void *mem,U size){
    volatile Byte *p=mem;while(size--)*p++=0;
}
static void forget(void){
    // Only positions already computed can contain attention state.
    int end=job.pos;
    if(end>N)end=N;
    for(int l=0;l<L;l++){
        clear_bytes(keys[l],end*K*sizeof(float));clear_bytes(values[l],end*K*sizeof(float));
    }
    clear_bytes(&job,sizeof job);
    clear_bytes(logits,sizeof logits);clear_bytes(prob,sizeof prob);
}
static void drop(Client *c){
    if(job.owner==c)forget();
    if(c->fd>=0)closefd(c->fd);
    clear_bytes(c,sizeof *c);c->fd=-1;
}
static void stage(Client *c,Str *s,int mode){
    c->mode=mode;c->used=s->n;c->sent=0;c->since=ms();
    memcpy(c->buf,s->data,s->n);
}
static void response(Client *c,const char *code,const char *mime,const void *data,int len){
    Str s;s.n=0;
    add(&s,"HTTP/1.1 ");add(&s,code);
    add(&s,"\r\nConnection: close\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
           "Content-Security-Policy: default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'\r\n"
           "Content-Type: ");add(&s,mime);
    if(len>=0){add(&s,"\r\nContent-Length: ");num(&s,len);}
    add(&s,"\r\n\r\n");
    stage(c,&s,len<0?STREAM:OUTPUT);
    c->extra=data;c->remaining=len>0?len:0;
}
static void json(Client *c,const char *code,const char *data,int len){
    response(c,code,"application/json",0,len);
    memcpy(c->buf+c->used,data,len);c->used+=len;c->remaining=0;
}
static void message(Client *c,const char *code,const char *body){json(c,code,body,length(body));}
static void bad(Client *c){message(c,"400 Bad Request","{\"error\":\"Invalid Story Lab request.\"}");}
static void begin(Client *c,const Byte *body,int size){
    if(job.owner){message(c,"409 Conflict","{\"error\":\"Board busy. Wait for the current story to finish.\"}");return;}
    if(size<8||size>MAXBODY||body[0]!=size-8||body[2]<5||body[2]>200||!body[3]||body[3]>64){bad(c);return;}
    for(int j=8;j<size;j++)if(body[j]<32||body[j]>126){bad(c);return;}
    int n=encode(job.ids,(const char*)body+8);
    if(!n||n+body[1]+1>N){bad(c);return;}
    job.n=n;job.token=job.ids[n-1];job.owner=c;job.limit=body[1]+1;job.temp=body[2];job.k=body[3];
    for(int i=0;i<4;i++)job.seed|=(U)body[i+4]<<(8*i);
    clear_bytes(c->buf,sizeof c->buf);
    response(c,"200 OK","application/x-ndjson",0,-1);
    sample();
    Str s;s.n=0;add(&s,"{\"type\":\"start\",\"prompt\":");num(&s,n);add(&s,",\"seed\":");num(&s,job.seed);
    metrics(&s);add(&s,"}\n");memcpy(c->buf+c->used,s.data,s.n);c->used+=s.n;
    job.start=ms();job.lastsample=job.start;
}
static void piece(Str *s,int id,int first){
    Byte one[2];const Byte *p;
    if(id<259){one[0]=(Byte)(id-3);one[1]=0;p=one;if(*p>=127)return;}
    else{p=pieces[id];if(first&&*p==' ')p++;}
    while(*p){
        Byte ch=*p++;
        if(ch=='\n'){add(s,"\\n");continue;}
        if(ch<32)continue;
        if(ch=='"'||ch=='\\')put(s,'\\');
        put(s,ch);
    }
}
static void step(Client *c){
    Str s;s.n=0;
    const char *done=job.stop?"Stopped":job.count>=job.limit?"Limit reached":0;
    if(!done&&job.pos<job.n-1){
        forward(job.ids[job.pos],job.pos,0);job.pos++;
        if(job.pos%4)return;
        add(&s,"{\"type\":\"prefill\",\"done\":");num(&s,job.pos);
    }else if(!done){
        forward(job.token,job.pos++,1);
        job.token=choose(&job.seed,job.k,job.temp/100.f);
        if(job.token<3)done="End of story";
        else{
            add(&s,"{\"type\":\"token\",\"count\":");num(&s,++job.count);
            add(&s,",\"text\":\"");piece(&s,job.token,job.n==1&&job.count==1);put(&s,'"');
        }
    }
    U now=ms();
    if(done){
        add(&s,"{\"type\":\"done\",\"reason\":\"");add(&s,done);add(&s,"\",\"count\":");num(&s,job.count);
    }
    add(&s,",\"ms\":");num(&s,now-job.start);
    if(done||now-job.lastsample>=1000){sample();metrics(&s);job.lastsample=now;}
    add(&s,"}\n");stage(c,&s,done?OUTPUT:STREAM);
    if(done)forget();
}
static void route(Client *c){
    const char *req=c->buf;
    if(starts(req,"GET / "))response(c,"200 OK","text/html; charset=utf-8",home,sizeof home);
    else if(starts(req,"GET /lab.css "))response(c,"200 OK","text/css",css,sizeof css);
    else if(starts(req,"GET /lab.js "))response(c,"200 OK","text/javascript",js,sizeof js);
    else if(starts(req,"GET /robot.svg "))response(c,"200 OK","image/svg+xml",svg,sizeof svg);
    else if(starts(req,"GET /status ")){
        sample();Str s;s.n=0;
        add(&s,"{\"online\":true,\"app\":\"s31story\",\"uid\":");num(&s,syscall3(175,0,0,0));
        add(&s,",\"busy\":");add(&s,job.owner?"true":"false");metrics(&s);put(&s,'}');
        json(c,"200 OK",s.data,s.n);
    }else if(starts(req,"POST /generate "))begin(c,(const Byte*)req+c->head,c->amount);
    else if(starts(req,"POST /stop ")){
        if(job.owner)job.stop=1;
        message(c,"200 OK","{\"ok\":true}");
    }else message(c,"404 Not Found","{\"error\":\"Unknown route\"}");
}
static int header(const char *p,const char *key){
    while(*key){
        char ch=*p++;if(ch>='A'&&ch<='Z')ch+='a'-'A';
        if(ch!=*key++)return 0;
    }
    return 1;
}
static int parse(Client *c){
    // No keepalive, chunked request bodies or HTTP pipelining.
    int found=0;
    for(int i=0;i<c->head;i++){
        char *p=c->buf+i;
        if(!*p)return 0;
        if(i==0||p[-1]!='\n')continue;
        if(*p==' '||*p=='\t'||header(p,"transfer-encoding:"))return 0;
        if(!header(p,"content-length:"))continue;
        if(found++)return 0;
        p+=15;while(*p==' '||*p=='\t')p++;
        if(*p<'0'||*p>'9')return 0;
        while(*p>='0'&&*p<='9'){
            c->amount=c->amount*10+(*p++-'0');
            if(c->amount>MAXBODY)return 0;
        }
        if(*p!='\r')return 0;
    }
    return c->head+c->amount<=BUF;
}
static void receive(Client *c){
    int r=syscall3(63,c->fd,(long)(c->buf+c->used),BUF-c->used);
    if(r==-11||r==-4)return;
    if(r<=0){drop(c);return;}
    int start=c->used>3?c->used-3:0;c->used+=r;c->buf[c->used]=0;
    if(!c->head){
        for(int i=start;i+4<=c->used;i++)if(starts(c->buf+i,"\r\n\r\n")){
            c->head=i+4;
            if(!parse(c)){bad(c);return;}
            break;
        }
    }
    if(c->head&&c->used==c->head+c->amount)route(c);
    else if(c->used==BUF||(c->head&&c->used>c->head+c->amount))bad(c);
}
static void transmit(Client *c){
    if(c->sent==c->used&&c->mode==STREAM){
        step(c);
        if(c->sent==c->used)return;
    }
    int first=c->sent<c->used;
    const void *src=first?(const void*)(c->buf+c->sent):(const void*)c->extra;
    int len=first?c->used-c->sent:c->remaining;
    int sent=sys6(206,c->fd,(long)src,len,0x4000,0,0); // sendto MSG_NOSIGNAL
    if(sent==-4||sent==-11)return;
    if(sent<=0){drop(c);return;}
    if(first)c->sent+=sent;
    else{c->remaining-=sent;c->extra+=sent;}
    c->since=ms();
    if(c->sent==c->used&&!c->remaining&&c->mode==OUTPUT)drop(c);
}
typedef struct {int fd;short events,revents;} Poll;
static int serve(int listenfd){
    Poll f[SLOTS+1];
    for(int i=0;i<SLOTS;i++)clients[i].fd=-1;
    for(;;){
        int free=-1,active=0;
        for(int i=0;i<SLOTS;i++){
            Client *c=clients+i;
            if(c->fd<0)free=i;else active++;
            f[i+1]=(Poll){c->fd,c->mode==INPUT?READ:WRITE,0};
        }
        f[0]=(Poll){free<0?-1:listenfd,READ,0};
        long long timeout[2]={1,0};
        long res=sys6(414,(long)f,SLOTS+1,active?(long)timeout:0,0,8,0);
        if(res==-4)continue;
        if(res<0){note("ppoll failed\n");return 1;}
        U now=ms();
        if(f[0].revents&READ){
            int fd=sys6(242,listenfd,0,0,2048,0,0); // accept4 SOCK_NONBLOCK
            if(fd>=0){
                clients[free].fd=fd;clients[free].since=now;
                int one=1;sys6(208,fd,6,1,(long)&one,4,0); // TCP_NODELAY
            }
        }
        for(int i=0;i<SLOTS;i++){
            Client *c=clients+i;short flags=f[i+1].revents;
            if(c->fd<0)continue;
            if(flags&(8|16|32)||now-c->since>8000){drop(c);continue;}
            if(flags&READ)receive(c);
            else if(flags&WRITE)transmit(c);
        }
    }
}
int run(int argc,char **argv){
    int daemon=argc==2&&same(argv[1],"--daemon");
    if(argc!=1&&!daemon){note("Usage: s31story [--daemon]\n");return 2;}
    if(syscall3(175,0,0,0)==0){
        if(syscall3(159,0,0,0)||syscall3(144,61032,0,0)||syscall3(146,61032,0,0)
            ||syscall3(175,0,0,0)!=61032){
            note("Cannot drop root privileges\n");return 1;
        }
    }
    int fd=syscall3(198,2,1|2048,0),one=1;
    if(fd<0){note("Cannot create IPv4 socket\n");return 1;}
    sys6(208,fd,1,2,(long)&one,4,0);
    struct {US family,port;U addr,pad[2];} bindaddr={2,(US)((PORT<<8)|(PORT>>8)),0,{0,0}};
    if(syscall3(200,fd,(long)&bindaddr,sizeof bindaddr)||syscall3(201,fd,8,0)){
        note("Cannot listen on TCP 8081. Check for a running copy.\n");return 1;
    }
    note("Story Lab listening on IPv4 port 8081, UID ");number(syscall3(175,0,0,0));note("\n");
    if(daemon){
        long pid=sys6(220,17,0,0,0,0,0); // clone with SIGCHLD, separate address space
        if(pid<0){note("Unable to fork\n");return 1;}
        if(pid)return 0;
        if(syscall3(157,0,0,0)<0)return 1;
        int null=sys6(56,-100,(long)"/dev/null",2,0,0,0);
        if(null<0)return 1;
        for(int i=0;i<=2;i++)if(i!=null&&syscall3(24,null,i,0)<0)return 1;
        if(null>2)closefd(null);
    }
    sample();return serve(fd);
}
