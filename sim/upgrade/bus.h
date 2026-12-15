#pragma once
#include "Vnpu_top.h"
#include <array>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <random>
#include <vector>
#include <functional>

inline void check(bool ok,const char* msg) { if(!ok) throw std::runtime_error(msg); }
struct Bus {
    Vnpu_top t;
    static constexpr uint32_t base=0x10001000;
    std::array<uint32_t,2048> mem{};
    std::mt19937 rng;
    int delay, cycles=0, mac=0, busy=0, overlap=0, prefetch=0, beats=0;
    int ar=0, aw=0, before_aw=0, r_stalls=0, b_stalls=0;
    int ra=-1,wa=-1,rem=0,wlen=0;
    int adr_delay=-1, write_delay=-1, rd_delay=0, wr_delay=-1, resp_delay=-1;
    int fault=0;
    bool wlast=false;
    std::vector<uint32_t> words;
    std::function<void(int,uint32_t)> on_write;
    unsigned gap_mask=0;
    std::array<uint64_t,3> payload{};
    std::array<int,3> stalls{};
    std::array<bool,3> held{};
    explicit Bus(unsigned seed=123,int d=0):rng(seed),delay(d) {
        t.clk=0; t.rst=0; t.we_i=0; t.addr_i=0; t.data_i=0;
        t.awready=t.arready=t.wready=t.rvalid=t.bvalid=0;
        t.eval(); t.clk=1; t.eval(); t.clk=0; t.rst=1; t.eval();
    }
    // Optional cap for the sensitivity sweep. The stress suite still uses 0..8.
    unsigned max_gap=8;
    int gap(){
        int v=delay<0 ? int(rng()%(max_gap+1)) : delay;
        gap_mask |= 1u<<v;
        return v;
    }
    bool ready(bool valid,int& wait) {
        if(!valid) return false;
        if(wait<0) wait=gap();
        if(wait==0){wait=-1;return true;}
        --wait;return false;
    }
    void stable(int i,bool v,bool r,uint64_t data) {
        if(held[i]) check(v && data==payload[i],"VALID or payload changed under stall");
        held[i]=v&&!r; payload[i]=data;
        stalls[i]+=held[i];
    }
    int decode(uint32_t addr,int len,int burst,int size){
        check(len<16 && size==2 && burst==1 && addr%4==0,"burst fields");
        check(addr>=base && addr<=base+8192-4*(len+1) && (addr&4095)+4*(len+1)<=4096,"burst bounds");
        return int((addr-base)/4);
    }
    void tick(){
        if(++cycles>5000000) throw std::runtime_error("watchdog");
        t.eval();
        t.arready=ready(t.arvalid,adr_delay);
        t.awready=ready(t.awvalid,write_delay);
        t.wready=ready(t.wvalid,wr_delay);
        t.rvalid=ra>=0 && rd_delay==0;
        t.rdata=ra>=0 ? mem.at(ra) : 0;
        t.rlast=rem==1 || fault==5; t.rresp=fault==4 ? 2:0;
        t.bvalid=resp_delay==0; t.bresp=fault==6 ? 2:0;
        t.eval();
        stable(0,t.arvalid,t.arready,(uint64_t(t.araddr)<<16)|(t.arlen<<8)|(t.arsize<<4)|t.arburst);
        stable(1,t.awvalid,t.awready,(uint64_t(t.awaddr)<<16)|(t.awlen<<8)|(t.awsize<<4)|t.awburst);
        stable(2,t.wvalid,t.wready,(uint64_t(t.wdata)<<8)|(t.wstrb<<1)|t.wlast);
        mac+=t.compute_active;
        busy+=t.dma_active;
        overlap+=t.dma_active && t.compute_active;
        if(rd_delay>0){ rd_delay--; r_stalls++; }
        if(resp_delay>0){ resp_delay--; b_stalls++; }
        if(t.arvalid && t.arready){
            check(ra<0 && wa<0 && words.empty(),"two outstanding transactions");
            ra=decode(t.araddr,t.arlen,t.arburst,t.arsize);
            rem=t.arlen+1; rd_delay=gap(); ar++;
        }
        if(t.rvalid && t.rready){
            ++beats; prefetch+=t.compute_active;
            if(t.rlast) ra=-1;
            else {ra++; --rem; rd_delay=gap();}
        }
        if(t.awvalid && t.awready){
            check(ra<0 && wa<0,"AW collision");
            wa=decode(t.awaddr,t.awlen,t.awburst,t.awsize);
            wlen=t.awlen+1; aw++;
        }
        if(t.wvalid && t.wready){
            check(t.wstrb==15 && !wlast && words.size()<16,"bad write");
            before_aw+=(wa<0); words.push_back(t.wdata); wlast=t.wlast; beats++;
        }
        if(wa>=0 && wlast && resp_delay<0){
            check(int(words.size())==wlen,"WLAST position");
            for(int i=0;i<wlen;i++){
                mem.at(wa+i)=words[i];
                if(on_write) on_write(wa+i,words[i]);
            }
            resp_delay=gap();
        }
        if(t.bvalid && t.bready){
            check(wa>=0 && wlast,"unexpected response");
            wa=-1; words.clear(); wlast=false; resp_delay=-1;
        }
        t.clk=1; t.eval(); t.clk=0; t.eval();
    }
    void write(int addr,uint32_t v){
        t.addr_i=addr;t.we_i=1;t.data_i=v;tick();t.we_i=0;t.eval();
    }
    uint32_t read(int addr){t.addr_i=addr;t.eval();return t.data_o;}
    void push(uint32_t v){write(0x108,v);}
    void waitirq(int limit=200000){
        while(!t.irq_o && --limit>0) tick();
        check(t.irq_o,"missing IRQ");
    }
};
