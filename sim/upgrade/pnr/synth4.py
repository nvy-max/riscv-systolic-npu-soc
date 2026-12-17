"""Drive only the existing 4x4 synthesis recipe, redirecting all its output here."""
from pathlib import Path
import sys
from hashlib import sha256

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / 'syn'))
import run as syn

syn.BUILD = HERE/'build'
if not syn.verified(syn.LIB, syn.LIB_SHA):
    raise SystemExit('Prepare the pre-layout PPA toolchain first.')
files = sorted((ROOT/'rtl/upgrade').glob('*.sv')) + [syn.SOURCES[0]]
manifest = ''.join(f'{sha256(f.read_bytes()).hexdigest()}  {f.relative_to(ROOT)}\n' for f in files)
syn.BUILD.mkdir(parents=True, exist_ok=True)
(syn.BUILD/'rtl.sha256').write_text(manifest)
folder = syn.synth(4)
r = syn.area(folder, 4)
if (r['cells'], r['dff'], round(r['area_um2'], 3)) != (25326, 2642, 39690.924):
    raise SystemExit(f'Unexpected 4x4 synthesis result {r}')
# OpenROAD 2024 treats X-valued debug aliases as GROUND nets. Export a
# flat physical view from the same mapped design, pruning only unused aliases.
with (folder/'map.ys').open('a') as ys:
    ys.write("""
flatten -noscopeinfo
splitnets
clean -purge
check -assert -mapped
tee -o flat.json stat -top npu_top -liberty """+str(syn.LIB)+""" -json
write_verilog -simple-lhs -noattr -noexpr -nohex -nodec physical.v
""")
syn.execute(folder, 'physical', ['yosys','-Q','-s','map.ys'])
import json
def histogram(file):
    return json.loads((folder/file).read_text())['design']['num_cells_by_type']
if histogram('flat.json') != histogram('area.json'):
    raise SystemExit('Flattening changed mapped cells')
print('MAP4_PASS', r)
