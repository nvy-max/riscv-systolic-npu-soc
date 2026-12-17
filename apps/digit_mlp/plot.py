"""Render the verified RTL results. All sample labels come from the NPU log."""
from pathlib import Path
import csv
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import StrMethodFormatter

HERE = Path(__file__).resolve().parent
B = HERE/'build'
FIG = HERE.parents[1]/'docs/figures'
NAVY, SUB, TEAL, RUST = '#102f45', '#47647a', '#007e76', '#b64a1b'
GRID, SKY = '#d8e4ec', '#edf3f7'
plt.rcParams.update({'font.family':'DejaVu Sans', 'font.size':11, 'text.color':NAVY,
                     'axes.labelcolor':SUB, 'xtick.color':SUB, 'ytick.color':SUB,
                     'axes.spines.top':False,'axes.spines.right':False,
                     'axes.spines.left':False,'axes.spines.bottom':False,
                     'xtick.major.size':0,'ytick.major.size':0})


def sheet(num, title, sub, height):
    f = plt.figure(figsize=(13,height),facecolor='white')
    f.text(.048,.937,'TINY RISC-V    /    DIGITS     +     INT8 MLP',weight='bold',color=TEAL,size=10)
    f.text(.952,.937,f'SoC SIMULATION     /     0{num}',ha='right',color=SUB,size=10)
    f.text(.048,.851,title,weight='bold',size=22)
    f.text(.048,.799,sub,color=SUB,size=11.5)
    return f


def finish(f, filename):
    FIG.mkdir(parents=True,exist_ok=True)
    f.savefig(FIG/filename,dpi=220,metadata={'Software':'Matplotlib'})
    plt.close(f)


def accuracy():
    with (B/'predictions.csv').open() as source:
        rows = [r for r in csv.DictReader(source) if r['engine']=='npu' and r['batch']=='8']
    with np.load(B/'dataset.npz') as data:
        ids = [int(r['index']) for r in rows]
        images = data['x'][ids].reshape(-1,8,8)
        assert np.array_equal(data['test'][ids], [int(r['dataset_id']) for r in rows])
        assert np.array_equal(data['y'][ids], [int(r['true']) for r in rows])
    truth, guess = (np.array([int(r[key]) for r in rows]) for key in ('true','pred'))
    mat = np.zeros((10,10),dtype=int)
    np.add.at(mat,(truth,guess),1)
    hits = mat.trace()
    f = sheet(1,f'{100*hits/len(rows):.2f}% accuracy on held-out handwritten digits',
              f'{hits} of {len(rows)} correct     /     8 × 8 NPU, batch 8     /     64 → 32 → 10 classes     /     INT32 logit argmax',7.9)
    f.text(.089,.703,'Confusion matrix',size=14,weight='bold')
    f.text(.528,.703,'Test images',size=14,weight='bold')
    f.text(.95,.703,'True → predicted',size=10.5,ha='right',color=SUB)
    ax = f.add_axes([.080,.152,.33,.515])
    cmap = LinearSegmentedColormap.from_list('confidence',[SKY,'#39a99d','#006961'])
    ax.imshow(np.diag(np.diag(mat)),cmap=cmap,vmin=0,vmax=mat.max())
    ax.set(xticks=range(10),yticks=range(10))
    ax.set_xlabel('Predicted class',labelpad=8)
    ax.set_ylabel('True class',labelpad=9)
    ax.set_xticks(np.arange(-.5,10),minor=True)
    ax.set_yticks(np.arange(-.5,10),minor=True)
    ax.grid(which='minor',color='white',lw=1.25)
    ax.tick_params(which='minor',length=0)
    ax.tick_params(which='major',pad=6)
    for (r,c), n in np.ndenumerate(mat):
        if not n:
            continue
        if r!=c:
            ax.add_patch(plt.Rectangle((c-.48,r-.48),.96,.96,color='#fbe0ce',lw=0))
        ax.text(c,r,str(n),weight='bold',ha='center',va='center',
                color='white' if r==c else RUST,size=11)
    good = [np.flatnonzero((truth==c)&(guess==c))[0] for c in range(10)]
    fail = np.flatnonzero(truth!=guess)
    chosen = good + list(fail[:5])
    for idx,i in enumerate(chosen):
        r,c = divmod(idx,5)
        left,top = .529+c*.087,.654-r*.184
        tile = f.add_axes([left,top-.103,.063,.103])
        tile.imshow(images[i],interpolation='nearest',cmap='gray',vmin=0,vmax=16)
        tile.axis('off')
        f.text(left+.0315,top-.136,f'{truth[i]} → {guess[i]}',ha='center',
               color=RUST if truth[i]!=guess[i] else TEAL,weight='bold',size=11.5)
        f.text(left+.0315,top-.158,f"#{rows[i]['dataset_id']}",ha='center',color=SUB,size=8.2)
    f.text(.048,.032,'Blank cells indicate zero.   Samples show the first correct example per class and the first five errors in test order.   # denotes dataset index.',
           size=9.4,color=SUB)
    finish(f,'e2e_digit_accuracy_samples.png')


def performance():
    with (B/'summary.csv').open() as source:
        rows = list(csv.DictReader(source))
    assert [(r['engine'],int(r['batch'])) for r in rows]==[('cpu',1),('npu',1),('cpu',8),('npu',8)]
    f = sheet(2,'Batching amortizes DMA and interrupt overhead',
              'Mean cycles per image    /    Same 360 inputs per configuration    /    Lower is better    /    Speedup vs. CPU at matching batch size',7.1)
    ax = f.add_axes([.163,.32,.634,.34])
    colors = ['#9badbf','#244f86','#0b9285','#6392d2','#d1782c']
    keys = ['input','fc1','hidden','fc2','classify']
    ys = [3.4,2.4,1,0]
    starts = np.zeros(4)
    for col,k,label in zip(colors,keys,['Input staging','Linear 1','Bias + ReLU + INT8','Linear 2','Output + argmax']):
        vals = np.array([float(r[k]) for r in rows])
        ax.barh(ys,vals,left=starts,height=.67,color=col,label=label)
        starts += vals
    ax.set_axisbelow(True)
    ax.grid(axis='x',color=GRID,lw=.7)
    ax.set(xlim=(0,16800),ylim=(-.6,4),xticks=np.arange(0,15001,3000),
           yticks=ys,yticklabels=['B1   ·   CPU','B1   ·   NPU','B8   ·   CPU','B8   ·   NPU'])
    ax.tick_params(axis='y',labelsize=11,pad=11,colors=NAVY)
    ax.tick_params(axis='x',labelsize=10,pad=6)
    ax.xaxis.set_major_formatter(StrMethodFormatter('{x:,.0f}'))
    for i,(y,row) in enumerate(zip(ys,rows)):
        ax.text(starts[i]+200,y,f'{starts[i]:,.0f}',va='center',color=NAVY,weight='bold',size=11.5)
        ratio=float(row['speedup'])
        ax.text(18400,y,f'{ratio:.2f}×',va='center',color=SUB if i%2==0 else TEAL,
                weight='bold',size=14)
    f.legend(*ax.get_legend_handles_labels(),loc='center left',bbox_to_anchor=(.04,.728),
             ncol=5,frameon=False,fontsize=10.6,handlelength=1.25,columnspacing=1.7)
    f.add_artist(plt.Line2D([.048,.95],[.24,.24],transform=f.transFigure,color=GRID))
    for left,title,key in zip([.052,.36,.668],['IRQ count / image','DMA data beats / image','Array cycles / image'],
                              ['irq','beats','mac']):
        f.text(left,.18,title,color=SUB,size=10.5)
        a,b = (float(rows[i][key]) for i in (1,3))
        f.text(left,.115,f'{a:,.0f}   →   {b:,.1f}'.removesuffix('.0'),size=17,weight='bold')
    f.text(.048,.04,'NPU counters above compare batch 1 → 8.   Linear stages include scheduling, DMA, interrupt handling and partial-sum reduction on the NPU path.',
           color=SUB,size=9.4)
    finish(f,'e2e_batch_speedup.png')


if __name__ == '__main__':
    accuracy()
    performance()
