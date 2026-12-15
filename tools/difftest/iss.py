"""RV32IM reference model for the single-hart tinyriscv test environment."""

from dataclasses import dataclass
from operator import add, and_, or_, xor


MASK32 = 0xFFFF_FFFF
ROM_SIZE = 16 * 1024
RAM_BASE = 0x1000_0000
RAM_SIZE = 16 * 1024


def signed(value: int, bits: int = 32) -> int:
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def divide(dividend: int, divisor: int) -> tuple[int, int]:
    if divisor == 0:
        return MASK32, dividend
    quotient = abs(dividend) // abs(divisor)
    if (dividend < 0) != (divisor < 0):
        quotient = -quotient
    return quotient, dividend - quotient * divisor


@dataclass(frozen=True)
class Commit:
    pc: int
    instruction: int
    rd: int
    wdata: int
    mnemonic: str
    next_pc: int
    branch_taken: bool | None = None
    memory_address: int | None = None


class Trap(Exception):
    """A precise trap delivered to the caller acting as the execution environment."""

    def __init__(self, cause: str, pc: int, instruction: int | None = None, address: int | None = None):
        self.cause = cause
        self.pc = pc
        self.instruction = instruction
        self.address = address
        message = f'{cause} at pc=0x{pc:08x}'
        if instruction is not None:
            message += f' instruction=0x{instruction:08x}'
        if address is not None:
            message += f' address=0x{address:08x}'
        super().__init__(message)


_ALU = {
    0: ('add', add),
    1: ('sll', lambda a, b: a << (b & 31)),
    2: ('slt', lambda a, b: int(signed(a) < signed(b))),
    3: ('sltu', lambda a, b: int(a < b)),
    4: ('xor', xor),
    5: ('srl', lambda a, b: a >> (b & 31)),
    6: ('or', or_),
    7: ('and', and_),
}
_ALU_IMMEDIATE_MNEMONICS = ('addi', 'slli', 'slti', 'sltiu', 'xori', 'srli', 'ori', 'andi')

_BRANCHES = {
    0: ('beq', lambda a, b: a == b),
    1: ('bne', lambda a, b: a != b),
    4: ('blt', lambda a, b: signed(a) < signed(b)),
    5: ('bge', lambda a, b: signed(a) >= signed(b)),
    6: ('bltu', lambda a, b: a < b),
    7: ('bgeu', lambda a, b: a >= b),
}

_LOADS = {
    0: ('lb', 1, True),
    1: ('lh', 2, True),
    2: ('lw', 4, False),
    4: ('lbu', 1, False),
    5: ('lhu', 2, False),
}

_STORES = {0: ('sb', 1), 1: ('sh', 2), 2: ('sw', 4)}
_M_OPS = ('mul', 'mulh', 'mulhsu', 'mulhu', 'div', 'divu', 'rem', 'remu')


def m_result(funct3: int, left: int, right: int) -> int:
    if funct3 == 0:
        return left * right
    if funct3 == 1:
        return (signed(left) * signed(right)) >> 32
    if funct3 == 2:
        return (signed(left) * right) >> 32
    if funct3 == 3:
        return (left * right) >> 32
    if funct3 in (4, 6):
        left, right = signed(left), signed(right)
    quotient, remainder = divide(left, right)
    return quotient if funct3 < 6 else remainder


class RV32IM:
    """Run RV32I, M and FENCE.I with a writable ROM and RAM.

    This execution environment initializes memory to zero, faults on misaligned
    accesses, and reports traps to its caller. It has no privileged state or
    MMIO. Instruction fetch sees committed stores directly in the shared memory.
    """

    def __init__(self, image: bytes):
        if len(image) > ROM_SIZE:
            raise ValueError(f'image is {len(image)} bytes, ROM capacity is {ROM_SIZE}')
        self.pc = 0
        self.regs = [0] * 32
        self.rom = bytearray(ROM_SIZE)
        self.rom[:len(image)] = image
        self.ram = bytearray(RAM_SIZE)

    def _location(self, address: int, size: int, kind: str, instruction: int | None) -> tuple[bytearray, int]:
        if address % size:
            raise Trap(f'{kind}-address-misaligned', self.pc, instruction, address)
        if 0 <= address <= ROM_SIZE - size:
            return self.rom, address
        if RAM_BASE <= address <= RAM_BASE + RAM_SIZE - size:
            return self.ram, address - RAM_BASE
        raise Trap(f'{kind}-access-fault', self.pc, instruction, address)

    def _read(self, address: int, size: int, kind: str, instruction: int | None = None) -> int:
        memory, offset = self._location(address, size, kind, instruction)
        return int.from_bytes(memory[offset:offset + size], 'little')

    def _integer_result(self, instruction: int, funct3: int, funct7: int, left: int, right: int) -> tuple[str, int]:
        immediate = (instruction & 0x7f) == 0x13
        if not immediate and funct7 == 1:
            return _M_OPS[funct3], m_result(funct3, left, right)

        if immediate:
            if funct3 in (1, 5) and funct7 not in ((0,) if funct3 == 1 else (0, 0x20)):
                raise Trap('illegal-instruction', self.pc, instruction)
            right = signed(instruction >> 20, 12) & MASK32
        elif funct7 not in ((0, 0x20) if funct3 in (0, 5) else (0,)):
            raise Trap('illegal-instruction', self.pc, instruction)

        if funct3 == 5 and funct7 == 0x20:
            return ('srai' if immediate else 'sra'), signed(left) >> (right & 31)
        if not immediate and funct3 == 0 and funct7 == 0x20:
            return 'sub', left - right

        mnemonic, calculate = _ALU[funct3]
        return (_ALU_IMMEDIATE_MNEMONICS[funct3] if immediate else mnemonic), calculate(left, right)

    def step(self) -> Commit:
        pc = self.pc
        instruction = self._read(pc, 4, 'instruction')
        op = instruction & 0x7f
        rd = (instruction >> 7) & 31
        funct3 = (instruction >> 12) & 7
        left = self.regs[(instruction >> 15) & 31]
        right = self.regs[(instruction >> 20) & 31]
        funct7 = instruction >> 25
        next_pc = (pc + 4) & MASK32
        value = None
        branch_taken = None
        memory_address = None

        if op == 0x37:
            mnemonic, value = 'lui', instruction & 0xfffff000
        elif op == 0x17:
            mnemonic, value = 'auipc', pc + (instruction & 0xfffff000)
        elif op == 0x6f:
            immediate = ((instruction >> 31) << 20) | (instruction & 0xff000)
            immediate |= ((instruction >> 20) & 1) << 11 | ((instruction >> 21) & 0x3ff) << 1
            mnemonic, value = 'jal', next_pc
            next_pc = pc + signed(immediate, 21)
        elif op == 0x67 and funct3 == 0:
            mnemonic, value = 'jalr', next_pc
            next_pc = (left + signed(instruction >> 20, 12)) & ~1
        elif op == 0x63 and funct3 in _BRANCHES:
            mnemonic, condition = _BRANCHES[funct3]
            branch_taken = condition(left, right)
            if branch_taken:
                immediate = ((instruction >> 31) << 12) | ((instruction & 0x80) << 4)
                immediate |= ((instruction >> 25) & 0x3f) << 5 | ((instruction >> 8) & 0xf) << 1
                next_pc = pc + signed(immediate, 13)
        elif op == 0x03 and funct3 in _LOADS:
            mnemonic, size, extend = _LOADS[funct3]
            memory_address = (left + signed(instruction >> 20, 12)) & MASK32
            value = self._read(memory_address, size, 'load', instruction)
            if extend:
                value = signed(value, size * 8)
        elif op == 0x23 and funct3 in _STORES:
            mnemonic, size = _STORES[funct3]
            immediate = (funct7 << 5) | rd
            memory_address = (left + signed(immediate, 12)) & MASK32
            memory, offset = self._location(memory_address, size, 'store', instruction)
            memory[offset:offset + size] = right.to_bytes(4, 'little')[:size]
        elif op in (0x13, 0x33):
            mnemonic, value = self._integer_result(instruction, funct3, funct7, left, right)
        elif op == 0x0f and funct3 in (0, 1):
            mnemonic = 'fence' if funct3 == 0 else 'fence.i'
        elif instruction in (0x00000073, 0x00100073):
            raise Trap('ecall' if instruction == 0x00000073 else 'ebreak', pc, instruction)
        else:
            raise Trap('illegal-instruction', pc, instruction)

        next_pc &= MASK32
        if next_pc % 4:
            raise Trap('instruction-address-misaligned', pc, instruction, next_pc)
        if value is None or rd == 0:
            rd, wdata = 0, 0
        else:
            wdata = value & MASK32
            self.regs[rd] = wdata
        self.pc = next_pc
        return Commit(pc, instruction, rd, wdata, mnemonic, next_pc, branch_taken, memory_address)
