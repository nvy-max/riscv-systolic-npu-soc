.DEFAULT_GOAL := all
SHELL := /bin/bash
ROOT := ../..
RTL := $(ROOT)/rtl
UP := $(RTL)/upgrade
TILES := $(RTL)/perips/npu/npu_systolic.v $(UP)/npu_tiles.sv
VL := verilator -Wall
BUILD ?= $(CURDIR)/build
FLAGS := --cc --exe --build -j 2 -CFLAGS "-std=c++17 -O2"
.NOTPARALLEL:
.PHONY: core
core:
	@set -eu; for n in 4 8; do \
	  dir=$(BUILD)/tiles$$n; mkdir -p $$dir; \
	  $(VL) --lint-only --top-module npu_tiles -GARRAY_SIZE=$$n $(TILES); \
	  $(VL) $(FLAGS) --Mdir $$dir --top-module npu_tiles -GARRAY_SIZE=$$n $(TILES) $(CURDIR)/core.cpp >$$dir/build.log; \
	  $$dir/Vnpu_tiles $$n; \
	done

NPU := $(TILES) $(UP)/npu_dma32.sv $(UP)/npu_top.sv
.PHONY: dma lint
lint:
	@set -eu; for n in 4 8; do \
	  $(VL) --lint-only --top-module npu_top -GARRAY_SIZE=$$n $(NPU); \
	done
dma: lint
	@set -eu; for n in 4 8; do \
	  dir=$(BUILD)/dma$$n; mkdir -p $$dir; \
	  $(VL) $(FLAGS) --Mdir $$dir --top-module npu_top -GARRAY_SIZE=$$n $(NPU) $(CURDIR)/dma.cpp >$$dir/build.log; \
	  $$dir/Vnpu_top $$n; \
	done

# Expand after prepare has restored the pinned CPU sources.
.PHONY: prepare
prepare:
	cd $(ROOT) && python3 tools/prepare.py
SOC = legacy.vlt -I$(RTL)/core $(wildcard $(RTL)/core/*.v $(RTL)/debug/*.v $(RTL)/utils/*.v $(RTL)/perips/*.v) $(NPU) $(UP)/rib_dma_ram.sv $(UP)/axi_ram_port.sv $(UP)/tinyriscv_npu_dma_top.sv
.PHONY: lint-soc
lint-soc: prepare
	@set -eu; for n in 4 8; do \
	  $(VL) --lint-only --top-module tinyriscv_npu_dma_top -GARRAY_SIZE=$$n $(SOC); \
	done

BENCH := $(ROOT)/tests/npu_bench
CC := riscv64-unknown-elf-gcc
CFLAGS := -march=rv32im_zicsr -mabi=ilp32 -mno-relax -msmall-data-limit=0 -O2 -Wall -Wextra -Werror -ffreestanding -ffunction-sections -fdata-sections -nostdlib -Wl,--build-id=none,--gc-sections
SIZES ?= 4 8
DELAYS ?= 0 4 8
.PHONY: soc-run baseline soc
soc-run: lint-soc
	@set -euo pipefail; for n in $(SIZES); do \
	  case "$$n" in 4|8) ;; *) exit 2 ;; esac; \
	  dir=$(BUILD)/soc$$n; mkdir -p $$dir; \
	  $(CC) $(CFLAGS) -DN=$$n -T dma.ld $(BENCH)/start.S irq.S driver.c -o $$dir/fw.elf; \
	  riscv64-unknown-elf-objcopy -O binary $$dir/fw.elf $$dir/fw.bin; \
	  python3 $(ROOT)/tools/BinToMem_CLI.py $$dir/fw.bin $$dir/fw.mem; \
	  $(VL) --binary --timing -j 2 --Mdir $$dir --top-module soc_tb -GARRAY_SIZE=$$n $(SOC) soc_tb.sv >$$dir/build.log; \
	  for delay in $(DELAYS); do \
	    $$dir/Vsoc_tb +firmware=$$dir/fw.mem +rom_words=$$(wc -l <$$dir/fw.mem) +delay=$$delay >$$dir/run$$delay.log || { tail -8 $$dir/run$$delay.log; exit 1; }; \
	    grep SOC_PASS $$dir/run$$delay.log; \
	  done; \
	done
baseline: prepare
	@set -euo pipefail; dir=$(BUILD)/baseline; mkdir -p $$dir; \
	  $(CC) $(CFLAGS) -T $(BENCH)/link.ld $(BENCH)/start.S $(BENCH)/main.c -o $$dir/fw.elf; \
	  riscv64-unknown-elf-objcopy -O binary $$dir/fw.elf $$dir/fw.bin; \
	  python3 $(ROOT)/tools/BinToMem_CLI.py $$dir/fw.bin $$dir/fw.mem; \
	  echo 'dd3a270a895d5234049c84a2ddc6057576620f62811cbc869e39da1982d64bb2  '"$$dir/fw.mem" | sha256sum -c -; \
	  verilator --binary -j 2 --timing -Wno-fatal -I$(RTL)/core --Mdir $$dir --top-module npu_bench_tb $(RTL)/{core,debug,perips,perips/npu,soc,utils}/*.v ../npu_bench/npu_bench_tb.v >$$dir/build.log 2>&1; \
	  $$dir/Vnpu_bench_tb +firmware=$$dir/fw.mem +rom_words=$$(wc -l <$$dir/fw.mem) | tee $$dir/run.log; \
	  grep -q '4x4 cases=8 software=4528 hardware=2848' $$dir/run.log; \
	  grep -q '8x8 cases=8 software=27472 hardware=19144' $$dir/run.log; \
	  grep -q 'NPU_BENCH_PASS compared=640 npu_starts=72' $$dir/run.log
soc: baseline soc-run
	python3 -E profile_soc.py $(BUILD)

N ?= 4
CASE ?= 3
SEED ?= 0xd1ff5003
INJECT ?= 0
.PHONY: stress stress-bin replay selftest all
stress-bin:
	@set -eu; case "$(N)" in 4|8) ;; *) exit 2 ;; esac; \
	  dir=$(BUILD)/stress$(N); mkdir -p $$dir; \
	  $(VL) $(FLAGS) --Mdir $$dir --top-module npu_top -GARRAY_SIZE=$(N) $(NPU) $(CURDIR)/stress.cpp >$$dir/build.log
stress: lint
	@set -euo pipefail; for n in 4 8; do \
	  $(MAKE) N=$$n stress-bin; dir=$(BUILD)/stress$$n; \
	  $$dir/Vnpu_top $$n | tee $$dir/run.log; grep -q STRESS_PASS $$dir/run.log; \
	done
replay: stress-bin
	$(BUILD)/stress$(N)/Vnpu_top $(N) $(CASE) $(SEED) $(INJECT)
selftest:
	@set -eu; $(MAKE) N=4 stress-bin; \
	  if $(BUILD)/stress4/Vnpu_top 4 0 123 1 >$(BUILD)/inject.log 2>&1; then exit 1; fi; \
	  grep -q 'expected=.*actual=' $(BUILD)/inject.log; \
	  if bash build/injection-4-123/replay.sh >$(BUILD)/repeat.log 2>&1; then exit 1; fi; \
	  diff <(grep '^FAIL seed' $(BUILD)/inject.log) <(grep '^FAIL seed' $(BUILD)/repeat.log); \
	  echo REPRO_TEST_PASS
all: core dma soc stress selftest

.PHONY: ppa-tools ppa ppa-check ai-demo ai-check pnr
ppa-tools:
	python3 syn/prepare.py
ppa: ppa-tools
	python3 syn/run.py
ppa-check: ppa
	cmp build/ppa/ppa_summary.csv $(ROOT)/docs/ppa_summary.csv
	cmp build/ppa/ppa_profiles.csv $(ROOT)/docs/ppa_profiles.csv
ai-demo: prepare
	$(MAKE) -f Makefile -f $(ROOT)/apps/digit_mlp/demo.mk digit-demo
ai-check: ai-demo
	@set -eu; for f in ptq.json golden.jsonl predictions.csv batches.csv summary.csv; do \
	  cmp $(ROOT)/apps/digit_mlp/build/$$f $(ROOT)/docs/digit_mlp/$$f; \
	done; echo AI_ARCHIVE_PASS
pnr:
	$(MAKE) -C pnr all

.PHONY: sweep
sweep: lint
	@mkdir -p $(BUILD)/sweep
	@$(VL) $(FLAGS) --Mdir $(BUILD)/sweep --top-module npu_top -GARRAY_SIZE=4 $(NPU) $(CURDIR)/sweep.cpp >$(BUILD)/sweep/build.log
	@$(BUILD)/sweep/Vnpu_top >$(BUILD)/axi_random.csv
	@cmp $(ROOT)/docs/axi_random.csv $(BUILD)/axi_random.csv
	@echo SWEEP_PASS runs=1152
