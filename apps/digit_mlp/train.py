"""Train on digits only. Freeze a symmetric INT8 model using train-only PTQ."""
from pathlib import Path
import json

import numpy as np
import sklearn
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split
import torch
from torch import nn

OUT = Path(__file__).resolve().parent / 'build'
SEED = 20261216
EPOCHS = 80


def quantize(layer, in_scale, out_scale, bound):
    w = layer.weight.detach().numpy().T
    sw = np.abs(w).max() / 127
    qw = np.rint(w / sw).clip(-127, 127).astype(np.int8)
    bias = np.rint(layer.bias.detach().numpy() / (in_scale * sw)).astype(np.int32)
    # Prove even the most pessimistic dot product and rounding fit RV32 mul/add.
    peak = int((np.abs(qw.astype(np.int64)).sum(0) * bound + np.abs(bias)).max())
    ratio = in_scale * sw / out_scale
    for shift in range(24, 0, -1):
        mult = round(float(ratio) * (1 << shift))
        if 0 < mult and peak * mult + (1 << (shift-1)) < 2**31:
            break
    else:
        raise ValueError('No safe multiplier')
    return qw, bias, dict(weight_scale=float(sw), input_scale=float(in_scale),
                          output_scale=float(out_scale), mult=mult, shift=shift,
                          abs_acc_bound=peak, abs_scaled_bound=peak*mult + (1 << (shift-1)))


def main():
    torch.set_num_threads(1)
    torch.manual_seed(SEED)
    torch.use_deterministic_algorithms(True)
    torch.set_default_dtype(torch.float64)
    data, labels = load_digits(return_X_y=True)
    train, test = train_test_split(np.arange(len(labels)), test_size=360,
                                   stratify=labels, random_state=SEED)
    assert len(train) == 1437 and not set(train) & set(test)
    x = torch.tensor(data[train] / 16)
    y = torch.tensor(labels[train], dtype=torch.long)
    net = nn.Sequential(nn.Linear(64, 32), nn.ReLU(), nn.Linear(32, 10))
    opt = torch.optim.Adam(net.parameters(), lr=0.005, weight_decay=0.0001)
    for _ in range(EPOCHS):
        for idx in torch.randperm(len(y)).split(64):
            opt.zero_grad(set_to_none=True)
            loss = nn.functional.cross_entropy(net(x[idx]), y[idx])
            loss.backward()
            opt.step()
    with torch.no_grad():
        h = net[:2](x)
        logits = net[2](h)
        sh = float(h.max()) / 127
        so = float(logits.abs().max()) / 127
    w1, b1, q1 = quantize(net[0], 1/16, sh, 16)
    w2, b2, q2 = quantize(net[2], sh, so, 127)
    OUT.mkdir(exist_ok=True)
    np.savez(OUT/'model.npz', w1=w1, b1=b1, w2=w2, b2=b2,
             m1=q1['mult'], s1=q1['shift'], m2=q2['mult'], s2=q2['shift'])
    np.savez(OUT/'dataset.npz', train=train, test=test,
             x=data[test].astype(np.int8), y=labels[test].astype(np.int32))
    meta = dict(seed=SEED, epochs=EPOCHS, train=len(train), test=len(test),
                torch=str(torch.__version__), sklearn=sklearn.__version__, numpy=np.__version__,
                first=q1, second=q2)
    (OUT/'ptq.json').write_text(json.dumps(meta, indent=2) + '\n')
    print('PTQ_READY', json.dumps(meta))


if __name__ == '__main__':
    main()
