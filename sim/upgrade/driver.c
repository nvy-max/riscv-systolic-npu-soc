// Compile the original generator and reference in this TU. No baseline edits.
#define main legacy_main
#include "../../tests/npu_bench/main.c"
#undef main
#ifndef N
#error N is required
#endif
#define REG(x) (*(volatile uint32_t *)(0x70000000u+(x)))
#define PUSH(x) (REG(0x108)=(x))
#define POOL ((int32_t *)0x10001000u)
#define A ((int8_t *)(POOL))
#define B ((int8_t *)(POOL+256))
#define C (POOL+512)
#define TMP (POOL+1536)
#define W (N*N/4u)
extern void irq_entry(void);
static unsigned sequence, samples;

static void fail(unsigned reason) {
    MAILBOX[12]=reason;
    MAILBOX[0]=BENCH_FAIL;
    for (;;) __asm__ volatile ("nop");
}

// Called with interrupts masked. A pending level releases the IF interlock
// even if the fence retired before WFI. No MMIO polling loop.
static inline void barrier_irq(void) {
    unsigned token=++sequence;
    PUSH(0xc0000000u|token);
    __asm__ volatile ("wfi\ncsrsi mstatus,8\nnop\nnop\nnop\nnop\ncsrci mstatus,8" ::: "memory");
    if (MAILBOX[9]!=token || MAILBOX[10]!=1 || MAILBOX[11]!=0x80000004u ||
        REG(0x114)!=token || REG(0x110)) fail(1);
}

static inline unsigned ld(unsigned ar,unsigned bc) {
    return (ar*W<<11) | (256+bc*W);
}
static inline void pair(unsigned l0,unsigned l1,unsigned c0,unsigned c1,unsigned ping) {
    PUSH(l0); PUSH(0x40000000u);
    if(ping){
        PUSH(l1|0x20000000u); PUSH(0x80000000u|c0);
        PUSH(0x60000000u); PUSH(0xa0000000u|c1);
    }else{
        PUSH(0x80000000u|c0); PUSH(l1);
        PUSH(0x40000000u); PUSH(0x80000000u|c1);
    }
    barrier_irq();
}

static __attribute__((noinline)) void accelerate(unsigned q,unsigned ping) {
    if(q==1){
        PUSH(ld(0,0)); PUSH(0x40000000u); PUSH(0x80000200u);
        barrier_irq();
        return;
    }
    for(unsigned i=0;i<q;i++) for(unsigned j=0;j<q;j++){
        int32_t *out=C+(i*q+j)*N*N;
        for(unsigned k=0;k<q;k+=2){
            pair(ld(i*q+k,k*q+j),ld(i*q+k+1,(k+1)*q+j),1536,1536+N*N,ping);
            for(unsigned u=0;u<N*N;u++)
                out[u]=(k?out[u]:0)+TMP[u]+TMP[N*N+u];
        }
    }
}

static inline unsigned idx(unsigned r,unsigned c,unsigned q) {
    return (r/N*q+c/N)*N*N+r%N*N+c%N;
}
static __attribute__((noinline)) void scalar(unsigned d) {
    const unsigned q=d/N;
    for(unsigned i=0;i<d;i++) for(unsigned j=0;j<d;j++){
        int32_t sum=0;
        for(unsigned k=0;k<d;k++) sum+=A[idx(i,k,q)]*B[idx(k,j,q)];
        C[idx(i,j,q)]=sum;
    }
}

static void prepare(unsigned d) {
    if(d<N) for(unsigned i=0;i<N*N;i++) { A[i]=0; B[i]=0; }
    for(unsigned i=0;i<d;i++) for(unsigned j=0;j<d;j++){
        A[idx(i,j,d/N)]=d<=8?lhs[i][j]:next_i8();
        B[idx(i,j,d/N)]=d<=8?rhs[i][j]:next_i8();
    }
}

#if N==4
// Original 8-element row stride. Include both gather and scatter in the
// timed call. All input words are four-byte aligned as in the old driver.
static inline __attribute__((always_inline)) void from_legacy(unsigned d,unsigned ping) {
    unsigned q=d/4;
    for(unsigned i=0;i<q;i++) for(unsigned j=0;j<q;j++){
        unsigned off=(i*q+j)*4;
        #pragma GCC unroll 4
        for(unsigned r=0;r<4;r++){
            uint32_t *p=(uint32_t *)POOL;
            p[off+r]=pack_int8x4(&lhs[4*i+r][4*j]);
            p[256+off+r]=pack_int8x4(&rhs[4*i+r][4*j]);
        }
    }
    accelerate(q,ping);
    for(unsigned i=0;i<q;i++) for(unsigned j=0;j<q;j++)
        #pragma GCC unroll 4
        for(unsigned r=0;r<4;r++){
            int32_t *src=C+(i*q+j)*16+r*4;
            #pragma GCC unroll 4
            for(unsigned c=0;c<4;c++) hw_result[4*i+r][4*j+c]=src[c];
        }
}
#endif

static uint32_t hash(unsigned d) {
    uint32_t h=0x811c9dc5;
    for(unsigned u=0;u<d*d;u++) h=(h^(uint32_t)C[u])*16777619u;
    return h;
}
int main(void){
    MAILBOX[0]=0; MAILBOX[1]=0; MAILBOX[9]=0;
    __asm__ volatile ("csrw mtvec,%0\ncsrw mstatus,%1"::"r"(irq_entry),"r"(0x1880u):"memory");
    REG(0x10c)=3; REG(0x100)=1;
    if(REG(0x11c)!=N) fail(2);
    rng_state=0x400f1c2d;
    for(unsigned d=4;d<=32;d*=2){
        for(unsigned case_id=0;case_id<(d<=8?8u:1u);case_id++){
            if(d<=8) fill_inputs(d);
            const unsigned tiles=(d+N-1)/N;
            prepare(d);
            const uint32_t begin=read_cycle();
            if(d<=8) software_matmul(lhs,rhs,sw_result,d);
            else scalar(d);
            const uint32_t sw=read_cycle()-begin;
            uint32_t expected=hash(d);
            for(unsigned mode=0;mode<((N==4 && d<=8)?4u:2u);mode++){
                unsigned ping=mode&1u;
                for(unsigned u=0;u<tiles*tiles*N*N;u++) C[u]=0x5a5a5a5a;
                if(mode>=2){
                    for(unsigned u=0;u<d*d;u++) { A[u]=0; B[u]=0; hw_result[u/d][u%d]=0x55555555; }
                }
                unsigned prev=sequence;
                const uint32_t start=read_cycle();
#if N==4
                if(mode>=2) {
                    if(d==4) from_legacy(4,ping);
                    else from_legacy(8,ping);
                }
                else
#endif
                accelerate(tiles,ping);
                const uint32_t elapsed=read_cycle()-start;
                if(d<=8){
                    for(unsigned i=0;i<d;i++) for(unsigned j=0;j<d;j++)
                        if(C[idx(i,j,tiles)]!=sw_result[i][j] ||
                           (mode>=2 && hw_result[i][j]!=sw_result[i][j])) fail(3);
                }else if(hash(d)!=expected) fail(4);
                MAILBOX[2]=d; MAILBOX[3]=mode; MAILBOX[4]=elapsed; MAILBOX[5]=sw;
                MAILBOX[6]=sequence-prev; MAILBOX[7]=case_id; MAILBOX[8]=hash(d);
                MAILBOX[1]=++samples;
            }
        }
    }
    MAILBOX[0]=BENCH_PASS;
    return 0;
}
