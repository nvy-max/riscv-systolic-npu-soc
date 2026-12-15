#include "Vnpu_tiles.h"
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <random>
#include <vector>
#include <stdexcept>

int main(int argc, char** argv) {
    Verilated::commandArgs(argc,argv);
    Vnpu_tiles t;
    const int n=std::atoi(argv[1]), d=16, q=d/n, count=q*q*q;
    using Vec=std::vector<int>;
    Vec a(d*d),b(d*d),sum(d*d);
    std::mt19937 gen(0x51a70);
    for (auto *m:{&a,&b}) for(auto &x:*m) x=int(gen()%256)-128;
    int overlap=0, active=0;
    auto tick=[&](){
        t.clk=0; t.eval();
        active+=t.active; overlap+=t.active && t.ab_we;
        t.clk=1; t.eval(); t.clk=0; t.eval();
    };
    t.rst=0; t.start=0; t.ab_we=0; tick(); t.rst=1;
    for(int z=0;z<=count;z++){
        if(z){
            t.bank=(z-1)%2; t.start=1; tick(); t.start=0;
        }
        if(z<count){
            t.sp_bank=z%2;
            if(t.busy && t.bank==t.sp_bank) throw std::runtime_error("bank collision");
            t.ab_we=1;
            for(int s=0;s<2;s++) for(int w=0;w<n*n/4;w++){
                t.ab_sel=s; t.ab_idx=w; t.ab_word=0;
                for(int k=0;k<4;k++){
                    int r=(4*w+k)/n,c=(4*w+k)%n;
                    int v=s? b[(z%q*n+r)*d+z/q%q*n+c] : a[(z/q/q*n+r)*d+z%q*n+c];
                    t.ab_word |= uint32_t(v & 255)<<(8*k);
                }
                tick();
            }
            t.ab_we=0;
        }
        for(int lim=0;t.busy;lim++){
            if(lim>3*n) throw std::runtime_error("timeout");
            tick();
        }
        if(z){
            t.sp_bank=(z-1)%2;
            for(int k=0;k<n*n;k++){
                t.c_idx=k; t.eval();
                int row=(z-1)/q/q*n+k/n,col=(z-1)/q%q*n+k%n;
                int expected=0;
                for(int j=(z-1)%q*n;j<(z-1)%q*n+n;j++) expected+=a[row*d+j]*b[j*d+col];
                if(t.c_word!=uint32_t(expected)) throw std::runtime_error("partial result mismatch");
                sum[row*d+col]+=int32_t(t.c_word);
            }
        }
    }
    for(int i=0;i<d*d;i++){
        int ref=0;
        for(int k=0;k<d;k++) ref+=a[i/d*d+k]*b[k*d+i%d];
        if(sum[i]!=ref) throw std::runtime_error("GEMM mismatch");
    }
    if(active!=count*(3*n-2) || !overlap) throw std::runtime_error("timing");
    std::cout<<"CORE_PASS N="<<n<<" GEMM=16 tiles="<<count<<" active="<<active<<" overlap="<<overlap<<"\n";
}
