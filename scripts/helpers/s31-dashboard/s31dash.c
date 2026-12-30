#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>
#include "metrics.h"

#ifndef PAGE_FILE
#define PAGE_FILE "/mnt/www/s31.html.gz"
#endif
#define PORT 8080
#define SLOTS 4
static unsigned char page[32768];
static size_t page_len;
static const char *ip;
static char host[48];
static struct pollfd pf[SLOTS+1];
static struct { char text[3073]; size_t n; long long deadline; } req[SLOTS+1];

static void die(const char *what) { perror(what); exit(1); }
static void load_page(void)
{
    int fd=open(PAGE_FILE,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0) die(PAGE_FILE);
    struct stat st;
    if(fstat(fd,&st)<0) die("stat page");
    if(!S_ISREG(st.st_mode)||st.st_size<18 || st.st_size>(off_t)sizeof page) {
        fprintf(stderr,"Invalid page size or type\n"); exit(1);
    }
    while(page_len<(size_t)st.st_size) {
        ssize_t n=read(fd,page+page_len,(size_t)st.st_size-page_len);
        if(n<=0) die("read page");
        page_len+=(size_t)n;
    }
    close(fd);
    if(page[0]!=0x1f || page[1]!=0x8b) { fputs("Expected gzip page\n",stderr); exit(1); }
}
static int send_all(int fd,const void *data,size_t n)
{
    const char *s=data;
    long long end=millis()+1800;
    while(n) {
        ssize_t k=send(fd,s,n,MSG_DONTWAIT|MSG_NOSIGNAL);
        if(k>0) { n-=(size_t)k; s+=k; continue; }
        int timeout=(int)(end-millis());
        if(k<0 && (errno==EAGAIN || errno==EINTR) && timeout>0) {
            struct pollfd out={.fd=fd,.events=POLLOUT};
            if(poll(&out,1,timeout)>0) continue;
        }
        return -1;
    }
    return 0;
}
static void reply(int fd,const char *status,const char *type,const void *data,size_t n,int head)
{
    char h[768];
    int len=snprintf(h,sizeof h,"HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
        "Connection: close\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
        "Referrer-Policy: no-referrer\r\nCross-Origin-Resource-Policy: same-origin\r\n"
        "Content-Security-Policy: default-src 'none'; script-src 'unsafe-inline'; "
        "style-src 'unsafe-inline'; connect-src 'self'; img-src data:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'\r\n%s\r\n",
        status,type,n,data==page?"Content-Encoding: gzip\r\n":"");
    if(len>0 && (size_t)len<sizeof h && !send_all(fd,h,(size_t)len) && !head)
        (void)send_all(fd,data,n);
}
static void error_reply(int fd,const char *status)
{
    reply(fd,status,"text/plain",status,strlen(status),0);
}
static void handle(int fd,char *s)
{
    char method[8],path[64],ver[12],tail;
    char *end=strstr(s,"\r\n");
    if(!end) {error_reply(fd,"400 Bad Request");return;}
    *end=0;
    if(sscanf(s,"%7s %63s %11s %c",method,path,ver,&tail)!=3 ||
       (strcmp(ver,"HTTP/1.1") && strcmp(ver,"HTTP/1.0"))) {
        error_reply(fd,"400 Bad Request"); return;
    }
    int seen=0;
    for(char *p=end+2; (end=strstr(p,"\r\n")) && end!=p; p=end+2) {
        *end=0;
        if(!strncasecmp(p,"Host:",5)) {
            p+=5;
            while(*p==' '||*p=='\t') p++;
            if(strcmp(p,host) || seen++) {error_reply(fd,"403 Forbidden");return;}
        }
    }
    if(!seen) {error_reply(fd,"400 Bad Request");return;}
    int head=!strcmp(method,"HEAD");
    if(!head && strcmp(method,"GET")) {error_reply(fd,"405 Method Not Allowed");return;}
    if(!strcmp(path,"/") || !strcmp(path,"/index.html"))
        reply(fd,"200 OK","text/html; charset=utf-8",page,page_len,head);
    else if(!strcmp(path,"/health"))
        reply(fd,"200 OK","text/plain","ok\n",3,head);
    else if(!strcmp(path,"/api/status")) {
        sample(ip);
        if(used) reply(fd,"200 OK","application/json",json,used,head);
        else error_reply(fd,"503 Service Unavailable");
    } else error_reply(fd,"404 Not Found");
}
static void finish(int i)
{
    close(pf[i].fd); pf[i].fd=-1;
}
static _Noreturn void serve(int listener,struct in_addr allowed)
{
    pf[0]=(struct pollfd){listener,POLLIN,0};
    for(int i=1;i<=SLOTS;i++) pf[i].fd=-1;
    for(;;) {
        int timeout=-1;
        for(int i=1;i<=SLOTS;i++) if(pf[i].fd>=0) timeout=500;
        if(poll(pf,SLOTS+1,timeout)<0) {
            if(errno==EINTR) continue;
            die("poll");
        }
        for(int i=1;i<=SLOTS;i++) {
            int fd=pf[i].fd;
            if(fd<0) continue;
            if(millis()>=req[i].deadline) { finish(i); continue; }
            if(!pf[i].revents) continue;
            char *b=req[i].text;
            size_t off=req[i].n;
            ssize_t n=recv(fd,b+off,sizeof req[i].text-1-off,MSG_DONTWAIT);
            if(n<0 && (errno==EINTR||errno==EAGAIN)) continue;
            if(n<=0 || memchr(b+off,0,(size_t)n)) {finish(i);continue;}
            req[i].n+=(size_t)n; b[req[i].n]=0;
            if(strstr(b,"\r\n\r\n")) handle(fd,b);
            else if(req[i].n==sizeof req[i].text-1) error_reply(fd,"431 Request Header Fields Too Large");
            else continue;
            finish(i);
        }
        if(pf[0].revents&POLLIN) {
            struct sockaddr_in peer;
            socklen_t sz=sizeof peer;
            int fd=accept(listener,(struct sockaddr*)&peer,&sz);
            if(fd<0) continue;
            if(peer.sin_addr.s_addr!=allowed.s_addr) {close(fd);continue;}
            int i=1;
            while(i<=SLOTS && pf[i].fd>=0) ++i;
            if(i>SLOTS) {close(fd);continue;}
            pf[i]=(struct pollfd){fd,POLLIN,0};
            req[i].n=0; req[i].deadline=millis()+4000;
        }
    }
}
int main(int argc,char **argv)
{
    if(argc!=1 && argc!=3 && !(argc==4 && !strcmp(argv[3],"--daemon"))) {
        fputs("Usage: s31dash [board_ipv4 viewer_ipv4 [--daemon]]\n",stderr); return 2;
    }
    ip=argc>=3?argv[1]:"127.0.0.1";
    const char *viewer=argc>=3?argv[2]:ip;
    struct sockaddr_in local={.sin_family=AF_INET,.sin_port=htons(PORT)};
    struct in_addr allowed;
    if(inet_pton(AF_INET,ip,&local.sin_addr)!=1 || inet_pton(AF_INET,viewer,&allowed)!=1 ||
       !local.sin_addr.s_addr || !allowed.s_addr) {
        fputs("Supply two explicit IPv4 addresses\n",stderr);return 2;
    }
    snprintf(host,sizeof host,"%s:%d",ip,PORT);
    load_page();
    init_metrics();
    if(chdir("/")<0) die("chdir");
    if(geteuid()==0 && (setgroups(0,NULL) || setgid(65534) || setuid(65534)))
        die("drop privileges");
    int fd=socket(AF_INET,SOCK_STREAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0),one=1;
    if(fd<0) die("socket");
    if(setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&one,sizeof one)) die("reuseaddr");
    if(bind(fd,(struct sockaddr*)&local,sizeof local)) die("bind");
    if(listen(fd,SLOTS)) die("listen");
    sample(ip);
    printf("S31 dashboard at http://%s/ for %s only (uid %ld)\n",host,viewer,(long)geteuid());
    fflush(stdout);
    if(argc==4) {
        int null=open("/dev/null",O_RDWR);
        if(null<0) die("open /dev/null");
        signal(SIGHUP,SIG_IGN);
        pid_t child=fork();
        if(child<0) die("fork");
        if(child) {printf("PID %ld\n",(long)child);return 0;}
        if(setsid()<0) _exit(1);
        for(int i=0;i<3;i++) if(dup2(null,i)<0) _exit(1);
        if(null>2) close(null);
    }
    serve(fd,allowed);
}
