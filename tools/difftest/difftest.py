"""Run TinyRISC-V retire-by-retire comparisons against the RV32IM ISS."""

import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from threading import Event, Timer

from iss import RV32IM, Trap


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BENCH = ROOT / 'tb/difftest/tinyriscv_difftest_tb.v'
ISA = ROOT / 'tests/isa/generated'
ROM_BYTES = 16 * 1024


@dataclass(frozen=True)
class TraceCommit:
    cycle: int
    pc: int
    instruction: int
    rd: int
    wdata: int
    regs: tuple[int, ...]

    @classmethod
    def parse(cls, line):
        fields = line.split()
        if len(fields) != 38:
            raise ValueError(f'expected 38 commit fields, got {len(fields)}: {line.rstrip()}')
        _, cycle, pc, instruction, rd, wdata, *regs = fields
        if len(pc) != 8 or len(instruction) != 8 or len(wdata) != 8 or any(len(reg) != 8 for reg in regs):
            raise ValueError(f'invalid width in commit: {line.rstrip()}')
        return cls(int(cycle), int(pc, 16), int(instruction, 16), int(rd), int(wdata, 16),
                   tuple(int(reg, 16) for reg in regs))


@dataclass
class Result:
    name: str
    commits: int = 0
    instructions: Counter = field(default_factory=Counter)
    events: Counter = field(default_factory=Counter)
    error: str | None = None


class Mismatch(ValueError):
    pass


def run_command(args, directory):
    result = subprocess.run(args, cwd=directory, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise ValueError(f'{args[0]} exited {result.returncode}\n{result.stdout}{result.stderr}'.rstrip())


def build_simulator(directory):
    simulator = directory / 'difftest.vvp'
    # Isolate the instrumented core from both NPU top levels and their RIB.
    base = ROOT / 'rtl'
    rtl = [p for sub in ('core', 'utils', 'debug', 'perips')
           for p in sorted((base / sub).glob('*.v')) if p.name not in ('tinyriscv.v', 'rib.v')]
    rtl += [ROOT / 'tb/difftest/rtl/tinyriscv.v', ROOT / 'build/upstream/rtl/core/rib.v',
            ROOT / 'build/upstream/rtl/soc/tinyriscv_soc_top.v']
    run_command([
        'iverilog', '-g2012', '-s', 'tinyriscv_difftest_tb', '-DTINYRISCV_DIFFTEST',
        '-I', str(ROOT / 'rtl/core'), '-o', str(simulator), str(BENCH), *map(str, rtl),
    ], ROOT)
    return simulator


def build_fuzz_image(directory, seed, blocks, toolchain):
    from fuzz_gen import generate

    source = directory / 'program.S'
    source.write_text(generate(seed, blocks), encoding='ascii')
    run_command([
        f'{toolchain}gcc', '-march=rv32im', '-mabi=ilp32', '-mno-relax',
        '-nostdlib', '-nostartfiles', '-static', '-Wl,-Ttext=0,-e,_start,--no-relax,--build-id=none',
        '-o', 'program.elf', source.name,
    ], directory)
    run_command([f'{toolchain}objcopy', '-O', 'binary', '-j', '.text', 'program.elf', 'program.bin'], directory)
    return directory / 'program.bin'


def write_rom(directory, image):
    if not 0 < len(image) <= ROM_BYTES or len(image) % 4:
        raise ValueError(f'expected a nonempty word-aligned image of at most {ROM_BYTES} bytes, got {len(image)}')
    path = directory / 'program.mem'
    path.write_text(''.join(f'{word:08x}\n' for word, in struct.iter_unpack('<I', image)), encoding='ascii')
    return path


def compare_commit(rtl, expected, reference_regs):
    differences = []
    if (rtl.pc, rtl.instruction) != (expected.pc, expected.instruction):
        differences.append(f'ISS PC=0x{expected.pc:08x} insn=0x{expected.instruction:08x} ({expected.mnemonic})')
    if (rtl.rd, rtl.wdata) != (expected.rd, expected.wdata):
        differences.append(f'writeback RTL x{rtl.rd}=0x{rtl.wdata:08x}, ISS x{expected.rd}=0x{expected.wdata:08x}')
    differences.extend(f'x{index:02d} RTL=0x{actual:08x} ISS=0x{wanted:08x}'
                       for index, (actual, wanted) in enumerate(zip(rtl.regs, reference_regs)) if actual != wanted)
    if differences:
        raise Mismatch(f'cycle={rtl.cycle} RTL PC=0x{rtl.pc:08x} insn=0x{rtl.instruction:08x}\n'
                       + '\n'.join(differences))


def count_events(events, commit, old_regs, previous_rd):
    instruction = commit.instruction
    opcode = instruction & 0x7f
    rs1, rs2 = (instruction >> 15) & 31, (instruction >> 20) & 31
    if previous_rd and ((opcode in {0x03, 0x13, 0x23, 0x33, 0x63, 0x67} and rs1 == previous_rd) or
                        (opcode in {0x23, 0x33, 0x63} and rs2 == previous_rd)):
        events['adjacent_raw'] += 1
    if commit.branch_taken is not None:
        events['branch_taken' if commit.branch_taken else 'branch_fallthrough'] += 1
    if commit.next_pc != ((commit.pc + 4) & 0xffffffff):
        events['pc_redirect'] += 1
    if opcode == 0x03:
        events['load'] += 1
    elif opcode == 0x23:
        events['store'] += 1
    if opcode == 0x33 and instruction >> 25 == 1 and (instruction >> 12) & 4:
        if old_regs[rs2] == 0:
            events['division_by_zero'] += 1
        if ((instruction >> 12) & 1) == 0 and old_regs[rs1] == 0x80000000 and old_regs[rs2] == 0xffffffff:
            events['signed_division_overflow'] += 1


def check_simulator(result, simulator, directory, image, max_cycles, timeout):
    rom = write_rom(directory, image)
    reference = RV32IM(image)
    last_cycle = 0
    previous_rd = 0
    recent = deque(maxlen=4)
    pass_seen = False
    args = ['vvp', '-i', '-N', str(simulator), f'+firmware={rom}', f'+rom_words={len(image) // 4}',
            f'+max_cycles={max_cycles}']
    with (directory / 'trace.log').open('w', encoding='utf-8') as log, subprocess.Popen(
            args, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding='utf-8', errors='replace') as simulation:
        timed_out = Event()

        def on_timeout():
            timed_out.set()
            simulation.kill()

        timer = Timer(timeout, on_timeout)
        timer.start()
        try:
            for line in simulation.stdout:
                log.write(line)
                if line.startswith('DIFFTEST_FAIL'):
                    raise Mismatch(line.strip())
                if line.startswith('DIFFTEST_PASS'):
                    if not result.commits or reference.regs[26:28] != [1, 1]:
                        raise Mismatch('RTL pass marker observed without a matching completion in the ISS')
                    pass_seen = True
                if not line.startswith('COMMIT '):
                    continue
                if pass_seen:
                    raise Mismatch('unexpected commit after the RTL pass marker')
                rtl = TraceCommit.parse(line)
                if rtl.cycle <= last_cycle:
                    raise Mismatch(f'non-monotonic commit cycle {rtl.cycle} after {last_cycle}')
                old_regs = tuple(reference.regs)
                try:
                    expected = reference.step()
                except Trap as trap:
                    raise Mismatch(f'cycle={rtl.cycle} RTL PC=0x{rtl.pc:08x} '
                                   f'insn=0x{rtl.instruction:08x}, ISS trap: {trap}') from trap
                compare_commit(rtl, expected, reference.regs)
                result.commits += 1
                result.instructions[expected.mnemonic] += 1
                count_events(result.events, expected, old_regs, previous_rd)
                recent.append(f'cycle={rtl.cycle} PC=0x{rtl.pc:08x} '
                              f'insn=0x{rtl.instruction:08x} {expected.mnemonic}')
                last_cycle, previous_rd = rtl.cycle, expected.rd
            status = simulation.wait()
            if timed_out.is_set():
                raise Mismatch(f'simulation wall timeout ({timeout}s), last matched cycle={last_cycle}')
            if status != 0 or not pass_seen:
                raise Mismatch(f'vvp exit={status}, DIFFTEST_PASS missing or simulation failed; see trace.log')
        except ValueError as error:
            if recent:
                raise Mismatch(f'{error}\nLast matched commits:\n' + '\n'.join(recent)) from error
            raise
        finally:
            timer.cancel()
            if simulation.poll() is None:
                simulation.kill()


def run_case(name, source, simulator, run_dir, args):
    directory = run_dir / name
    directory.mkdir()
    result = Result(name)
    try:
        image = build_fuzz_image(directory, source, args.blocks, args.toolchain) if args.suite == 'fuzz' else source
        check_simulator(result, simulator, directory, image.read_bytes(), args.max_cycles, args.timeout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result.error = str(error)
        (directory / 'failure.txt').write_text(result.error + '\n', encoding='utf-8')
    return result


def suite_cases(args):
    if args.suite == 'isa':
        sources = sorted(ISA.glob('*.bin'))
        return [(src.stem, src) for src in sources if args.case is None or src.stem == args.case]
    if args.suite == 'fuzz':
        return [(f'seed_{seed:08x}', seed) for seed in range(args.seed, args.seed + args.count)]
    return [('replay', args.image.resolve())]


def run_suite(args):
    cases = suite_cases(args)
    if not cases:
        raise ValueError('no matching test case')
    args.output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=f'{args.suite}-', dir=args.output.resolve()))
    print(f'DIFFTEST_ARTIFACTS {directory}', flush=True)
    simulator = build_simulator(directory)
    results = []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(run_case, name, source, simulator, directory, args) for name, source in cases]
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if result.error is None:
                print(f'PASS {result.name} commits={result.commits}', flush=True)
            else:
                print(f'FAIL {result.name} after {result.commits} matched commits\n{result.error}\n'
                      f'Artifacts: {directory / result.name}', file=sys.stderr, flush=True)

    total = sum(result.commits for result in results)
    passed = sum(result.error is None for result in results)
    instructions = Counter()
    events = Counter()
    for result in results:
        instructions.update(result.instructions)
        events.update(result.events)
    cases_summary = [
        dict(name=result.name, commits=result.commits, instructions=dict(result.instructions),
             events=dict(result.events), error=result.error)
        for result in sorted(results, key=lambda result: result.name)
    ]
    summary = dict(suite=args.suite, passed=passed, cases=len(results), commits=total,
                   instructions=dict(sorted(instructions.items())), events=dict(sorted(events.items())),
                   results=cases_summary)
    (directory / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(f'DIFFTEST_SUMMARY suite={args.suite} passed={passed}/{len(results)} '
          f'commits={total} mnemonics={len(instructions)}', flush=True)
    return 0 if passed == len(results) else 1


def positive(text):
    value = int(text, 0)
    if value <= 0:
        raise argparse.ArgumentTypeError('must be positive')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('--output', type=Path, default=HERE / 'build')
    shared.add_argument('--jobs', type=positive, default=4)
    shared.add_argument('--max-cycles', type=positive, default=25000)
    shared.add_argument('--timeout', type=positive, default=45, help='simulator wall timeout in seconds per case')
    modes = parser.add_subparsers(dest='suite', required=True)
    isa = modes.add_parser('isa', parents=[shared], help='compare the official generated ISA binaries')
    isa.add_argument('--case', help='run one official binary by name without .bin')
    fuzz = modes.add_parser('fuzz', parents=[shared], help='generate, compile and compare random programs')
    fuzz.add_argument('--count', type=positive, default=50)
    fuzz.add_argument('--seed', type=lambda text: int(text, 0), default=0xD1FF5000)
    fuzz.add_argument('--blocks', type=positive, default=24)
    fuzz.add_argument('--toolchain', default='riscv64-unknown-elf-', help='GNU toolchain executable prefix')
    replay = modes.add_parser('bin', parents=[shared], help='replay a single flat binary')
    replay.add_argument('image', type=Path)
    args = parser.parse_args()
    try:
        return run_suite(args)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'DIFFTEST_ERROR: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
