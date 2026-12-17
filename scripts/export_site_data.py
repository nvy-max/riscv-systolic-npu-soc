"""Pack repository evidence for the offline dashboard. Python 3, standard library only."""
import argparse
import csv
import json
import math
import re
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs"
OUT = DOC / "assets/site_data.js"
SOURCES = {}


def source(name):
    # Search only published evidence, never build caches or local reruns.
    paths = [p for base in (DOC, ROOT / "scripts", ROOT / "sim/upgrade/pnr/reference")
             for p in base.rglob(Path(name).name) if p.as_posix().endswith('/' + name)]
    if len(paths) != 1:
        raise ValueError(f"Expected one {name}, found {paths}")
    SOURCES[name] = paths[0].relative_to(ROOT).as_posix()
    return paths[0].read_text(encoding="utf-8-sig")


def number(s):
    try:
        return int(s)
    except ValueError:
        try:
            return float(s) if s else None
        except ValueError:
            return s


def table(name):
    return [{k: number(v) for k, v in row.items()}
            for row in csv.DictReader(source(name).splitlines())]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def mmio():
    report = source("npu_acceptance.txt")
    baseline = {int(n): int(total) // int(count) for n, count, total in re.findall(
        r'NPU_CYCLES dimension=(\d+)x\d+ cases=(\d+) software=\d+ hardware=(\d+)', report)}
    spec = source("arch_upgrade_spec.md")
    spans = [int(n) for n in re.findall(
        r'^\| (?:数据写入|控制启动|阵列计算|轮询等待|结果回读)[^|]*\|[^|]*\| (\d+) \|',
        spec, re.M)]
    require(len(spans) == 5 and sum(spans) == baseline[4], "MMIO phase lengths")
    bus = re.findall(r'events\(0x7[^\n]+?==\[([0-9,]+)\]', spec)
    writes, start, polls = [list(map(int, v.split(','))) for v in bus]
    base, row, col = map(int, re.search(r'读 C 在 .(\d+)\+(\d+)r\+(\d+)c', spec).groups())
    reads = [base + row*i + col*j for i in range(4) for j in range(4)]
    require(len(writes) == 8 and start == [spans[0]] and reads[-1] < baseline[4], "MMIO events")
    return dict(baseline=baseline, phases=spans, writes=writes, reads=reads, polls=polls)


def benchmarks(legacy):
    rows = table("npu_profile.csv")
    eff = table("ppa_profiles.csv")
    def key(r):
        return tuple(r[k] for k in ("N", "D", "mode", "gap"))
    more = {key(r): r for r in eff}
    require(len(rows) == len(more) == len(set(map(key, rows))) == 60, 'Profile coverage')
    for r in rows:
        p = more[key(r)]
        require(r['cycles'] == p['cycles'] == r['compute']+r['dma_exposed']+r['control'],
                f"Cycle mismatch {key(r)}")
        if r["D"] in legacy['baseline']:
            require(math.isclose(r["speedup_mmio"] * r["cycles"], legacy['baseline'][r["D"]]),
                    "MMIO speedup mismatch")
        r['gops'] = p['effective_GOPS']
        r['efficiency'] = p['effective_GOPS_mm2']
    sweep = table("axi_random.csv")
    curve = []
    for limit in sorted(set(r['limit'] for r in sweep)):
        samples = {m: {r['seed']: r['cycles'] for r in sweep
                       if r['mode'] == m and r['limit'] == limit} for m in ('single','ping')}
        require(samples['single'].keys() == samples['ping'].keys(), "Unpaired seeds")
        for m, values in samples.items():
            v = sorted(values.values())
            curve.append(dict(limit=limit, mode=m, count=len(v), cycles=median(v),
                              p95=v[math.ceil(.95*len(v))-1], low=v[0], high=v[-1]))
    require(len(sweep) == sum(r['count'] for r in curve) == 1152, "AXI sweep")
    return rows, curve


def ai_results():
    ai = table('digit_mlp/summary.csv')
    report = source('e2e_ai_inference_report.md')
    useful = int(re.search(r'每张图有效 MAC 数为 .*?= ([\d,]+)', report)[1].replace(',', ''))
    blocks, n = map(int, re.search(r'每批 (\d+) × (\d+)³', report).groups())
    require(len(ai) == 4 and len({(r['correct'], r['images']) for r in ai}) == 1, "Inference coverage")
    for r in ai:
        r['tile_pct'] = 100 * useful * r['batch'] / (blocks * n**3) if r['engine']=='npu' else None
        total = sum(r[k] for k in ('input', 'fc1', 'hidden', 'fc2', 'classify'))
        require(math.isclose(total, r['cycles_per_image'], abs_tol=1e-4), "Inference breakdown")
        cpu = next(p for p in ai if p['engine']=='cpu' and p['batch']==r['batch'])
        require(abs(cpu['total_cycles']/r['total_cycles'] - r['speedup']) < 1e-5, "Batch speedup")
    logits = int(re.search(r'BIT_EXACT_PASS .*?logits32=(\d+)', report)[1])
    return ai, logits


def evidence():
    dif = source('difftest_report.md')
    commits = [int(n) for n in re.findall(r'DIFFTEST_SUMMARY .*? commits=(\d+)', dif)]
    require(len(commits) == 2, "DiffTest suites")
    pc = re.findall(r'(?:RTL|ISS) PC=(0x\w+)', dif)
    post = json.loads(source("reference/summary.json"))
    pre = table("ppa_summary.csv")
    require(len(pre) == 2 and math.isclose(post['legacy']['pre_ns'], pre[0]['tmin_ns'], abs_tol=1e-5),
            "PPA baseline")
    require(math.isclose(1000 / post['legacy']['post_ns'], post['legacy']['fmax_mhz']), "STA")
    return dict(commits=sum(commits), pc=pc, pre=pre, post=post)


def signed_lanes(raw, bits):
    value = int(raw, 16)
    mask = (1 << bits) - 1
    sign = 1 << (bits-1)
    return [(((value >> (bits*i)) & mask) ^ sign)-sign for i in range(16)]


def traces(profile):
    """Decode pre-edge control signals. Validate the displayed post-edge sums
    against all 16 next-edge accumulator registers, then every AXI result beat.
    """
    raw = list(csv.DictReader(source("soc_trace.csv").splitlines()))
    traces = {}
    for dim in (4, 8):
        rows = [x for x in raw if int(x['dim']) == dim]
        frames, tiles, fifo = [], [], []
        step, beats, overlaps = 0, 0, 0
        for t, x in enumerate(rows):
            f = {k: int(v) for k, v in x.items() if k not in ('dim','a','bmat','before','data')}
            require(f['count'] == len(fifo), "FIFO count")
            f['queue'] = fifo.copy()
            if f['pop']:
                require(fifo.pop(0) == f['pop'], "FIFO head")
            if f['push']:
                fifo.append(f['push'])
            if f['active']:
                if step == 0:
                    a, b = signed_lanes(x['a'], 8), signed_lanes(x['bmat'], 8)
                    tiles.append({'a': a, 'b': b})
                    acc = [0]*16
                require(acc == signed_lanes(x['before'], 32), "Accumulator prior state")
                for i in range(16):
                    r, c = divmod(i, 4)
                    k = step-r-c
                    if 0 <= k < 4:
                        acc[i] += a[4*r+k]*b[k*4+c]
                require(acc == signed_lanes(rows[t+1]['before'], 32), "Wavefront mismatch")
                f['step'] = step
                step = (step+1) % 10
                if not step:
                    tiles[-1]['result'] = acc.copy()
            if f['r'] == 3 or f['w'] == 3:
                beats += 1
                f['data'] = x['data']
            if f['w'] == 3:
                expected = tiles[f['sp']]['result'][f['beat']]
                require(int(x['data'], 16) == (expected & 0xffffffff), "Writeback mismatch")
            overlaps += f['active'] * f['dma']
            frames.append(f)
        row = next(r for r in profile if (r['D'], r['N'], r['mode'], r['gap']) == (dim,4,'ping',0))
        require(beats * row['irq'] == row['beats'] and overlaps * row['irq'] == row['overlap']
                and len(tiles)*10 * row['irq'] == row['compute'] and frames[-1]['ack'],
                "SoC profile mismatch")
        traces['pair' if dim == 8 else 'one'] = dict(frames=frames, tiles=tiles, overlap=overlaps)
    return traces


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='compare without writing')
    args = parser.parse_args()
    result = evidence()
    result['mmio'] = mmio()
    result['profile'], result['curve'] = benchmarks(result['mmio'])
    result['ai'], result['logits'] = ai_results()
    result['trace'] = traces(result['profile'])
    result['sources'] = SOURCES
    packed = ('window.NPU_SITE_DATA=' + json.dumps(result, ensure_ascii=False,
              allow_nan=False, separators=(',', ':')) + ';\n').encode()
    if args.check:
        require(OUT.read_bytes() == packed, "Refresh docs/assets/site_data.js")
    else:
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_bytes(packed)
    print('SITE_DATA_OK', len(packed), 'bytes', len(SOURCES), 'sources',
          result['commits'], 'commits', result['logits'], 'logits. All PE and writeback checks passed.')


if __name__ == "__main__":
    main()
