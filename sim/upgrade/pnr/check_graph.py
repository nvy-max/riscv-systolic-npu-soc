"""Structural audit for this flat, scalar-pin Nangate45 design, not a generic LVS tool."""
import re
from pathlib import Path

OUTPUT = {'Q','QN','Z','ZN'}


def circuit(file):
    text = Path(file).read_text().replace('\\','')
    cells = {}
    for typ, name, body in re.findall(r'^\s*(\w+)_X\d+\s+(\S+)\s*\(([^;]*)\);', text, re.M):
        pins = dict(re.findall(r'\.(\w+)\((\S+?)\s*\)',body))
        assert name not in cells and (pins or typ == 'TAPCELL'), name
        cells[name]=(typ,pins)
    alias = {}
    for dst,src in re.findall(r'\bassign\s+(\S+)\s*=\s*([^;]+);',text):
        if src.startswith('{'):
            for i, net in enumerate(reversed(src.strip('{} ').split(','))):
                alias[f'{dst}[{i}]']=net.strip()
        else:
            alias[dst]=src.strip()
    return cells,alias


def graph(cells, alias, original, ports):
    drivers, inputs = {}, {}
    for inst,(kind,pins) in cells.items():
        if inst not in original:
            if kind=='TAPCELL' or (inst.startswith('clkload') and set(pins)=={'A'}):
                continue
            assert kind in ['BUF','CLKBUF'] and set(pins)=={'A','Z'},(inst,kind)
            alias[pins['Z']]=pins['A']
            continue
        # Both Nangate buffers implement Z=A, and resizing may swap them.
        before = original[inst][0]
        assert kind==before or {kind,before}=={'BUF','CLKBUF'},(inst,kind)
        for pin, net in pins.items():
            if pin in OUTPUT:
                assert net not in drivers,net
                drivers[net]=(inst,pin)
            else:
                inputs[inst,pin]=net
    def resolve(net):
        visited=set()
        while net in alias:
            assert net not in visited,net
            visited.add(net)
            net=alias[net]
        return drivers.get(net,net)
    inputs.update({('PORT',p):p for p in ports})
    return {p:resolve(n) for p,n in inputs.items()}


def main():
    pre, a = circuit('../4/physical.v')
    post,b = circuit('routed.v')
    assert len(pre)==25326 and pre.keys()<=post.keys()
    ports = set()
    for bus,width in dict(data_o=32,araddr=32,awaddr=32,arlen=8,awlen=8,arsize=3,awsize=3,
                          arburst=2,awburst=2,wdata=32,wstrb=4).items():
        ports.update(f'{bus}[{i}]' for i in range(width))
    ports.update('irq_o compute_active dma_active arvalid awvalid wvalid rready bready wlast'.split())
    g,h = graph(pre,a,pre,ports),graph(post,b,pre,ports)
    errors = [(k,g.get(k),h.get(k)) for k in g.keys()|h.keys() if g.get(k)!=h.get(k)]
    if errors:
        raise ValueError(f'{len(errors)} differences: {errors[:5]}')
    assert all(isinstance(g['PORT',p],tuple) for p in ports)
    print('CONNECTIVITY_PASS',len(pre),'original cells,',len(ports),'outputs,',len(g),'sinks')


if __name__ == '__main__':
    main()
