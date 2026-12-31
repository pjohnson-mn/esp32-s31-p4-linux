// TinyStories 260K for RV32 Linux. Fixed model dimensions, no libc or heap.
// Based on the checkpoint format and algorithm in Andrej Karpathy's llama2.c (MIT).
#include "tables.h"
typedef unsigned int U;
typedef unsigned char Byte;
enum {D=64, H=172, L=5, K=32, V=512, N=512, MAX_PROMPT=160};
typedef struct {
    int config[7];
    float emb[V][D], norm_a[L][D], q[L][D*D], k[L][K*D], v[L][K*D], o[L][D*D];
    float norm_f[L][D], up[L][D*H], down[L][H*D], gate[L][D*H], final[D], unused[4096];
} Model;
_Static_assert(sizeof(Model)==1056540,"wrong checkpoint layout");
extern const Model m;
asm(".pushsection .rodata\n.balign 16\n.global m\nm:\n.incbin \"stories260K.bin\"\n.popsection");
asm(".global _start\n_start:\n lw a0,0(sp)\n addi a1,sp,4\n call run\n li a7,93\n ecall\n");
static long syscall3(long n,long a,long b,long c){
    register long id asm("a7")=n, x asm("a0")=a, y asm("a1")=b, z asm("a2")=c;
    asm volatile("ecall":"+r"(x):"r"(id),"r"(y),"r"(z):"memory");
    return x;
}
static void write_all(int fd,const char *p,int len){
    while(len){
        long r=syscall3(64,fd,(long)p,len);
        if(r==-4) continue;
        if(r<=0){ syscall3(93,1,0,0); return; }
        p+=r; len-=r;
    }
}
static int length(const char *s){int n=0; while(s[n])n++; return n;}
static void note(const char *s){write_all(2,s,length(s));}
static void number(U x){
    char b[12]; int i=12;
    do{b[--i]='0'+x%10; x/=10;}while(x);
    write_all(2,b+i,12-i);
}
static U ms(void){
    long long t[2];
    if(syscall3(403,1,(long)t,0)){note("No monotonic clock\n");syscall3(93,1,0,0);}
    return (U)t[0]*1000+(U)t[1]/1000000;
}
static float root(float a){
    float y;asm("fsqrt.s %0,%1":"=f"(y):"f"(a));return y;
}
// Range reduction to +/- ln(2)/2 followed by a degree-seven polynomial.
static float ex(float x){
    if(x < -87.f)return 0;
    if(x > 87.f)x=87.f;
    int n=(int)(x*1.44269504f+(x>=0?.5f:-.5f));
    float r=(x-n*.693145751953125f)-n*1.42860677e-6f;
    union {U i;float f;} scale={(U)(n+127)<<23};
    float p=1.f/5040;
    p=1.f/720+r*p; p=1.f/120+r*p; p=1.f/24+r*p;
    p=1.f/6+r*p; p=.5f+r*p; p=1+r*p;
    return scale.f*(1+r*p);
}
static float keys[L][N][K], values[L][N][K], logits[V], prob[N];
static void norm(float *y,const float *x,const float *w){
    float sum=0;
    for(int i=0;i<D;i++)sum+=x[i]*x[i];
    float inv=1/root(sum/D+1e-5f);
    for(int i=0;i<D;i++)y[i]=w[i]*(inv*x[i]);
}
static void mul(float *restrict out,const float *w,const float *in,int rows,int cols){
    for(int i=0;i<rows;i++){
        float v=0;
        for(int j=0;j<cols;j++)v+=w[j]*in[j];
        out[i]=v;w+=cols;
    }
}
static void rotate(float *vec,int size,int pos){
    for(int i=0;i<size;i+=2){
        const float *pair=rotation[pos][(i/2)%4];
        float a=vec[i],b=vec[i+1];
        vec[i]=a*pair[0]-b*pair[1];
        vec[i+1]=a*pair[1]+b*pair[0];
    }
}
static void forward(int token,int pos,int predict){
    float x[D],y[D],q[D],z[D],f[H],g[H];
    for(int i=0;i<D;i++)x[i]=m.emb[token][i];
    for(int l=0;l<L;l++){
        norm(y,x,m.norm_a[l]);
        mul(q,m.q[l],y,D,D);
        mul(keys[l][pos],m.k[l],y,K,D);
        mul(values[l][pos],m.v[l],y,K,D);
        rotate(q,D,pos); rotate(keys[l][pos],K,pos);
        for(int h=0;h<8;h++){
            int off=(h/2)*8;
            float top=-1e30f,sum=0;
            for(int t=0;t<=pos;t++){
                float s=0;
                for(int j=0;j<8;j++)s+=q[h*8+j]*keys[l][t][off+j];
                prob[t]=s/root(8);
                if(prob[t]>top)top=prob[t];
            }
            for(int t=0;t<=pos;t++){prob[t]=ex(prob[t]-top);sum+=prob[t];}
            for(int j=0;j<8;j++)y[h*8+j]=0;
            for(int t=0;t<=pos;t++){
                float p=prob[t]/sum;
                for(int j=0;j<8;j++)y[h*8+j]+=p*values[l][t][off+j];
            }
        }
        mul(z,m.o[l],y,D,D);
        for(int i=0;i<D;i++)x[i]+=z[i];
        norm(y,x,m.norm_f[l]);
        mul(f,m.up[l],y,H,D); mul(g,m.gate[l],y,H,D);
        for(int i=0;i<H;i++)f[i]=(f[i]*(1/(1+ex(-f[i]))))*g[i];
        mul(y,m.down[l],f,D,H);
        for(int i=0;i<D;i++)x[i]+=y[i];
    }
    if(predict){
        norm(y,x,m.final);
        for(int t=0;t<V;t++)mul(logits+t,m.emb[t],y,1,D);
    }
}
// Token scores in tok512 decrease in order after the byte fallback entries.
static int lookup(const Byte *a,const Byte *b){
    for(int id=259;id<V;id++){
        const Byte *s=pieces[id],*p=a,*r=b;
        while(*p && *s==*p){s++;p++;}
        if(*p)continue;
        while(*r && *s==*r){s++;r++;}
        if(!*s && !*r)return id;
    }
    return V;
}
static int encode(int *ids,const char *s){
    int n=1;ids[0]=1;
    if(*s)ids[n++]=lookup((const Byte*)" ",(const Byte*)"");
    for(;*s;s++){
        if(*s<32||*s>126)return 0;
        Byte c[2]={(Byte)*s,0};
        int id=lookup(c,(const Byte*)"");
        ids[n++]=id==V?c[0]+3:id;
    }
    for(;;){
        int best=V,at=0;
        for(int i=1;i<n-1;i++){
            int id=lookup(pieces[ids[i]],pieces[ids[i+1]]);
            if(id<best){best=id;at=i;}
        }
        if(best==V)return n;
        ids[at]=best;
        for(int i=at+1;i<n-1;i++)ids[i]=ids[i+1];
        n--;
    }
}
static int choose(U *seed,int k,float temp){
    int best=0;
    for(int i=1;i<V;i++)if(logits[i]>logits[best])best=i;
    if(!*seed)return best;
    int ids[64],n=0;
    for(int i=0;i<V;i++){
        int j=n;
        while(j && logits[i]>logits[ids[j-1]]){
            if(j<k)ids[j]=ids[j-1];
            j--;
        }
        if(j<k){ids[j]=i;if(n<k)n++;}
    }
    float sum=0;
    for(int j=0;j<n;j++){
        sum+=ex((logits[ids[j]]-logits[best])/temp);
        prob[j]=sum;
    }
    U v=*seed; v^=v<<13;v^=v>>17;v^=v<<5;*seed=v;
    float pick=(v>>8)*(1.f/16777216)*sum;
    for(int j=0;j<n;j++)if(pick<prob[j])return ids[j];
    return best;
}
// Framed stdin over ssh -T. A late stop byte is ignored between requests.
// G, prompt length, max tokens (minus one), temperature in hundredths,
// top-k, seed (4 little-endian bytes), then the printable ASCII prompt.
static int read_all(Byte *p,int n){
    while(n){
        long got=syscall3(63,0,(long)p,n);
        if(got==-4)continue;
        if(got<=0)return 0;
        p+=got;n-=got;
    }
    return 1;
}
static int stopped(void){
    // Nonblocking check of the SSH input pipe. Only a stop may arrive mid-job.
    int pending=0;
    if(syscall3(29,0,0x541b,(long)&pending)<0 || !pending)return 0;
    Byte cmd;
    if(!read_all(&cmd,1)||cmd!='!')syscall3(93,1,0,0);
    return 1;
}
static void event(char type,U a,U b,const Byte *bytes,int n){
    // 10-byte header followed by n bytes. One write per token.
    Byte frame[18];
    frame[0]=type;frame[1]=(Byte)n;
    for(int i=0;i<4;i++){
        frame[i+2]=(Byte)(a>>(i*8));frame[i+6]=(Byte)(b>>(i*8));
    }
    for(int i=0;i<n;i++)frame[10+i]=bytes[i];
    write_all(1,(char*)frame,10+n);
}
static void token_event(int token,int first,U count,U elapsed){
    Byte ch;
    const Byte *s;
    int n;
    if(token<259){
        ch=token-3;s=&ch;n=(ch>=32&&ch<=126)||ch=='\n';
    }else{
        s=pieces[token];
        if(first && *s==' ')s++;
        n=length((const char*)s);
    }
    event('T',count,elapsed,s,n);
}
static void clear_bytes(void *mem,U size){
    volatile Byte *p=mem;
    while(size--)*p++=0;
}
static int generate(void){
    Byte params[8]; char prompt[MAX_PROMPT+1];int ids[MAX_PROMPT+2];
    if(!read_all(params,8))return 0;
    int len=params[0],limit=params[1]+1,temp=params[2],k=params[3];
    U seed=0;
    for(int i=0;i<4;i++)seed|=(U)params[i+4]<<(i*8);
    if(len>MAX_PROMPT || temp<5 || temp>200 || !k || k>64 ||
       !read_all((Byte*)prompt,len))return 0;
    prompt[len]=0;
    int n=encode(ids,prompt);
    if(!n||length(prompt)!=len||n+limit>N)return 0;
    event('B',n,seed,0,0);
    U start=ms(),count=0;
    int token=ids[n-1];char reason='L';
    for(int i=0;i<n-1;i++){
        if(stopped()){reason='S';goto finish;}
        forward(ids[i],i,0);
        if((i+1)%4==0)event('P',i+1,ms()-start,0,0);
    }
    for(int i=0;i<limit;i++){
        if(stopped()){reason='S';break;}
        forward(token,n-1+i,1);
        token=choose(&seed,k,temp/100.f);
        if(token<3){reason='E';break;}
        count++;
        token_event(token,n==1&&count==1,count,ms()-start);
    }
finish:;
    U elapsed=ms()-start;
    clear_bytes(keys,sizeof keys);clear_bytes(values,sizeof values);
    clear_bytes(logits,sizeof logits);clear_bytes(prob,sizeof prob);
    clear_bytes(prompt,sizeof prompt);clear_bytes(ids,sizeof ids);
    event(reason,count,elapsed,0,0);
    return 1;
}
int run(void){
    if(syscall3(175,0,0,0)==0){
        if(syscall3(159,0,0,0)||syscall3(144,61031,0,0)||syscall3(146,61031,0,0)
            ||syscall3(175,0,0,0)!=61031){
            note("Unable to drop root privileges\n");return 1;
        }
    }
    note("Story Lab ready, UID ");number((U)syscall3(175,0,0,0));note("\n");
    event('H',(U)syscall3(175,0,0,0),1,0,0);
    Byte cmd;
    while(read_all(&cmd,1)){
        if(cmd=='!')continue;
        if(cmd!='G'||!generate()){note("Invalid request\n");return 2;}
    }
    return 0;
}
