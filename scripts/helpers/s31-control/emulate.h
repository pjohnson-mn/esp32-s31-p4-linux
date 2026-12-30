/* Optional regression harness for hosts denying AF_UNIX bind. Fake a listener
   with a socketpair and pass a fresh endpoint for each accept. */
static int pairfd[2],connected;
static int fake_socket(int family,int type,int protocol){
    if(family!=AF_UNIX)return socket(family,type,protocol);
    if(!pairfd[0] && socketpair(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0,pairfd))fatal("socketpair");
    return dup(pairfd[0]);
}
static int fake_connect(int fd){
    if(!connected++){errno=ENOENT;return -1;}
    int p[2];if(socketpair(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0,p))fatal("channel");
    char data[1]={0},aux[CMSG_SPACE(sizeof(int))]={0};
    struct iovec i={data,1};
    struct msghdr m={.msg_iov=&i,.msg_iovlen=1,.msg_control=aux,.msg_controllen=sizeof aux};
    struct cmsghdr *c=CMSG_FIRSTHDR(&m);
    c->cmsg_level=SOL_SOCKET;c->cmsg_type=SCM_RIGHTS;c->cmsg_len=CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(c),p+1,sizeof(int));
    if(sendmsg(pairfd[1],&m,0)<0)fatal("sendmsg");
    if(dup2(p[0],fd)<0)fatal("dup2");
    close(p[0]);close(p[1]);return 0;
}
static int fake_accept(int s){
    char b[1],aux[CMSG_SPACE(sizeof(int))];
    struct iovec i={b,1};
    struct msghdr m={.msg_iov=&i,.msg_iovlen=1,.msg_control=aux,.msg_controllen=sizeof aux};
    if(recvmsg(s,&m,MSG_CMSG_CLOEXEC)<=0||!CMSG_FIRSTHDR(&m)){quit=1;return -1;}
    int fd;memcpy(&fd,CMSG_DATA(CMSG_FIRSTHDR(&m)),sizeof fd);return fd;
}
#define socket fake_socket
#define connect(fd,a,l) fake_connect(fd)
#define bind(fd,a,l) (close(pairfd[1]),(void)addr,0)
#define listen(s,n) 0
#define accept4(fd,a,b,c) fake_accept(fd)
