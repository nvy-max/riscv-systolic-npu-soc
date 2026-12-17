#include "engine.h"
#include IMAGE_HEADER

static inline uint32_t cycles(void) {
    uint32_t v;
    __asm__ volatile ("csrr %0, 0xc00" : "=r"(v) : : "memory");
    return v;
}

static void load_model(void) {
    for(unsigned t=0; t<32; ++t)
        for(unsigned w=0; w<16; ++w) POOL[OFF_W1+16*t+w] = weight1[t][w];
    for(unsigned t=0; t<8; ++t)
        for(unsigned w=0; w<16; ++w) POOL[OFF_W2+16*t+w] = weight2[t][w];
}

static void stage_input(unsigned first, unsigned rows) {
    for(unsigned k=0; k<8; ++k) {
        const uint32_t *src = &images[8*(first/8)+k][2*(first%8)];
        uint32_t *dst = POOL+OFF_X+16*k;
        for(unsigned i=0; i<2*rows; ++i) dst[i]=src[i];
#if USE_NPU
        for(unsigned i=2*rows; i<16; ++i) dst[i]=0;
#endif
    }
}

static inline int8_t quant(int32_t v, int32_t mult, unsigned shift, int32_t lo) {
    // Train-time bounds cover the product and offset. RV32 uses arithmetic SRA.
    int32_t q=(v*mult + (1 << (shift-1))) >> shift;
    return q>127 ? 127 : q<lo ? (int8_t)lo : (int8_t)q;
}

static void hidden(unsigned rows) {
    for(unsigned j=0; j<4; ++j) {
        for(unsigned i=0; i<rows*8; ++i) {
            unsigned idx=64*j+i;
            int32_t z=ACC(OFF_Z1)[idx]+bias1[8*j+(i&7)];
            ACC(OFF_Z1)[idx]=z;
            BYTES(OFF_H)[idx]=quant(z,MULT1,SHIFT1,0);
        }
#if USE_NPU
        for(unsigned w=rows*2; w<16; ++w) POOL[OFF_H+j*16+w]=0;
#endif
    }
}

static void classify(unsigned rows) {
    for(unsigned r=0; r<rows; ++r) {
        int32_t best=INT32_MIN, best8=INT32_MIN;
        unsigned pred=0, pred8=0;
        for(unsigned j=0; j<16; ++j) {
            unsigned idx=(j/8)*64+8*r+(j&7);
            int32_t z=ACC(OFF_Z2)[idx]+bias2[j];
            int8_t q=quant(z,MULT2,SHIFT2,-128);
            ACC(OFF_Z2)[idx]=z;
            BYTES(OFF_Q)[idx]=q;
            if(j<10 && z>best) { best=z; pred=j; }
            if(j<10 && q>best8) { best8=q; pred8=j; }
        }
        MAILBOX[16+r]=pred;
        MAILBOX[24+r]=pred8;
    }
}

int main(void) {
    MAILBOX[0]=0; MAILBOX[1]=0; MAILBOX[9]=0;
    MAILBOX[13]=USE_NPU;
    load_model();
    init_engine();
    unsigned seq=0;
    for(unsigned rows=1; rows<=8; rows*=8) {
        for(unsigned first=0; first<PAGE_IMAGES; first+=rows) {
            unsigned irq0=MAILBOX[9];
            uint32_t a=cycles();
            stage_input(first,rows);
            uint32_t b=cycles();
            linear1(rows);
            uint32_t c=cycles();
            hidden(rows);
            uint32_t d=cycles();
            linear2(rows);
            uint32_t e=cycles();
            classify(rows);
            uint32_t f=cycles();
            MAILBOX[2]=rows; MAILBOX[3]=first;
            MAILBOX[4]=b-a; MAILBOX[5]=c-b; MAILBOX[6]=d-c;
            MAILBOX[7]=e-d; MAILBOX[8]=f-e;
            MAILBOX[14]=f-a; MAILBOX[15]=MAILBOX[9]-irq0;
            MAILBOX[1]=++seq;
        }
    }
    MAILBOX[0]=PASS;
    return 0;
}
