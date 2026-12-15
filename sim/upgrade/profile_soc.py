"""Verify the complete sweep and construct a reproducible, unit-labelled profile."""
from pathlib import Path
import csv
import sys

root = Path(sys.argv[1])
rows = []
def dense_references():
    state=0x400f1c2d
    def next_byte():
        nonlocal state
        state ^= (state<<13)&0xffffffff
        state ^= state>>17
        state ^= (state<<5)&0xffffffff
        return (state&255)-128
    for dim in (4,8,16,32):
        for i in range(8 if dim<=8 else 1):
            a,b=zip(*((next_byte(),next_byte()) for _ in range(dim*dim)))
            a,b=list(a),list(b)
            if dim<=8:
                a[:3]=[-128,0,127]
                b[0],b[dim],b[dim*2]=127,-128,0
            yield (dim,i),[sum(a[r*dim+u]*b[u*dim+c] for u in range(dim))&0xffffffff
                           for r in range(dim) for c in range(dim)]

refs=dict(dense_references())
checked=0
base = (root/'baseline/run.log').read_text()
assert 'NPU_BENCH_PASS compared=640 npu_starts=72' in base
for n in (4,8):
    for gap in (0,4,8):
        log = (root/f'soc{n}/run{gap}.log').read_text()
        assert f'SOC_PASS N={n} delay={gap} ' in log
        cases = {}
        outputs=iter(line.split()[1:] for line in log.splitlines() if line.startswith('SOC_OUT '))
        for line in log.splitlines():
            if not line.startswith('SOC_ROW '):
                continue
            fields = line.split()
            nn,d,g,mode,i,tot,sw,mac,busy,both,beats,irq,sleep,pf = map(int,fields[1:-1])
            assert (nn,g)==(n,gap) and (d,mode,i) not in cases
            assert mac==((d+n-1)//n)**3*(3*n-2)
            assert beats==((d+n-1)//n)**3*(3*n*n//2)
            assert irq==max(1,((d+n-1)//n)**3//2) and sleep>0
            assert 0<=pf<=both<=min(mac,busy)
            assert (both>0)==(mode%2==1 and d>n)
            assert tot>=mac+busy-both
            out=[int(x,16) for x in next(outputs)]
            q=(d+n-1)//n
            assert len(out)==(q*n)**2
            for pos,actual in enumerate(out):
                tile,z=divmod(pos,n*n)
                r,c=tile//q*n+z//n,tile%q*n+z%n
                expected=refs[d,i][r*d+c] if max(r,c)<d else 0
                if actual!=expected:
                    raise ValueError(f'seed=0x400f1c2d N={n} D={d} case={i} gap={gap} mode={mode} '
                                     f'C[{r},{c}] expected={expected:08x} got={actual:08x}')
                checked+=1
            cases[d,mode,i]=[tot,sw,mac,busy,both,beats,irq,sleep,pf,fields[-1]]
        used=0
        for d in (4,8,16,32):
            for mode in range(4 if n==4 and d<=8 else 2):
                count=8 if d<=8 else 1
                used+=count
                values=[cases[d,mode,i] for i in range(count)]
                assert all(v[-1]==cases[d,0,i][-1] for i,v in enumerate(values))
                tot,sw,mac,busy,both,beats,irq,sleep,pf=[sum(v[j] for v in values)/count for j in range(9)]
                mmio={4:356,8:2393}.get(d)
                rows.append(dict(N=n,D=d,gap=gap,mode=['single','ping','gather-single','gather-ping'][mode],
                    samples=count,cycles=tot,cpu=sw,compute=mac,dma_exposed=busy-both,
                    control=tot-mac-busy+both,overlap=both,rx_overlap=pf,irq=irq,sleep=sleep,
                    beats=beats,MAC_per_cycle=d**3/tot,PE_pct=100*d**3/(n*n*tot),
                    active_pct=100*mac/tot,bus_pct=100*beats/tot,speedup_cpu=sw/tot,
                    speedup_mmio=mmio/tot if mmio else '',ratio_356=356/tot))
        assert used==len(cases) and next(outputs,None) is None
for r in rows:
    if r['gap']==0:
        print('PROFILE', ' '.join(f'{k}={v:.5g}' if isinstance(v,float) else f'{k}={v}'
                                  for k,v in r.items()))
with (root/'profile.csv').open('w',newline='') as out:
    writer=csv.DictWriter(out,fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
print(f'PROFILE_PASS rows={len(rows)} checked_words={checked}')
