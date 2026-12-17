"""Rebuild the three review figures from archived, measured data."""
import csv
from pathlib import Path
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import StrMethodFormatter
import numpy as np

DOC = Path(__file__).resolve().parents[1] / "docs"
FIG = DOC / "figures"
FIG.mkdir(exist_ok=True)
INK, MUTED, GRID = "#142d41", "#456074", "#dfe8ed"
BLUE, TEAL, AMBER, GREY = "#2b62b1", "#007e76", "#b95720", "#62778b"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.spines.left": False, "axes.spines.bottom": False,
                     "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED,
                     "xtick.major.size": 0, "ytick.major.size": 0})

def load(name):
    with (DOC / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

rows = load("npu_profile.csv")
soc = {(int(r["N"]), int(r["D"]), int(r["gap"]), r["mode"]): r for r in rows}
assert len(rows) == len(soc) == 60
raw = (DOC / "npu_acceptance.txt").read_text(encoding="utf-8")
count, total = re.search(r"dimension=8x8 cases=(\d+) software=\d+ hardware=(\d+)", raw).groups()
old = int(total) / int(count)

def cycles(n, mode, gap=0):
    row = soc[n, 8, gap, mode]
    value = float(row["cycles"])
    assert np.isclose(value * float(row["speedup_mmio"]), old)
    return value

def page(index, title, note, h=5.4):
    fig = plt.figure(figsize=(12, h), facecolor="white")
    fig.text(.045, .918, "TINY RISC-V    /    INT8 GEMM", color=TEAL, weight="bold", size=10)
    fig.text(.955, .918, f"EXPERIMENT   {index:02d}   /   03", ha="right", color=MUTED, size=10)
    fig.text(.045, .817, title, weight="bold", size=20)
    fig.text(.045, .747, note, color=MUTED, size=11.4)
    return fig

def finish(fig, name, note):
    fig.text(.045, .05, note, color=MUTED, size=10)
    fig.savefig(FIG / (name + ".png"), dpi=220, metadata={"Software": "Matplotlib"})
    plt.close(fig)

def ablation():
    f = page(1, "Measured speedup at two matrix sizes",
             "Eight paired inputs   /   No added RAM stalls   /   DMA input is already packed", 6.4)
    count4,total4 = re.search(r"dimension=4x4 cases=(\d+) software=\d+ hardware=(\d+)", raw).groups()
    old4 = int(total4)/int(count4)
    task4 = [old4] + [float(soc[4,4,0,m]["cycles"]) for m in ("single","ping")]
    task8 = [old, cycles(4, "single"), cycles(4, "ping"), cycles(8, "ping")]
    panels = [
        ([.17,.23,.23,.39], "4 × 4 task  /  4 × 4 array", task4,
         ["MMIO","Single bank","Ping-pong"],old4,430),
        ([.65,.23,.23,.39], "8 × 8 task  /  array shown", task8,
         ["MMIO · 4 × 4","Single · 4 × 4","Ping-pong · 4 × 4","Native · 8 × 8"],old,2900)]
    for rect,title,times,labels,base,limit in panels:
        ax=f.add_axes(rect)
        ax.set_title(title,weight="bold",size=11,pad=19)
        colors=[GREY,BLUE,TEAL,INK][:len(times)]
        ax.set_axisbelow(True)
        ax.grid(axis="x",color=GRID)
        ax.barh(range(len(times)),times,color=colors,height=.48)
        ax.set(yticks=range(len(times)),yticklabels=labels,
               ylim=(len(times)-.48,-.48),xlim=(0,limit))
        ax.tick_params(axis="y",pad=10,labelsize=10.5,colors=INK)
        ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.set_xlabel("Cycles",labelpad=7)
        for i,t in enumerate(times):
            ax.text(t+limit*.025,i,f"{t:,.0f}",va="center",weight="bold",size=10.5)
            ax.text(limit*1.05,i,f"{base/t:.2f}×",color=colors[i],va="center",
                    weight="bold",size=11,clip_on=False)
    finish(f,"ablation_speedup",
           "One tile: single and ping-pong tie.  Native 8 × 8 also removes cross-tile software reduction.")

def layout():
    f = page(2, "Data layout changes the outcome",
             "8 × 8 matrix product   /   4 × 4 array   /   Ping-pong enabled   /   No added RAM stalls", 5.1)
    gather, packed = cycles(4, "gather-ping"), cycles(4, "ping")
    ax = f.add_axes([.232, .25, .56, .40])
    ax.set_axisbelow(True)
    ax.grid(axis="x", color=GRID)
    t = [old, gather, packed]
    ax.barh(range(3), t, color=[GREY, AMBER, TEAL], height=.50)
    ax.set(yticks=range(3), yticklabels=["Original MMIO","DMA · old stride","DMA · packed"],
           xlim=(0,2550), ylim=(2.5,-.5), xticks=[0, 500, 1000, 1500, 2000, 2500])
    ax.tick_params(axis="y", pad=10, labelsize=12, colors=INK)
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.axvline(old, color=INK, ls=(0,(3,3)), lw=1.1)
    for i, v in enumerate(t):
        ax.text(v-52, i, f"{v:,.0f}", color="white", va="center", ha="right", weight="bold", size=13)
        label = "Baseline" if not i else f"{v-old:+,.0f} cycles"
        ax.text(2650, i, label, va="center", color=[GREY, AMBER, TEAL][i], weight="bold", size=12.5)
    f.text(.232, .668, "END-TO-END CYCLES", color=MUTED, size=9, weight="bold")
    f.text(.814, .668, "CHANGE", color=MUTED, size=9, weight="bold")
    finish(f, "layout_impact", f"Gathering inputs and scattering outputs adds {gather-packed:,.0f} cycles. Both DMA runs use the same hardware and input values.")

def pressure():
    data = load("axi_random.csv")
    assert len(data) == 9 * 64 * 2
    f = page(3, "Latency under AXI backpressure",
             "4 × 4 array   /   Distinct measurement windows   /   Vertical axes show cycles", 6.25)
    left, right = [f.add_axes([x, .235, .387, .36]) for x in (.096, .584)]
    for ax, title in [(left, "Random stalls  ·  two tile products"),
                      (right, "Fixed stalls  ·  8 × 8 SoC task")]:
        ax.set_title(title, loc="left", weight="bold", size=12, pad=13)
        ax.grid(axis="y", color=GRID)
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.tick_params(pad=6, labelsize=10)
    xs = np.arange(9)
    for mode, color, marker, title in (("single", BLUE, "o", "Single bank"),
                                       ("ping", TEAL, "s", "Ping-pong")):
        q = []
        for gap in xs:
            batch = [r for r in data if r["mode"] == mode and int(r["limit"]) == gap]
            assert {int(r["seed"]) for r in batch} == set(range(0x4100, 0x4140))
            q.append(np.percentile([int(r["cycles"]) for r in batch], [10, 50, 90]))
        low, mid, high = np.array(q).T
        left.fill_between(xs, low, high, color=color, alpha=.13, linewidth=0)
        left.plot(xs, mid, color=color, marker=marker, label=title, lw=2.2, ms=5)
        gaps = [0,4,8]
        right.plot(gaps, [cycles(4,mode,g) for g in gaps], color=color, marker=marker, lw=2.2, ms=6)
    left.set(xticks=xs, ylim=(0,350), yticks=range(0,351,50))
    right.set(xticks=[0,4,8], ylim=(0,4000), yticks=range(0,4001,1000))
    left.set_xlabel("Upper bound g of uniform 0–g stalls", labelpad=8)
    right.set_xlabel("Extra cycles per data beat", labelpad=8)
    f.legend(*left.get_legend_handles_labels(), loc="center left", bbox_to_anchor=(.036,.69),
             frameon=False, ncol=2, fontsize=10.5)
    finish(f, "axi_backpressure",
           "Left: median and 10th–90th percentiles over 64 paired seeds, first command to IRQ.   Right: firmware timing, three measured points.")
if __name__ == "__main__":
    ablation()
    layout()
    pressure()
