"""Serial, hierarchical synthesis and analysis of the standalone NPU."""
import csv
import json
import math
import re
import os
from pathlib import Path
import shutil
import subprocess

from prepare import PREFIX, LIB, LIB_SHA, verified

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = HERE.parent / 'build/ppa'
os.environ['PATH'] = f"{PREFIX}/bin:{PREFIX}/usr/bin:" + os.environ['PATH']
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['OPENBLAS_NUM_THREADS'] = '1'
SOURCES = [ROOT / 'rtl' / name for name in (
    'perips/npu/npu_systolic.v', 'upgrade/npu_tiles.sv', 'upgrade/npu_dma32.sv', 'upgrade/npu_top.sv')]


def execute(folder, label, args, **env):
    log = folder / (label + '.log')
    with log.open('w') as stream:
        result = subprocess.run(args, cwd=folder, stdout=stream, stderr=subprocess.STDOUT,
                                env={**os.environ, **env})
    body = log.read_text(errors='replace')
    errors = [s for s in body.splitlines() if s.startswith(('Error:', 'ERROR:'))]
    if result.returncode or errors:
        detail = '\n'.join(errors[:8]) or body[-1500:]
        raise SystemExit(f"{label} failed (exit {result.returncode}), see {log}\n{detail}")
    return body


def synth(n):
    folder = BUILD / str(n)
    folder.mkdir(exist_ok=True, parents=True)
    print(f'Mapping npu_top ARRAY_SIZE={n}', flush=True)
    with (folder / 'converted.v').open('w') as out:
        subprocess.run(['sv2v', '--top=npu_top', *SOURCES], stdout=out, check=True)
    src = (HERE / 'map.ys').read_text().replace('@N@', str(n)).replace('@LIB@', str(LIB))
    (folder / 'map.ys').write_text(src)
    shutil.copyfile(HERE / 'abc.constr', folder / 'abc.constr')
    log = execute(folder, 'yosys', ['yosys', '-Q', '-s', 'map.ys'])
    print(log.splitlines()[-3], flush=True)
    return folder


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def match(pattern, text):
    m = re.search(pattern, text, re.M)
    require(m, f'Unexpected report, missing {pattern}')
    return m[1]


def area(folder, n):
    stats = json.loads((folder / 'area.json').read_text())
    design, modules = stats['design'], stats['modules']
    require(len(modules) == 4 and design['num_memories'] == 0, 'Unexpected top or memory cells')
    fields = {}
    for module, group in [('npu_systolic', 'array'), ('npu_tiles', 'scratchpad'),
                          ('npu_dma32', 'dma'), ('npu_top', 'control')]:
        block, = [v for k, v in modules.items() if module in k]
        # In Yosys 0.52 module area excludes submodules, num_cells includes their instances.
        leaves = {k: v for k, v in block['num_cells_by_type'].items() if k not in modules}
        fields[group + '_um2'] = block['area']
        fields[group + '_cells'] = sum(leaves.values())
        fields[group + '_dff'] = sum(v for k, v in leaves.items() if k.startswith('DFF'))
    total = design['area']
    dff = sum(v for k, v in design['num_cells_by_type'].items() if k.startswith('DFF'))
    for key, target in [('_um2', total), ('_cells', design['num_cells']), ('_dff', dff)]:
        require(abs(sum(v for k, v in fields.items() if k.endswith(key)) - target) < 1e-4,
                'Hierarchy and full-design totals differ for ' + key)
    require(fields['scratchpad_dff'] >= 96*n*n, 'Scratchpad capacity mismatch')
    return dict(N=n, cells=design['num_cells'], dff=dff, area_um2=total,
                kGE=round(total / 798, 6), **fields)


def power(folder, label, period, level):
    log = execute(folder, label, ['sta', '-no_init', '-exit', HERE/'sta.tcl'],
                  PERIOD_NS=f'{period:.6f}', LIB=str(LIB), ANALYSIS='power', RST_LEVEL=str(level))
    require(f'RST_LEVEL {level}' in log and 'Warning:' not in log, 'Unexpected power diagnostics')
    values = match(r'^Total\s+(.+?)\s+100\.0%', log).split()
    mw = [round(1000 * float(x), 8) for x in values]
    require(len(mw) == 4 and min(mw) > 0 and abs(sum(mw[:3]) - mw[3]) < 1e-3,
            'Invalid OpenSTA power totals')
    return mw


def timing(folder, label, period, dff, ties):
    log = execute(folder, label, ['sta', '-no_init', '-exit', HERE/'sta.tcl'],
                  PERIOD_NS=f'{period:.6f}', LIB=str(LIB), ANALYSIS='timing')
    require(int(match(r'^REGISTERS (\d+)', log)) == dff, 'Register count differs from Yosys')
    # Old OpenSTA counts fixed outputs without data arcs as unconstrained.
    warnings = [l for l in log.splitlines() if l.startswith('Warning:')]
    if warnings:
        expected = f'Warning: There are {len(ties)} unconstrained endpoints.'
        require(warnings == [expected], f'Unexpected STA diagnostics: {warnings}')
        pins = log.split(expected, 1)[1].split('SETUP_BEGIN', 1)[0].split()
        require(set(pins) == ties, 'Unconstrained endpoints do not match tie-cell drivers')
    setup = log.split('SETUP_BEGIN')[1].split('SETUP_END')[0]
    hold = log.split('HOLD_BEGIN')[1].split('HOLD_END')[0]
    drc = log.split('DRC_BEGIN')[1].split('DRC_END')[0]
    require('VIOLATED' not in drc, 'Slew or clock limit exceeded')
    slack = float(match(r'([-.\d]+)\s+slack \(', setup))
    hold_slack = float(match(r'([-.\d]+)\s+slack \(', hold))
    require(hold_slack >= 0, 'Hold violation independent of setup period')
    return setup, slack, hold_slack


def analyze(folder, n):
    out = area(folder, n)
    netlist = (folder / 'mapped.v').read_text()
    # These 30 outputs are invariant in both configurations. Verify the actual cell connections.
    ties = {f'{port}[{i}]' for port, indexes in [
        ('arburst', range(2)), ('awburst', range(2)), ('arsize', range(3)),
        ('awsize', range(3)), ('wstrb', range(4)), ('data_o', range(16, 32))] for i in indexes}
    driven = set(re.findall(r'LOGIC[01]_X1 \w+ \(\s*\.Z\((\S+)\)', netlist))
    require(ties <= driven, 'Constant driver mismatch')
    sta = lambda label, period: timing(folder, label, period, out['dff'], ties)
    path, wns, hold = sta('reference', 5.0)
    tmin = round(5.0 - wns, 6)
    legal_ps = math.ceil(tmin * 1000)
    _, upper, _ = sta('limit', legal_ps / 1000)
    _, lower, _ = sta('faster', (legal_ps - 1) / 1000)
    pw = power(folder, 'power_200', 5.0, 1)
    fast = power(folder, 'power_limit', legal_ps / 1000, 1)
    require(0 <= upper <= 0.001001 and -0.001001 <= lower < 0, '1 ps setup bracket failed')
    fmax = 1000 / tmin
    # Sequential and combinational power should scale with clock at fixed per-cycle activity.
    require(abs(sum(fast[:2]) / sum(pw[:2]) - 5000 / legal_ps) < 0.02,
            'Unexpected dynamic-power scaling')
    start, end = (match(r'^' + tag + r': (\S+)', path) for tag in ('Startpoint', 'Endpoint'))
    stages = [l.split() for l in path.splitlines() if re.search(r' [v^] \S+/\S+ \(\w+_X\d+\)', l)]
    q = next(l for l in stages if l[-2].endswith('/Q'))
    mux = next(l for l in stages if 'MUX2_' in l[-1] and 'array_i' not in l[-2])
    arrival = float(match(r'^\s*([\d.]+)\s+data arrival time', path))
    # Match instance names to the FF output and SRAM-free bank read mux.
    pe = next(m for m in netlist.split('endmodule') if 'module \\$paramod\\npu_systolic' in m)
    tiles = next(m for m in netlist.split('endmodule') if 'module \\$paramod\\npu_tiles' in m)
    end_q = match(r'DFF_X1 ' + re.escape(end.split('/')[-1]) + r' \(\s+\.CK\(clk\),\s+\.D\(.+?\),\s+\.Q\((.+?)\),', pe)
    operand = match(r'MUX2_X\d+ ' + re.escape(mux[-2].split('/')[-2]) + r' \(\s+\.A\((.+?)\),', tiles)
    peak = 2 * n*n * fmax / 1000
    out.update(setup_slack_5ns=wns, hold_slack_ns=hold, tmin_ns=tmin, fmax_MHz=round(fmax, 6),
               legal_ps=legal_ps, legal_slack_ns=upper, faster_slack_ns=lower, start=start, end=end,
               bank_mux_input=operand, capture_q=end_q, clk_q_ns=float(q[-4]),
               mux_arrival_ns=float(mux[-4]), data_arrival_ns=arrival,
               setup_ns=round(tmin-arrival, 6), peak_GOPS=round(peak, 6),
               peak_GOPS_mm2=round(peak * 1e6 / out['area_um2'], 6))
    low = power(folder, 'power_reset_low', 5.0, 0)
    for point, values in [('200MHz', pw), ('limit', fast), ('rst0_200MHz', low)]:
        for part, val in zip(('internal', 'switching', 'leakage', 'total'), values):
            out[f'{point}_{part}_mW'] = val
    print(f"PPA_PASS N={n} cells={out['cells']} DFF={out['dff']} area={out['area_um2']:.3f} "
          f"kGE={out['kGE']:.3f} Tmin={tmin:.6f}ns Fmax={fmax:.3f}MHz "
          f"power@200MHz={pw[3]:.4f}mW power@{legal_ps}ps={fast[3]:.4f}mW", flush=True)
    return out


def write_csv(name, rows):
    with (BUILD / name).open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def profile(summary):
    with (ROOT / 'docs/npu_profile.csv').open(encoding='utf-8-sig', newline='') as data:
        rows = list(csv.DictReader(data))
    require(len({(r['N'], r['D'], r['mode'], r['gap']) for r in rows}) == len(rows) == 60,
            'Expected 60 distinct SoC measurements')
    results = []
    for r in rows:
        n, d, cycles = int(r['N']), int(r['D']), float(r['cycles'])
        p = summary[n]
        mac = d**3 / cycles
        require(math.isclose(mac, float(r['MAC_per_cycle'])), 'Cycle and MAC counts disagree')
        gops = 2 * mac / p['tmin_ns']
        results.append(dict(N=n, D=d, mode=r['mode'], gap=r['gap'], samples=r['samples'],
                            cycles=cycles, peak_GOPS=p['peak_GOPS'], effective_GOPS=round(gops, 8),
                            effective_GOPS_mm2=round(gops * 1e6 / p['area_um2'], 8),
                            effective_200MHz_GOPS=round(0.4 * mac, 8)))
    return results


if __name__ == '__main__':
    require(verified(LIB, LIB_SHA), 'Run make ppa-tools first')
    tools = [('yosys', '-V', 'Yosys 0.52'), ('sta', '-version', '2.0.17'), ('sv2v', '--version', 'v0.0.13')]
    for tool, flag, version in tools:
        actual = subprocess.check_output([tool, flag], text=True).strip()
        require(version in actual, f'{actual} differs from tested version. Run make ppa-tools.')
        print(actual)
    summary = {n: analyze(synth(n), n) for n in (4, 8)}
    results = profile(summary)
    write_csv('ppa_summary.csv', list(summary.values()))
    write_csv('ppa_profiles.csv', results)
    print('PPA_PROFILE_PASS rows=60 output=build/ppa')
