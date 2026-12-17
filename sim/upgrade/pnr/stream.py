"""Read routed DEF with the ORFS layer map; replace LEF abstracts with GDS masters."""
from pathlib import Path
import collections
import klayout.db as db

pdk = Path(__file__).resolve().parent/'tools/nangate45'
t = db.Technology()
t.load(str(pdk/'FreePDK45.lyt'))
opts = t.load_layout_options
cfg = opts.lefdef_config
cfg.lef_files = [str(pdk/'lef'/('NangateOpenCellLibrary.'+kind+'.lef'))
                 for kind in ['tech','macro.mod']]
cfg.read_lef_with_def = False
cfg.produce_net_names = False
cfg.produce_inst_names = False
opts.lefdef_config = cfg
design = db.Layout()
design.read('npu_top.def', opts)
top = design.cell('npu_top')
assert top is not None and abs(design.dbu - 0.0001) < 1e-10
masters = db.Layout()
lib = str(pdk/'gds/NangateOpenCellLibrary.gds')
masters.read(lib)
expected = collections.Counter(l.split()[0] for l in Path('final.cells').read_text().splitlines())
seen = collections.Counter()
for i in top.each_inst():
    master = i.cell
    if master.name in expected:
        seen[master.name] += i.na*i.nb if i.is_regular_array() else 1
    elif not master.name.startswith('VIA'):
        raise ValueError('Unresolved master '+master.name)
if expected != seen:
    raise ValueError(f'GDS instance mismatch: {expected-seen}, {seen-expected}')
for name in expected:
    real = masters.cell(name)
    if real is None or real.is_empty():
        raise ValueError('Missing GDS master '+name)
    cell = design.cell(name)
    cell.clear()
    cell.copy_tree(real)
# Copy only the reachable design, excluding unused library definitions.
out = db.Layout()
out.dbu = design.dbu
out.create_cell('npu_top').copy_tree(top)
for c in out.each_cell():
    if c.is_empty():
        raise ValueError('Empty cell '+c.name)
options = db.SaveLayoutOptions()
options.gds2_write_timestamps = False
out.write('npu_top.gds', options)
readback = db.Layout()
readback.read('npu_top.gds')
assert readback.top_cell().name == 'npu_top'
assert readback.top_cell().dbbox() == out.top_cell().dbbox()
assert all(readback.find_layer(i,0) is not None for i in range(11,24))
print('STREAM_PASS', 'masters', len(expected), 'instances', sum(expected.values()),
      'cells',readback.cells(),'bbox',readback.top_cell().dbbox(), 'layers', readback.layer_infos())
