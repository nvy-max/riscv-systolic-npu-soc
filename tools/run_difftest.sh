#!/usr/bin/env bash
# Any failure except the exact JALR mismatch is a regression.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 tools/prepare.py --isa
run=tools/difftest/build
mkdir -p "$run"
driver=tools/difftest/difftest.py
python3 "$driver" isa --jobs 2 | tee "$run/isa.log"
grep -Fq 'suite=isa passed=47/47 commits=12497 ' "$run/isa.log"
python3 "$driver" fuzz --count 50 --seed 0xd1ff5000 --blocks 24 --jobs 2 | tee "$run/fuzz.log"
grep -Fq 'suite=fuzz passed=50/50 commits=19112 ' "$run/fuzz.log"

repro="$run/jalr-lsb"
mkdir -p "$repro"
python3 tools/difftest/fuzz_gen.py --repro-jalr-lsb -o "$repro/repro.S"
riscv64-unknown-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax \
  -nostdlib -nostartfiles -static -Wl,-Ttext=0,-e,_start,--no-relax,--build-id=none \
  -o "$repro/repro.elf" "$repro/repro.S"
riscv64-unknown-elf-objcopy -O binary -j .text "$repro/repro.elf" "$repro/repro.bin"
rc=0
python3 "$driver" bin "$repro/repro.bin" --jobs 1 >"$repro/result.log" 2>&1 || rc=$?
if [[ $rc != 1 ]] || ! grep -Fxq 'FAIL replay after 4 matched commits' "$repro/result.log" ||
   ! grep -Fq 'RTL PC=0x00000015 insn=0x00100d93' "$repro/result.log" ||
   ! grep -Fq 'ISS PC=0x00000014 insn=0x00100d93' "$repro/result.log"; then
    cat "$repro/result.log" >&2
    exit 1
fi
echo "JALR_LSB_REPRO_CONFIRMED matched=4 RTL=0x15 ISS=0x14"
