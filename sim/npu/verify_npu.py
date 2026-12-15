"""Drive the INT8 NPU with deterministic vectors and verify raw INT32 results."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SEED = 0x51A70


def run_tool(args, wsl):
    if wsl:
        args = ['wsl.exe', '-d', wsl, '--cd', HERE.as_posix(), '--exec', *args]
    result = subprocess.run(
        args,
        cwd=HERE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding='utf-8',
        errors='replace',
        timeout=60,
    )
    if result.stdout:
        print(result.stdout, end='')
    if result.returncode:
        raise ValueError(f'{args}: exited with status {result.returncode}')
    return result.stdout


def make_inputs(rng, size, cases):
    inputs = rng.integers(-128, 128, size=(cases, 2, size, size), dtype=np.int16).astype(np.int8)
    # Guarantee exact limits, zero and mixed-sign products in both operands.
    inputs[0, 0].flat[:4] = (-128, 0, 127, -1)
    inputs[0, 1].flat[:4] = (-128, 127, 0, 1)
    return inputs


def write_vectors(path, inputs):
    with path.open('w', encoding='ascii', newline='\n') as output:
        for pair in inputs:
            for matrix in pair:
                # Nonzero padding exercises the partially filled last word at N=3.
                packed = matrix.tobytes() + b'\xa5' * (-matrix.size % 4)
                for offset in range(0, len(packed), 4):
                    word = int.from_bytes(packed[offset:offset + 4], 'little')
                    output.write(f'{word:08x}\n')


def verify_results(path, inputs, size):
    words = [int(line, 16) for line in path.read_text(encoding='ascii').splitlines()]
    expected = inputs[:, 0].astype(np.int32) @ inputs[:, 1].astype(np.int32)
    if len(words) != expected.size:
        raise ValueError(f'N={size}: expected {expected.size} results, got {len(words)}')

    actual_bits = np.asarray(words, dtype=np.uint32).reshape(expected.shape)
    expected_bits = expected.view(np.uint32)
    if not np.array_equal(actual_bits, expected_bits):
        case_id, row, col = np.argwhere(actual_bits != expected_bits)[0]
        raise ValueError(
            f'N={size} case={case_id} C[{row},{col}]: '
            f'RTL=0x{actual_bits[case_id, row, col]:08x}, NumPy=0x{expected_bits[case_id, row, col]:08x}'
        )
    print(f'NPU_GOLDEN_PASS: {len(inputs)}/{len(inputs)} {size}x{size} cases, '
          f'{expected.size}/{expected.size} INT32 words bit-identical')


def verify(rng, size, cases, wsl):
    inputs = make_inputs(rng, size, cases)
    negatives = np.count_nonzero(inputs < 0)
    zeros = np.count_nonzero(inputs == 0)
    print(f'NPU_INPUT_COVERAGE: N={size} cases={cases} min={inputs.min()} max={inputs.max()} '
          f'negative={negatives} zero={zeros}')

    with tempfile.TemporaryDirectory(prefix='npu_verify_', dir=HERE) as tmp:
        scratch = Path(tmp)
        write_vectors(scratch / 'vectors.hex', inputs)
        rtl = REPO / 'rtl/perips/npu'
        sources = sorted(rtl.glob('*.v'))
        if not sources:
            raise ValueError(f'no Verilog files found in {rtl}')
        relative_sources = [f'../../{path.relative_to(REPO).as_posix()}'
                            for path in [HERE / 'npu_mmio_tb.v', *sources]]
        sim = f'{scratch.name}/npu_mmio_tb.vvp'
        run_tool([
            'iverilog', '-g2012', '-s', 'npu_mmio_tb',
            '-P', f'npu_mmio_tb.N={size}', '-P', f'npu_mmio_tb.TEST_CASES={cases}',
            '-I', '../../rtl/core', '-I', '../../rtl/perips/npu',
            '-o', sim, *relative_sources,
        ], wsl)
        log = run_tool([
            'vvp', '-N', sim,
            f'+vectors={scratch.name}/vectors.hex', f'+results={scratch.name}/results.hex',
        ], wsl)
        if 'NPU_MMIO_PASS:' not in log:
            raise ValueError('Icarus did not reach the MMIO test completion marker')
        verify_results(scratch / 'results.hex', inputs, size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wsl', metavar='DISTRO', help='run Icarus inside this WSL distro')
    args = parser.parse_args()
    if args.wsl and os.name != 'nt':
        parser.error('--wsl is for Windows Python; invoke without it from Linux')

    print(f'NPU_GOLDEN_MODEL: numpy={np.__version__} seed=0x{SEED:x}')
    rng = np.random.default_rng(SEED)
    try:
        verify(rng, 4, 100, args.wsl)
        verify(rng, 3, 4, args.wsl)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'NPU_GOLDEN_FAIL: {error}\n')


if __name__ == '__main__':
    main()
