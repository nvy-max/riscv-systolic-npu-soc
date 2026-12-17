"""Independent dense integer reference, no hardware packing or schedule."""
import json
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent / 'build'


def dense(a, weights, bias, mult, shift, relu):
    # Python integers are an independent oracle for all RV32 intermediates.
    acc, act = [], []
    offset = 1 << (shift - 1)
    for col, b in zip(zip(*weights), bias):
        value = sum(x * w for x, w in zip(a, col)) + b
        fixed = value * mult + offset
        assert -2**31 <= value < 2**31 and -2**31 <= fixed < 2**31
        acc.append(value)
        act.append(max(0 if relu else -128, min(127, fixed >> shift)))
    return acc, act


def main():
    with np.load(OUT/'model.npz') as model:
        layers = [[model[k+str(i)].tolist() for k in ('w','b','m','s')] for i in (1,2)]
    with np.load(OUT/'dataset.npz') as data:
        xs, ys, ids = [data[k].tolist() for k in ('x','y','test')]
    correct = correct8 = 0
    with (OUT/'golden.jsonl').open('w') as f:
        for i, (image, label, idx) in enumerate(zip(xs, ys, ids)):
            z1, h = dense(image, *layers[0], True)
            z2, q = dense(h, *layers[1], False)
            pred = max(range(10), key=z2.__getitem__)
            correct += int(label == pred)
            correct8 += int(label == max(range(10), key=q.__getitem__))
            record = dict(index=i, dataset_id=idx, true=label, pred=pred, hidden32=z1,
                          hidden8=h, logits32=z2 + [0]*6, logits8=q + [0]*6)
            f.write(json.dumps(record, separators=(',', ':')) + '\n')
    print(f'GOLDEN correct={correct}/{len(xs)} ({100*correct/len(xs):.3f}%) '
          f'int8_argmax={correct8}/{len(xs)}')
    if min(correct, correct8) * 100 <= 92 * len(xs):
        raise SystemExit('accuracy threshold not met')


if __name__ == '__main__':
    main()
