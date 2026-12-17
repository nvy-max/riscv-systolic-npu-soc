#include "engine.h"

void init_engine(void) {}

// Reuse each activation across eight output columns. The final two real
// columns have a separate tail so the CPU doesn't pay for six padded MACs.
static inline __attribute__((always_inline)) void gemm(
        unsigned rows, const int8_t *x, const int8_t *w, int32_t *z,
        unsigned kt, unsigned outputs) {
    for(unsigned j=0; j<outputs; j+=8) {
        for(unsigned r=0; r<rows; ++r) {
            int32_t sum[8]={0};
            const int8_t *b=w+(j/8)*kt*64;
            for(unsigned k=0; k<kt; ++k) {
                const int8_t *a=x+k*64+8*r;
                for(unsigned u=0; u<8; ++u,b+=8) {
                    int32_t lhs=a[u];
                    sum[0]+=lhs*b[0]; sum[1]+=lhs*b[1];
                    if(j+8<=outputs) {
                        sum[2]+=lhs*b[2]; sum[3]+=lhs*b[3];
                        sum[4]+=lhs*b[4]; sum[5]+=lhs*b[5];
                        sum[6]+=lhs*b[6]; sum[7]+=lhs*b[7];
                    }
                }
            }
            for(unsigned i=0; i<8; ++i) z[j*8+r*8+i]=sum[i];
        }
    }
}

void linear1(unsigned rows) {
    gemm(rows,BYTES(OFF_X),BYTES(OFF_W1),ACC(OFF_Z1),8,32);
}
void linear2(unsigned rows) {
    gemm(rows,BYTES(OFF_H),BYTES(OFF_W2),ACC(OFF_Z2),4,10);
}
