"""Render archived Nangate45 synthesis measurements, with explicit stage and units."""
from pathlib import Path
import csv
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
with (ROOT/'docs/ppa_summary.csv').open() as source:
    rows = list(csv.DictReader(source))
assert [int(r['N']) for r in rows] == [4,8]
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,
                     'axes.spines.top':False,'axes.spines.right':False,
                     'text.color':'#15344a','axes.labelcolor':'#47647a',
                     'xtick.color':'#47647a','ytick.color':'#47647a'})
fig, axes = plt.subplots(1,3,figsize=(13,5.3))
fig.subplots_adjust(left=.07,right=.96,bottom=.22,top=.69,wspace=.4)
fig.text(.07,.92,'NANGATE45  /  YOSYS + OPENSTA',color='#007e76',weight='bold',size=11)
fig.text(.07,.81,'Array scaling changes area, timing and power',weight='bold',size=21)
for ax, key, title, suffix in zip(axes,
        ['kGE','fmax_MHz','200MHz_total_mW'],
        ['Equivalent gates','Maximum frequency','Power at 200 MHz'],
        ['kGE','MHz','mW']):
    values=[float(r[key]) for r in rows]
    bars=ax.bar(['4 × 4','8 × 8'],values,color=['#244f86','#007e76'],width=.52,zorder=3)
    ax.set_title(title,pad=14,weight='bold',fontsize=12)
    ax.set_ylabel(suffix)
    ax.set_ylim(0,max(values)*1.25)
    ax.grid(axis='y',color='#d8e4ec',lw=.6,zorder=0)
    for bar,value in zip(bars,values):
        ax.text(bar.get_x()+bar.get_width()/2,value+max(values)*.035,
                f'{value:.2f}',ha='center',weight='bold',fontsize=12)
fig.text(.07,.065,'Post-synthesis, pre-layout  •  DFF scratchpad  •  Typical corner\n'
         'Vectorless power, input activity 0.1  •  No routed RC or clock tree',
         fontsize=10,color='#47647a',linespacing=1.7)
out=ROOT/'docs/figures/ppa_summary.png'
fig.savefig(out,dpi=240,facecolor='white')
plt.close(fig)
print('PPA_FIGURE_PASS',out.name)
