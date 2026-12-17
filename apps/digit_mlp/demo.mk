# Included as a second makefile after sim/upgrade/Makefile.
APP := $(abspath $(ROOT)/apps/digit_mlp)
DIG := $(APP)/build
AI_PY ?= $(if $(wildcard $(HOME)/.venvs/tinyriscv-digits/bin/python),$(HOME)/.venvs/tinyriscv-digits/bin/python,python3)
export OPENBLAS_NUM_THREADS := 1
export OMP_NUM_THREADS := 1
export MKL_NUM_THREADS := 1
export PYTHONNOUSERSITE := 1
export MPLBACKEND := Agg
.NOTPARALLEL:
.PHONY: digit-demo digit-gen digit-verilate digit-run digit-check
digit-gen:
	$(AI_PY) $(APP)/train.py
	$(AI_PY) $(APP)/golden.py
	$(AI_PY) $(APP)/compiler/compile.py

digit-verilate:
	@mkdir -p $(DIG)/obj
	$(VL) --lint-only --timing --top-module digit_tb -I$(DIG) $(SOC) $(APP)/digit_tb.sv
	@$(VL) --binary --timing -j 2 --Mdir $(DIG)/obj --top-module digit_tb -I$(DIG) $(SOC) $(APP)/digit_tb.sv >$(DIG)/verilator.log 2>&1 || { tail -25 $(DIG)/verilator.log; exit 1; }

digit-run: digit-verilate
	@set -euo pipefail; for page in 0 1 2 3 4; do \
	  for impl in cpu npu; do \
	    dir=$(DIG)/$$impl$$page; mkdir -p $$dir; flag=0; \
	    if [ "$$impl" = npu ]; then flag=1; fi; \
	    $(CC) $(CFLAGS) -fno-strict-aliasing -I$(DIG) -DUSE_NPU=$$flag -DIMAGE_HEADER=\"images$$page.h\" \
	      -T dma.ld $(BENCH)/start.S irq.S $(APP)/firmware/main.c $(APP)/firmware/$$impl.c -o $$dir/fw.elf; \
	    riscv64-unknown-elf-objcopy -O binary $$dir/fw.elf $$dir/fw.bin; \
	    python3 $(ROOT)/tools/BinToMem_CLI.py $$dir/fw.bin $$dir/fw.mem; \
	    $(DIG)/obj/Vdigit_tb +firmware=$$dir/fw.mem +rom_words=$$(wc -l <$$dir/fw.mem) +engine=$$flag >$$dir/soc.log 2>&1 || { tail -5 $$dir/soc.log; exit 1; }; \
	    echo "page=$$page $$(grep DIGIT_SOC_PASS $$dir/soc.log)"; \
	  done; \
	done

digit-check:
	$(AI_PY) $(APP)/verify.py
	$(AI_PY) $(APP)/plot.py

digit-demo: digit-gen digit-run digit-check
