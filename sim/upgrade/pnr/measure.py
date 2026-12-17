"""Extract reproducible setup/hold, separated cell/net delay, power and layout counts."""
from pathlib import Path
import hashlib
import json
import math
import re
import sys
from collections import Counter

from check_graph import circuit, OUTPUT


def read(path):
    return Path(path).read_text(errors='replace')


def field(pattern, data):
    m = re.search(pattern, data, re.M)
    if not m:
        raise ValueError('Missing field '+pattern)
    return m[1]


def timing(name):
    data = read(name+'.log')
    if ('ANALYSIS_PASS' not in data or 'REGISTERS 2642' not in data or
            re.search('^Error:', data, re.M)):
        raise ValueError(name)
    path = data.split('PATH_max_BEGIN')[1].split('PATH_max_END')[0]
    hold = data.split('PATH_min_BEGIN')[1].split('PATH_min_END')[0]
    slack = lambda text: float(field(r'([-\d.]+)\s+slack \(', text))
    return path, slack(path), slack(hold)


def tmin(tool):
    return round(5.0 - timing(tool+'_post_timing')[1],7)


def decompose(path):
    start = field(r'^Startpoint: (\S+)', path)
    end = field(r'^Endpoint: (\S+)', path)
    rows = [s.split() for s in path.split('data arrival time')[0].splitlines()
            if re.search(r' [v^] \S+/\S+ \(\w+_X\d+\)',s)]
    launch = next(i for i,r in enumerate(rows) if r[-2]==start+'/CK')
    data = rows[launch+1:]
    assert data[0][-2] in (start+'/Q',start+'/QN') and data[-1][-2]==end+'/D'
    # Each receiving-pin line immediately follows the '(net)' line.
    inputs = []
    lines = path.split('data arrival time')[0].split(start+'/CK')[1].splitlines()
    for k, line in enumerate(lines):
        if line.endswith('(net)'):
            inputs.append(float(lines[k+1].split()[-5]))
    net = sum(inputs)
    c2q = float(data[0][-5])
    clk = float(rows[launch][-4])
    elapsed = float(data[-1][-4])-clk
    setup = -float(field(r'([-\d.]+)\s+[-\d.]+\s+library setup time',path))
    ck_end = float(field(r'([-\d.]+)\s+[v^] '+re.escape(end)+r'/CK ',path))-5
    return dict(start=start,end=end,launch_ns=clk,capture_ns=ck_end,
                setup_ns=setup,q_ns=c2q,data_ns=elapsed,wire_ns=net,
                logic_ns=elapsed-net-c2q,wire_pct=net/elapsed*100,skew_ns=ck_end-clk)


def analyse(tool):
    post = tool+'_post_'
    pre = tool+'_pre_'
    pre_path,slack,h0 = timing(pre+'timing')
    path,s,h = timing(post+'timing')
    _,s1,h1 = timing(post+'limit')
    _,s2,h2 = timing(post+'faster')
    p = tmin(tool)
    if not (s1 >= 0 > s2 and min(s,h,h1,h2) >= 0):
        raise ValueError(f'{tool} setup/hold/bracket: {s} {h} {s1} {h1} {s2} {h2}')
    def power(label):
        text = read(label+'power.log')
        v = [1000*float(x) for x in field(r'^Total\s+(.+?)\s+100\.0%',text).split()]
        if abs(sum(v[:3])-v[3]) > .002:
            raise ValueError('Power units')
        return v
    d = decompose(path)
    assert abs(p-(d['data_ns'] + d['setup_ns'] - d['skew_ns'])) < 0.00002
    return dict(pre_ns=5-slack,pre_mw=power(pre),post_mw=power(post),post_ns=p,
                fmax_mhz=1000/p,drop_pct=(1-(5-slack)/p)*100,hold_ns=h,
                legal_ps=math.ceil(1000*p),limit_slack_ns=s1,faster_slack_ns=s2,
                path=d)


def audit_reports():
    finish = read('finish.log')
    for net in ['VDD','VSS']:
        assert f'All shapes on net {net} are connected.' in finish
    assert 'Found 0 partially unannotated drivers.' in read('ord_post_timing.log')
    text = read('ord_post_timing.log')
    missing = text.split('unannotated drivers.')[1].split('Found 0 partially')[0].split()
    cells,aliases = circuit('routed.v')
    used = {n for _,pins in cells.values() for pin,n in pins.items() if pin not in OUTPUT}
    used.update(aliases.values())
    for output in missing:
        instance, pin = output.split('/')
        net = cells[instance][1].get(pin)
        if net is None:
            assert instance.startswith('clkload')
        elif net in used or pin != 'QN':
            raise ValueError('Unannotated signal '+output)
    ties={f'{name}[{i}]' for name,indices in [('arburst',range(2)),('awburst',range(2)),
          ('arsize',range(3)),('awsize',range(3)),('wstrb',range(4)),('data_o',range(16,32))]
          for i in indices}
    for tool in ['ord','legacy']:
        report=read(tool+'_post_timing.log')
        assert set(report.split('30 unconstrained endpoints.')[1].split('PATH_max_BEGIN')[0].split())==ties
        assert 'VIOLATED' not in report.split('CHECKS_BEGIN')[1].split('CHECKS_END')[0]
    return dict(no_load_pins=dict(Counter(p.split('/')[1] for p in missing)),
                partial_annotation=0,
                antenna_nets=int(field(r'Found (\d+) net violations',finish)),
                antenna_pins=int(field(r'Found (\d+) pin violations',finish)),
                setup_skew_ns=float(field(r'^[\d.]+\s+[\d.]+\s+([\d.]+)\s*$',read('legacy_post_timing.log'))))


def area():
    sizes={}
    for row in read('final.rect').splitlines():
        name,*numbers = row.split()
        v=list(map(int,numbers))
        if name=='dbu':
            scale=v[0]
        else:
            w,h=(v[2]-v[0])/scale,(v[3]-v[1])/scale
            sizes[name]=[w,h,w*h]
    counts=Counter()
    areas=Counter()
    for line in read('final.cells').splitlines():
        cell,w,h,inst=line.split(maxsplit=3)
        group='standard'
        if cell.startswith('FILLCELL'): group='fill'
        elif cell.startswith('TAPCELL'): group='tap'
        elif inst.startswith('clkbuf'): group='cts'
        elif inst.startswith('clkload'): group='dummy'
        elif inst.startswith('hold'): group='hold'
        counts[group]+=1
        areas[group]+=int(w)*int(h)
    cell=sum(v for k,v in areas.items() if k not in ['fill','tap'])/(scale*scale)
    count=counts.total()-counts['fill']-counts['tap']
    sizes.update(instances=counts.total(),counts=dict(counts),
                 areas_um2={k:v/scale**2 for k,v in areas.items()},
                 cell_count=count,cell_area=cell,kge=cell/798,util=100*cell/sizes['CoreArea'][2])
    return sizes


if __name__ == '__main__':
    if sys.argv[1]=='bracket':
        print(math.ceil(tmin(sys.argv[2])*1000))
    else:
        info=area()
        info.update(audit_reports())
        info['legacy']=analyse('legacy')
        info['same_cells_no_spef_ns']=5-timing('legacy_unannotated_timing')[1]
        info['same_cells_no_spef_mw']=1000*float(field(r'^Total\s+(.+?)\s+100\.0%',read('legacy_unannotated_power.log')).split()[-1])
        info['ord']=analyse('ord')
        route=read('route.log')
        drcs=re.findall(r'Number of violations = (\d+)',route)
        if not drcs or 'ROUTE_PASS' not in route or 'FINISH_PASS' not in read('finish.log'):
            raise ValueError('Incomplete routing')
        info['iterations']=list(map(int,drcs))
        info['wire_um']=int(re.findall(r'Total wire length = (\d+) um',route)[-1])
        info['vias']=int(re.findall(r'Total number of vias = (\d+)',route)[-1])
        info['wires_by_layer']={k:int(v) for k,v in re.findall(r'Total wire length on LAYER (metal\d+) = (\d+) um',route)}
        info['peak_kib']={stage:int(field(r'peak_kib=(\d+)',read(stage+'.log')))
                          for stage in ('place','route','finish')}
        info['mapped_sha256']=hashlib.sha256(Path('../4/mapped.v').read_bytes()).hexdigest()
        info['cts_buffers']=int(field(r'Total number of Buffers Inserted: (\d+)',read('place.log')))
        info['spef_nets']=sum(s.startswith('*D_NET ') for s in open('npu_top.spef'))
        if not info['spef_nets'] or info['cts_buffers'] != info['counts']['cts']:
            raise ValueError('No extraction or CTS mismatch')
        if abs(info['legacy']['pre_ns']-1.956843)>0.00001 or abs(info['legacy']['pre_mw'][-1]-11.2684164)>0.0001:
            raise ValueError('Baseline changed')
        summary=json.dumps(info,indent=2)+'\n'
        Path('summary.json').write_text(summary)
        print(summary)
        print('PPA4_PASS')
