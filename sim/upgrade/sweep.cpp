// SPDX-License-Identifier: Apache-2.0
// Matched random streams. Two 4x4 tiles per fence, initialized before timing.
#include "bus.h"
int main(int argc, char** argv) {
    Verilated::commandArgs(argc,argv);
    std::cout << "limit,seed,mode,cycles,mac_cycles,overlap,beats\n";
    for (unsigned limit=0;limit<=8;limit++) {
        for(unsigned seed=0x4100;seed<0x4140;seed++) {
            for(bool ping:{false,true}) {
                Bus bus(seed,-1);
                bus.max_gap=limit;
                bus.mem.fill(0x01010101);
                bus.write(0x10c,3);
                bus.write(0x100,1);
                int begin=bus.cycles;
                bus.push(0x10); bus.push(0x40000000);
                if(ping) {
                    bus.push(0x20040090); bus.push(0x80000040);
                    bus.push(0x60000000); bus.push(0xa00000c0);
                } else {
                    bus.push(0x80000040); bus.push(0x00040090);
                    bus.push(0x40000000); bus.push(0x800000c0);
                }
                bus.push(0xc0000001);
                bus.waitirq();
                int elapsed=bus.cycles-begin;
                check(bus.read(0x110)==1 && bus.read(0x114)==1,"bad fence");
                for(int off:{64,192}) for(int i=0;i<16;i++)
                    check(bus.mem[off+i]==4,"unexpected result");
                check(bus.mac==20 && bus.beats==48 && (bus.overlap>0)==ping,"activity");
                std::cout << limit << ',' << seed << ',' << (ping?"ping":"single") << ','
                          << elapsed << ',' << bus.mac << ',' << bus.overlap << ','
                          << bus.beats << '\n';
            }
        }
    }
    return 0;
}
