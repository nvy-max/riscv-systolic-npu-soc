#include "bus.h"
#include <filesystem>
#include <fstream>
#include <sstream>
#include <algorithm>
#include <cstdlib>
#include <set>
namespace fs=std::filesystem;
using Mat=std::vector<int>;
struct Stats {
    int tiles=0, batches=0, rect=0, tails=0, words=0, high=0, pf=0;
    int aw=0,w=0,ar=0,r=0,b=0,early=0,overlap=0;
    unsigned gaps=0;
    std::set<std::array<int,3>> shapes;
    void record(const Bus& bus){
        aw+=bus.stalls[1]; w+=bus.stalls[2]; ar+=bus.stalls[0];
        r+=bus.r_stalls; b+=bus.b_stalls; early+=bus.before_aw;
        gaps|=bus.gap_mask; overlap+=bus.overlap; pf+=bus.prefetch;
    }
};
struct Case {
    const int n, id;
    const unsigned seed;
    const bool inject;
    int m=0,k=0,p=0;
    Mat a,b;
    std::mt19937 gen;
    Bus bus;
    Stats& stats;
    std::vector<uint32_t> result, golden;
    Case(int size,int index,unsigned s,bool corrupt,Stats& st):
        n(size),id(index),seed(s),inject(corrupt),gen(s),bus(s^0x51a70u,index==130?0:-1),stats(st) {}
    void generate(){
        m=1+int(gen()%21); k=1+int(gen()%26); p=1+int(gen()%23);
        if(id<4) m=k=p=4<<id;
        if(id==128 || id==129) m=k=p=2*n;
        if(id==130){m=1;k=132105;p=3;}
        a.resize(m*k); b.resize(k*p);
        for(auto v:{&a,&b}) for(int& x:*v) x=int(gen()%256)-128;
        if(id>=128){
            std::fill(a.begin(),a.end(),id==128?0:-128);
            for(int i=0;i<k;i++) for(int j=0;j<p;j++)
                b[i*p+j]=id==130 ? (j==2?127:(i<131071+j?-128:0)) :
                         (id==128?0:(j%2?127:-128));
        }else{
            a.front()=-128; b.front()=127;
            if(a.size()>1) a.back()=127;
            if(b.size()>1) b.back()=-128;
            stats.rect+=m!=k || k!=p;
            stats.tails+=m%n!=0 || k%n!=0 || p%n!=0;
            stats.shapes.insert({m,k,p});
        }
        result.assign(m*p,0); golden.resize(m*p);
        // Independent dense reference. Narrow once after the entire K reduction.
        for(int i=0;i<m;i++) for(int j=0;j<p;j++){
            int64_t s=0;
            for(int u=0;u<k;u++) s+=int64_t(a[i*k+u])*b[u*p+j];
            golden[i*p+j]=uint32_t(s);
        }
    }
    [[noreturn]] void mismatch(int address,uint32_t expected,uint32_t actual){
        std::ostringstream o;
        o<<"mismatch cycle="<<bus.cycles<<" word="<<address
         <<" expected=0x"<<std::hex<<expected<<" actual=0x"<<actual;
        throw std::runtime_error(o.str());
    }
    void dump(const char* reason){
        fs::path dir=fs::path("build")/((inject?"injection-":"failure-")+std::to_string(n)+"-"+std::to_string(seed));
        fs::create_directories(dir);
        std::ofstream f(dir/"inputs.txt");
        for(std::ostream* os:{&std::cerr,static_cast<std::ostream*>(&f)}){
            *os<<"FAIL seed="<<seed<<" case="<<id<<" N="<<n<<" M,K,P="<<m<<","<<k<<","<<p
               <<" cycle="<<bus.cycles<<" "<<reason<<"\n";
            auto print=[&](const char* name,const auto& v,int width){
                *os<<name<<"\n";
                for(int i=0;i<int(v.size());i++) *os<<v[i]<<((i+1)%width?' ':'\n');
            };
            print("A",a,k); print("B",b,p); print("expected_u32",golden,p);
            print("accumulated_u32_at_failure",result,p);
        }
        std::ofstream script(dir/"replay.sh");
        script<<"#!/bin/bash\nset -eu\ncd \"$(dirname \"$0\")/../..\"\nexec make replay N="
              <<n<<" CASE="<<id<<" SEED="<<seed<<" INJECT="<<inject<<"\n";
        std::cerr<<"REPLAY bash "<<(dir/"replay.sh").string()<<"\n";
    }
    struct Tile {int i,j,u,x,y,c;};
    void run(){
        generate();
        bus.write(0x10c,3); bus.write(0x100,1);
        std::vector<Tile> jobs;
        for(int i=0;i<m;i+=n) for(int j=0;j<p;j+=n) for(int u=0;u<k;u+=n)
            jobs.push_back({i,j,u,0,0,0});
        const int cells=n*n, volume=cells/4;
        int token=0, writes=0;
        for(size_t base=0;base<jobs.size();){
            const int cnt=std::min<int>(1+int(gen()%8),int(jobs.size()-base));
            bus.mem.fill(0xdeadbeef);
            std::array<uint32_t,2048> expect{};
            std::array<bool,2048> due{};
            bool flip=gen()&1;
            for(int z=0;z<cnt;z++){
                auto& job=jobs[base+z];
                int v=z*240+1+int(gen()%125);
                job.x=v; job.y=v+volume+1; job.c=v+2*volume+2;
                for(int l=0;l<cells;l++){
                    int r=l/n, c=l%n;
                    int av=job.i+r<m && job.u+c<k?a[(job.i+r)*k+job.u+c]:0;
                    int bv=job.u+r<k && job.j+c<p?b[(job.u+r)*p+job.j+c]:0;
                    if(l%4==0) bus.mem[job.x+l/4]=bus.mem[job.y+l/4]=0;
                    bus.mem[job.x+l/4]|=uint32_t(av&255)<<(8*(l%4));
                    bus.mem[job.y+l/4]|=uint32_t(bv&255)<<(8*(l%4));
                    int32_t ref=0;
                    if(job.i+r<m && job.j+c<p)
                        for(int t=job.u;t<std::min(k,job.u+n);t++)
                            ref+=a[(job.i+r)*k+t]*b[t*p+job.j+c];
                    expect[job.c+l]=uint32_t(ref);
                    due[job.c+l]=true;
                }
            }
            bus.on_write=[&](int addr,uint32_t bits){
                if(inject && writes==0) bits^=1u;
                ++writes;
                if(!due[addr] || expect[addr]!=bits) mismatch(addr,expect[addr],bits);
                due[addr]=false;
            };
            // Respect full, but let the ring fill, wrap, and drain under stalls.
            auto emit=[&](uint32_t cmd){
                if((gen()%5)==0) for(int i=int(gen()%9);i>0;i--) bus.tick();
                int limit=10000;
                while(bus.read(0x104)&16){check(--limit>0,"full timeout");bus.tick();}
                bus.push(cmd);
                stats.high=std::max(stats.high,int(bus.read(0x104)&15));
            };
            for(int z=0;z<cnt;z+=2){
                auto load=[&](int idx,unsigned bank){
                    auto& h=jobs[base+idx]; emit(bank|(unsigned(h.x)<<11)|h.y);
                };
                unsigned e=flip?0x20000000u:0, o=e^0x20000000u;
                load(z,e); emit(0x40000000u|e);
                if(z+1<cnt) load(z+1,o);
                emit(0x80000000u|e|jobs[base+z].c);
                if(z+1<cnt){
                    emit(0x40000000u|o);
                    emit(0x80000000u|o|jobs[base+z+1].c);
                }
            }
            emit(0xc0000000u|unsigned(++token));
            bus.waitirq();
            check(bus.read(0x110)==1 && bus.read(0x114)==unsigned(token) &&
                  !bus.read(0x104) && bus.wa<0 && bus.ra<0,"bad retirement");
            bus.write(0x110,1);
            check(!bus.t.irq_o,"stuck IRQ");
            for(int z=0;z<cnt;z++){
                auto& h=jobs[base+z];
                for(int l=0;l<cells;l++){
                    uint32_t actual=bus.mem[h.c+l];
                    if(due[h.c+l] || expect[h.c+l]!=actual) mismatch(h.c+l,expect[h.c+l],actual);
                    int r=h.i+l/n,c=h.j+l%n;
                    if(r<m && c<p) result[r*p+c]+=actual;
                }
            }
            bus.on_write=nullptr;
            base+=cnt;
        }
        for(int j=0;j<m*p;j++) if(result[j]!=golden[j]) mismatch(j,golden[j],result[j]);
        check(writes==int(jobs.size())*cells && bus.mac==int(jobs.size())*(3*n-2),"tile accounting");
        if(id<128){
            stats.tiles+=int(jobs.size()); stats.batches+=token; stats.words+=writes;
            stats.record(bus);
        }
        if(id==130) std::cout<<"WRAP_PASS N="<<n<<" K="<<k<<" bits="<<std::hex
                            <<result[0]<<","<<result[1]<<","<<result[2]<<std::dec<<"\n";
    }
};

int main(int argc,char** argv){
    Verilated::commandArgs(argc,argv);
    if(argc!=2 && argc!=5) return 2;
    const int n=std::atoi(argv[1]);
    const bool single=argc==5;
    const int first=single?std::atoi(argv[2]):0;
    Stats s;
    for(int id=first;id<(single?first+1:131);id++){
        unsigned seed=single?unsigned(std::stoul(argv[3],nullptr,0)):0xd1ff5000u+id;
        Case test(n,id,seed,single && std::atoi(argv[4]),s);
        try { test.run(); }
        catch(const std::exception& ex){test.dump(ex.what());return 1;}
    }
    if(single){std::cout<<"REPLAY_PASS N="<<n<<" case="<<first<<"\n";return 0;}
    check(s.shapes.size()>=100 && s.high==8 && s.gaps==511 && s.ar && s.aw && s.w && s.r &&
          s.b && s.early && s.overlap && s.pf,"coverage incomplete");
    std::cout<<"STRESS_PASS N="<<n<<" randomized=128 directed=3 shapes="<<s.shapes.size()
             <<" rectangles="<<s.rect<<" partial="<<s.tails<<" tiles="<<s.tiles
             <<" words="<<s.words<<" fences="<<s.batches<<" fifo_max="<<s.high
             <<" gap_mask="<<s.gaps<<" stalls_ar="<<s.ar<<" aw="<<s.aw<<" w="<<s.w
             <<" R_gap="<<s.r<<" B_gap="<<s.b<<" W_before_AW="<<s.early
             <<" overlap="<<s.overlap<<" prefetch="<<s.pf<<"\n";
}
