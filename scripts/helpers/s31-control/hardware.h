/* Fixed inventory script compiled into the executable. No client-supplied arguments. */
static size_t hardware(void){
    static const char script[]=
#include "inventory.inc"
    ;
    int p[2];
    if(pipe2(p,O_CLOEXEC))return 0;
    pid_t pid=fork();
    if(pid==0){
        if(dup2(p[1],1)<0)_exit(126);
        close(p[0]);close(p[1]);
        char *args[]={"sh","-c",(char *)script,NULL};
        char *env[]={"PATH=/usr/bin:/bin:/usr/sbin:/sbin","LC_ALL=C",NULL};
        if(chdir("/"))_exit(126);
        execve("/bin/sh",args,env);_exit(127);
    }
    close(p[1]);
    if(pid<0){close(p[0]);return 0;}
    size_t n=0;
    while(n<MAXFILE){
        ssize_t k=read(p[0],out+n,MAXFILE-n);
        if(k<=0)break;
        n+=k;
    }
    close(p[0]);
    while(waitpid(pid,NULL,0)<0&&errno==EINTR){}
    return n;
}
