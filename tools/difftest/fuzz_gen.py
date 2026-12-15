"""Generate reproducible, terminating RV32IM assembly for TinyRISC-V DiffTest."""

import argparse
from pathlib import Path
import random


DEFAULT_BLOCKS = 24
MAX_BLOCKS = 128
REGISTERS = tuple(f'x{number}' for number in range(1, 26))
OPERANDS = ('x0', *REGISTERS)
REG_ALU = ('add', 'sub', 'and', 'or', 'xor', 'slt', 'sltu', 'sll', 'srl', 'sra')
IMM_ALU = ('addi', 'andi', 'ori', 'xori', 'slti', 'sltiu')
IMM_SHIFTS = ('slli', 'srli', 'srai')
M_OPS = ('mul', 'mulh', 'mulhsu', 'mulhu', 'div', 'divu', 'rem', 'remu')
BRANCHES = {
    # Each pair describes a taken case and a fall-through case, respectively.
    'beq': ((7, 7), (7, -3)),
    'bne': ((7, -3), (7, 7)),
    'blt': ((-3, 7), (7, -3)),
    'bge': ((7, -3), (-3, 7)),
    'bltu': ((7, -3), (-3, 7)),
    'bgeu': ((-3, 7), (7, -3)),
}
HEADER = (
    '.option norvc',
    '.option norelax',
    '.section .text, "ax", @progbits',
    '.balign 4',
    '.globl _start',
    '_start:',
)


def _reg_op(rng, op):
    rd = rng.choice(REGISTERS)
    return f'{op} {rd}, {rng.choice(OPERANDS)}, {rng.choice(OPERANDS)}'


def _imm_op(rng, op, rd=None, rs=None):
    if rd is None:
        rd = rng.choice(REGISTERS)
    if rs is None:
        rs = rng.choice(OPERANDS)
    if op in IMM_SHIFTS:
        imm = rng.choice((0, 31, rng.randrange(32)))
    else:
        imm = rng.choice((-2048, 2047, rng.randrange(-2048, 2048)))
    return f'{op} {rd}, {rs}, {imm}'


def _branch(rng, label, op, taken):
    left, right = BRANCHES[op][0 if taken else 1]
    rd = rng.choice(REGISTERS)
    lines = [f'addi x29, x0, {left}', f'addi x30, x0, {right}', f'{op} x29, x30, {label}']
    if taken:
        lines.extend(('addi x31, x31, 1', 'addi x31, x31, 1', f'{label}:'))
    else:
        lines.extend((f'addi {rd}, {rd}, 1', f'jal x0, {label}_join', f'{label}:',
                      'addi x31, x31, 1', f'{label}_join:'))
    return lines


def _jump(rng, label):
    direct_link = rng.choice(REGISTERS)
    indirect_link = rng.choice((*REGISTERS, 'x29'))
    rd = rng.choice(REGISTERS)
    displacement = rng.choice((-1024, -12, 0, 4, 1024))
    return [
        f'jal {direct_link}, {label}_direct',
        'addi x31, x31, 1',
        'addi x31, x31, 1',
        f'{label}_direct:',
        f'addi {rd}, {direct_link}, 0',
        f'lla x29, {label}_indirect',
        f'addi x29, x29, {-displacement}',
        f'jalr {indirect_link}, {displacement}(x29)',
        'addi x31, x31, 1',
        'addi x31, x31, 1',
        f'{label}_indirect:',
        f'xor {rd}, {rd}, {indirect_link}',
    ]


def _loop(rng, label):
    rd = rng.choice(REGISTERS)
    count = rng.randint(2, 5)
    return [
        f'addi x30, x0, {count}',
        f'{label}:',
        _imm_op(rng, rng.choice(IMM_ALU), rd=rd, rs=rd),
        'addi x30, x30, -1',
        f'bne x30, x0, {label}',
    ]


def _memory(rng):
    # x28 is 0x10000800. The entire word is initialized before subword writes.
    offset = rng.randrange(-2048, 2048, 4)
    byte_lane = rng.randrange(4)
    other_half = (1 - byte_lane // 2) * 2
    rd, src, temp = rng.sample(REGISTERS, 3)
    return [
        f'sw {src}, {offset}(x28)',
        f'xori {temp}, {src}, -1',
        f'sb {temp}, {offset + byte_lane}(x28)',
        f'sh {src}, {offset + other_half}(x28)',
        f'lb {rd}, {offset + byte_lane}(x28)',
        f'xor {temp}, {temp}, {rd}',
        f'lbu {rd}, {offset + byte_lane}(x28)',
        f'add {temp}, {temp}, {rd}',
        f'lh {rd}, {offset + other_half}(x28)',
        f'sub {temp}, {temp}, {rd}',
        f'lhu {rd}, {offset + other_half}(x28)',
        f'xor {temp}, {temp}, {rd}',
        f'lw {rd}, {offset}(x28)',
        f'add {temp}, {temp}, {rd}',
    ]


def _division_edges(rng):
    lines = ['lui x29, 0x80000', 'addi x30, x0, -1']
    for op in ('div', 'divu', 'rem', 'remu'):
        rd = rng.choice(REGISTERS)
        lines.extend((f'{op} {rd}, x29, x0', f'xori {rd}, {rd}, -1',
                      f'{op} {rd}, x29, x30', f'add {rd}, {rd}, x29'))
    return lines


def _alu_chain(rng):
    rd = rng.choice(REGISTERS)
    return [_imm_op(rng, rng.choice(IMM_ALU + IMM_SHIFTS), rd=rd, rs=rd),
            f'{rng.choice(REG_ALU)} {rd}, {rd}, {rng.choice(OPERANDS)}',
            f'{rng.choice(M_OPS)} {rd}, {rd}, {rng.choice(OPERANDS)}',
            f'{rng.choice(REG_ALU)} {rd}, {rd}, {rng.choice(OPERANDS)}']


def _assembly(lines):
    formatted = [line if line.startswith(('.', '#')) or line.endswith(':') else f'    {line}' for line in lines]
    return '\n'.join(formatted) + '\n'


def generate(seed: int, blocks: int = DEFAULT_BLOCKS) -> str:
    """Return assembly with deterministic coverage anchors and seeded mixed blocks."""
    if not 1 <= blocks <= MAX_BLOCKS:
        raise ValueError(f'blocks must be in [1, {MAX_BLOCKS}]')

    rng = random.Random(seed)
    lines = [f'# seed={seed} blocks={blocks}', *HEADER, 'li x28, 0x10000800']
    for register in REGISTERS:
        lines.append(f'li {register}, {rng.randint(-(1 << 31), (1 << 31) - 1)}')

    # Cover the integer and multiply/divide encodings in every program.
    alu_ops = [_reg_op(rng, op) for op in REG_ALU + M_OPS]
    alu_ops.extend(_imm_op(rng, op) for op in IMM_ALU + IMM_SHIFTS)
    rng.shuffle(alu_ops)
    lines.extend(alu_ops)
    lines.extend(('add x0, x1, x2', 'addi x0, x0, 0', 'auipc x25, 0', 'fence iorw, iorw'))
    lines.extend(_division_edges(rng))
    lines.extend(_memory(rng))
    for op in BRANCHES:
        for taken in (False, True):
            lines.extend(_branch(rng, f'.L_{op}_{int(taken)}', op, taken))

    lines.extend(_jump(rng, '.L_anchor_jump'))
    lines.extend(_loop(rng, '.L_anchor_loop'))

    for block in range(blocks):
        label = f'.L_rand_{block}'
        kind = rng.randrange(5)
        if kind == 0:
            lines.extend(_alu_chain(rng))
        elif kind == 1:
            lines.extend(_memory(rng))
        elif kind == 2:
            lines.extend(_branch(rng, label, rng.choice(tuple(BRANCHES)), rng.choice((False, True))))
        elif kind == 3:
            lines.extend(_jump(rng, label))
        else:
            lines.extend(_loop(rng, label))

    lines.extend((
        'bne x31, x0, .L_fail',
        'addi x27, x0, 1',
        'addi x26, x0, 1',
        '.L_stop:',
        'jal x0, .L_stop',
        '.L_fail:',
        'addi x26, x0, 1',
        '.L_fail_stop:',
        'jal x0, .L_fail_stop',
    ))
    return _assembly(lines)


def repro_jalr_lsb() -> str:
    """Jump through a tagged pointer. JALR must clear target bit zero."""
    return _assembly([
        *HEADER,
        'lla x5, .L_target',
        'ori x5, x5, 1',
        'jalr x6, 0(x5)',
        'addi x31, x0, 1',
        '.L_target:',
        'addi x27, x0, 1',
        'addi x26, x0, 1',
        '.L_stop:',
        'jal x0, .L_stop',
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=lambda text: int(text, 0), default=0)
    parser.add_argument('--blocks', type=int, default=DEFAULT_BLOCKS)
    parser.add_argument('--repro-jalr-lsb', action='store_true', help='emit the tagged-pointer JALR reproducer')
    parser.add_argument('-o', '--output', type=Path, help='write assembly here instead of stdout')
    args = parser.parse_args()
    try:
        assembly = repro_jalr_lsb() if args.repro_jalr_lsb else generate(args.seed, args.blocks)
    except ValueError as error:
        parser.error(str(error))
    if args.output is None:
        print(assembly, end='')
    else:
        args.output.write_text(assembly, encoding='ascii', newline='\n')


if __name__ == '__main__':
    main()
