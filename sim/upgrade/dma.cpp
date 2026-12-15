#include "bus.h"
#include <cstdlib>

int main(int argc,char** argv){
    Verilated::commandArgs(argc,argv);
    const int n=std::atoi(argv[1]);
    for(int delay:{0,-1,8}){
        Bus b(614,delay);
        b.mem.fill(0x01010101);
        b.write(0x10c,3);
        for(uint32_t v:{0x10u,0x40000000u,0x20040090u,0x80000040u,0x60000000u,0xa00000c0u,0xc0000011u}) b.push(v);
        b.write(0x100,1);
        b.waitirq();
        check(b.read(0x110)==1 && b.read(0x114)==17 && b.read(0x104)==0,"fence");
        for(int base:{64,192}) for(int i=0;i<n*n;i++) check(b.mem[base+i]==unsigned(n),"result");
        check(b.mac==2*(3*n-2) && b.overlap>0 && b.beats==3*n*n,"timing");
        if(delay==0) check(b.prefetch>0,"no actual prefetch");
        b.write(0x110,1); check(!b.t.irq_o,"W1C");
        // Both the first read and the final write straddle the page.
        b.push((1023u<<11)|16); b.push(0x40000000); b.push(0x800003ff); b.push(0xc0000012);
        b.waitirq();
        check(b.read(0x114)==18 && b.ar==7 && b.aw==3*n*n/16+1,"split");
        for(int i=0;i<n*n;i++) check(b.mem[1023+i]==unsigned(n),"page data");
        std::cout<<"DMA_PASS N="<<n<<" gap="<<delay<<" beats="<<b.beats<<" early_w="<<b.before_aw<<" overlap="<<b.overlap<<"\n";
    }
    for(int f=1;f<=6;f++){
        Bus b; b.write(0x10c,2);
        if(f==1){ for(int i=0;i<9;i++) b.push(0xc0000000); }
        if(f==2) b.push(0x40000000);
        if(f==3) b.push(2047);
        if(f>=4){
            b.fault=f;
            b.push(0); b.push(0x40000000); b.push(0x80000010); b.push(0xc0000001);
            b.write(0x100,1);
        }
        b.waitirq();
        check(b.read(0x118)==unsigned(f) && !b.read(0x114),"wrong error or ghost completion");
        b.write(0x100,2);
        check(!b.t.irq_o && !b.read(0x104),"recovery");
    }
    std::cout<<"FAULT_PASS N="<<n<<" cases=6\n";
}
