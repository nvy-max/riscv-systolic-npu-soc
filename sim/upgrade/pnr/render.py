"""KLayout headless view of the final GDS. Only actual mask polygons are drawn."""
from pathlib import Path
import klayout.db as db
import klayout.lay as lay

fig = Path(__file__).resolve().parents[3]/'docs/figures'
fig.mkdir(exist_ok=True, parents=True)
v = lay.LayoutView()
v.load_layout('npu_top.gds', 0)
v.max_hier()
for key, value in [('background-color','#060e1c'), ('grid-visible','false'),
                   ('grid-show-ruler','false'), ('text-visible','false'),
                   ('show-cell-box','false'), ('drawing-workers','1')]:
    v.set_config(key, value)
v.clear_layers()
# FreePDK45 uses odd 11..29 for M1..M10, even layers between them for vias.
# Draw the standard-cell masks behind the local interconnect.
palette = {
    1:0x0b1728, 2:0x10243a, 3:0x203553, 4:0x334566, 5:0x213c43,
    9:0x83505e, 10:0xefd3b8, 11:0x306185, 12:0x91b6cd,
    13:0x307add, 14:0xb1d4e8, 15:0x30bfbc, 16:0xffefb9,
    17:0xf27852, 18:0xffebd0, 19:0xffc669, 20:0xfff6db,
    21:0xca93f7, 22:0xf2dfff, 23:0xf4b640, 24:0xffe4cc,
    25:0x63eece, 26:0xe3f1f9, 27:0xf6c4d9, 28:0xe1c1c9, 29:0xe289be
}
for number,color in palette.items():
    lp=lay.LayerProperties()
    lp.source=f'{number}/0@1'
    lp.fill_color=lp.frame_color=color
    lp.dither_pattern=0
    lp.width=0
    v.insert_layer(v.end_layers(),lp)

def save(suffix, target, w, h, sampling):
    file = fig/f'npu4x4_gdsii_{suffix}.png'
    v.save_image_with_options(str(file), w, h, 1, sampling, 1.0, target, False)
    print('KLAYOUT_RENDER',suffix,w,h,target,file.stat().st_size)

bounds = v.active_cellview().cell.dbbox()
assert v.active_cellview().cell.name == 'npu_top'
save('full', bounds.enlarged(3.0), 3600, 3600, 1)
# Detailed view of one M4 / M7 crossing. Expose via cuts above both
# connected metals so they remain legible in the two-dimensional view.
for number in range(12,29,2):
    lp=lay.LayerProperties()
    lp.source=f'{number}/0@1'
    lp.fill_color=palette[number]
    lp.frame_color=0x112335
    lp.width=1
    lp.dither_pattern=0
    v.insert_layer(v.end_layers(),lp)
save('zoom', db.DBox(87,237,111,253), 3300, 2200, 2)
