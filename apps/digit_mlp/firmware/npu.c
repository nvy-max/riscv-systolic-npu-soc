#include "engine.h"
#define REG(x) (*(volatile uint32_t *)(0x70000000u+(x)))
#define PUSH(x) (REG(0x108)=(x))
extern void irq_entry(void);
static unsigned token;

static void fail(unsigned why) {
    MAILBOX[12]=why;
    MAILBOX[0]=FAIL;
    for(;;) __asm__ volatile ("nop");
}

void init_engine(void) {
    __asm__ volatile ("csrw mtvec,%0\ncsrw mstatus,%1"::"r"(irq_entry),"r"(0x1880u):"memory");
    REG(0x10c)=3;
    REG(0x100)=1;
    if(REG(0x11c)!=8) fail(1);
}

static inline void issue_pair(const uint32_t *commands) {
    unsigned t=++token;
    __asm__ volatile ("" ::: "memory");
    for(unsigned i=0; i<6; ++i) PUSH(commands[i]);
    PUSH(0xc0000000u|t);
    __asm__ volatile ("wfi\ncsrsi mstatus,8\nnop\nnop\nnop\nnop\ncsrci mstatus,8" ::: "memory");
    if(MAILBOX[9]!=t || MAILBOX[10]!=1 || MAILBOX[11]!=0x80000004u ||
       REG(0x114)!=t || REG(0x110)) fail(2);
}

static void gemm(unsigned rows, const uint32_t plan[][6], int32_t *dst,
                 unsigned ct, unsigned pairs) {
    const int32_t *p=ACC(OFF_C0), *q=ACC(OFF_C1);
    for(unsigned j=0; j<ct; ++j, dst+=64) {
        for(unsigned k=0; k<pairs; ++k) {
            issue_pair(*plan++);
            // Only reduce real rows. The DMA always stores a full 8x8 tile.
            for(unsigned r=0; r<rows; ++r) {
                #pragma GCC unroll 8
                for(unsigned c=0; c<8; ++c) {
                    unsigned i=r*8+c;
                    dst[i]=(k ? dst[i] : 0) + p[i] + q[i];
                }
            }
        }
    }
}

void linear1(unsigned rows) { gemm(rows,plan1,ACC(OFF_Z1),4,4); }
void linear2(unsigned rows) { gemm(rows,plan2,ACC(OFF_Z2),2,2); }
