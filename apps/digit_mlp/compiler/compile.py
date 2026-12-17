"""Lower the 64x32x10 network to compact 8x8 tiles and paired DMA commands."""
from pathlib import Path
import numpy as np

BUILD = Path(__file__).resolve().parents[1] / 'build'
T = 8
PAGE = 72
POOL_WORDS = 2048


def tiles(matrix):
    rows, cols = matrix.shape
    padded = np.pad(matrix, ((0, -rows % T), (0, -cols % T)))
    # (outer row, outer column, inner row, inner column), no intra-tile stride.
    return np.ascontiguousarray(padded.reshape(padded.shape[0]//T, T, -1, T).transpose(0, 2, 1, 3))


def words(block):
    assert block.dtype == np.int8 and block.size % 64 == 0
    return np.ascontiguousarray(block).view('<u4').reshape(-1, 16).tolist()


def array(name, rows):
    n = len(rows[0])
    values = ',\n'.join('    {' + ','.join(f'0x{x:08x}u' for x in row) + '}' for row in rows)
    return f'static const uint32_t {name}[][{n}] __attribute__((aligned(64))) = {{\n{values}\n}};\n'


def layout():
    base = {}
    pos = 0
    # Word offsets in the single shared 8 KiB DMA pool. C0 and C1 are
    # the only partial products live across one interrupt.
    for name, size in [('W1', 512), ('W2', 128), ('X', 128), ('H', 64),
                       ('C0', 64), ('C1', 64), ('Z1', 256), ('Z2', 128), ('Q', 32)]:
        assert pos % 16 == 0 and pos + size <= POOL_WORDS
        base[name] = pos
        pos += size
    return base


def schedule(base, a, w, blocks, outputs):
    def load(j, k, bank):
        x = base[a] + k * 16
        y = base[w] + (j * blocks + k) * 16
        assert x + 16 <= POOL_WORDS and y + 16 <= POOL_WORDS
        return (bank << 29) | (x << 11) | y

    assert blocks % 2 == 0
    # One FENCE with a dynamic token follows each row. 6 + 1 <= FIFO depth 8.
    return [[load(j, k, 0), 0x40000000, load(j, k+1, 1), 0x80000000 | base['C0'],
             0x60000000, 0xa0000000 | base['C1']]
            for j in range(outputs) for k in range(0, blocks, 2)]


def main():
    base = layout()
    header = ['#pragma once', '#include <stdint.h>', f'#define PAGE_IMAGES {PAGE}u']
    header += [f'#define OFF_{k} {v}u' for k, v in base.items()]
    sv = [f'localparam int BASE_{k} = {1024+base[k]};' for k in ('Z1','H','Z2','Q')]
    sv += [f'localparam int PAGE_IMAGES = {PAGE};']
    (BUILD/'layout.svh').write_text('\n'.join(sv) + '\n')
    with np.load(BUILD/'model.npz') as m:
        for i, (inputs, outputs, src) in enumerate([(64,32,'X'), (32,10,'H')], 1):
            w = m[f'w{i}']
            assert w.shape == (inputs, outputs)
            # B is output-block major, then K-block. The array sees row-major 8x8.
            packed = tiles(w).transpose(1, 0, 2, 3)
            ct, kt = packed.shape[:2]
            bias = np.pad(m[f'b{i}'], (0, ct*T-outputs))
            header += [array(f'weight{i}', words(packed)),
                       f'static const int32_t bias{i}[{ct*T}] = {{' + ','.join(map(str, bias)) + '};',
                       f'#define MULT{i} {int(m[f"m{i}"])}', f'#define SHIFT{i} {int(m[f"s{i}"])}',
                       array(f'plan{i}', schedule(base, src, f'W{i}', kt, ct))]
    (BUILD/'network.h').write_text('\n'.join(header) + '\n')
    with np.load(BUILD/'dataset.npz') as d:
        images = d['x']
    assert images.shape == (360,64) and len(images) % PAGE == PAGE % T == 0
    for page in range(len(images) // PAGE):
        packed = tiles(images[page*PAGE:(page+1)*PAGE])
        (BUILD/f'images{page}.h').write_text(array('images', words(packed)))
    print(f'LAYOUT_PASS pages={len(images)//PAGE} rows={PAGE} tiles=32+8 pairs=16+4 offsets={base}')


if __name__ == '__main__':
    main()
