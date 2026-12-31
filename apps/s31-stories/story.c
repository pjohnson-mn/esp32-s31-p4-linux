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
static int decimal(const char *s,U *out){
    U x=0;
    if(!*s)return 0;
    for(;*s;s++){
        if(*s<'0'||*s>'9'||x>429496729u||(x==429496729u&&*s>'5'))return 0;
        x=x*10+*s-'0';
    }
    *out=x;return 1;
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
static int choose(U *seed){
    int best=0;
    for(int i=1;i<V;i++)if(logits[i]>logits[best])best=i;
    if(!*seed)return best;
    int ids[12],n=0;
    for(int i=0;i<V;i++){
        int j=n;
        while(j && logits[i]>logits[ids[j-1]]){
            if(j<12)ids[j]=ids[j-1];
            j--;
        }
        if(j<12){ids[j]=i;if(n<12)n++;}
    }
    float sum=0;
    for(int j=0;j<n;j++){
        sum+=ex((logits[ids[j]]-logits[best])/.8f);
        prob[j]=sum;
    }
    U v=*seed; v^=v<<13;v^=v>>17;v^=v<<5;*seed=v;
    float pick=(v>>8)*(1.f/16777216)*sum;
    for(int j=0;j<n;j++)if(pick<prob[j])return ids[j];
    return best;
}
static void print_token(int t,int first){
    if(t<259){
        char ch=(char)(t-3);
        if((ch>=32 && ch<=126)||ch=='\n')write_all(1,&ch,1);
        return;
    }
    const char *s=(const char*)pieces[t];
    if(first && *s==' ')s++;
    write_all(1,s,length(s));
}
int run(int argc,char **argv){
    if(syscall3(175,0,0,0)==0){
        if(syscall3(159,0,0,0)||syscall3(144,61031,0,0)||syscall3(146,61031,0,0)
            ||syscall3(175,0,0,0)!=61031){
            note("Unable to drop root privileges\n");return 1;
        }
    }
    U limit=40,seed=0;
    const char *prompt=argc>1?argv[1]:"Once upon a time";
    int ids[MAX_PROMPT+2],n;
    if(argc>4 || (argc>2&&!decimal(argv[2],&limit))||!limit||limit>256||
       (argc>3&&!decimal(argv[3],&seed))||length(prompt)>MAX_PROMPT || !(n=encode(ids,prompt))){
        note("Usage: s31stories [printable ASCII prompt <=160 chars] [1..256 new tokens] [seed, 0=greedy]\n");return 2;
    }
    note("TinyStories 260K | RV32 | uid=");number((U)syscall3(175,0,0,0));
    note(" | prompt_tokens=");number(n);note(" | seed=");number(seed);note("\n");
    write_all(1,prompt,length(prompt));
    U start=ms(),first=start,count=0;
    int token=1;
    for(int i=0;i<n-1;i++)forward(ids[i],i,0);
    token=ids[n-1];
    for(U j=0;j<limit;j++){
        forward(token,n-1+j,1);
        token=choose(&seed);
        if(token<3)break;
        if(!count)first=ms();
        print_token(token,n==1&&!count);count++;
    }
    U end=ms();
    write_all(1,"\n",1);
    note("generated="); number(count); note(" elapsed_ms="); number(end-start);
    if(count){note(" first_ms=");number(first-start);}
    if(count>1 && end!=first){
        U hz=(count-1)*100000/(end-first);
        note(" decode_tok_s=");number(hz/100);note(".");
        if(hz%100<10)note("0");
        number(hz%100);
    }
    note("\n");
    return 0;
}
