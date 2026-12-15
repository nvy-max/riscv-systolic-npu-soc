IVERILOG ?= iverilog
VVP ?= vvp

RTL_DIR := ../../rtl
RTL_SUBDIRS := core debug perips perips/npu soc utils
RTL := $(foreach dir,$(RTL_SUBDIRS),$(wildcard $(RTL_DIR)/$(dir)/*.v))
FIRMWARE_DIR := ../../tests/npu_bench
FIRMWARE := $(FIRMWARE_DIR)/firmware.mem
SIM := build/npu_bench.vvp

.DELETE_ON_ERROR:
.PHONY: all run
all: run

$(SIM): npu_bench_tb.v $(RTL) Makefile
	mkdir -p $(@D)
	$(IVERILOG) -g2012 -s npu_bench_tb -I$(RTL_DIR)/core -o $@ $(filter %.v,$^)

run: $(SIM)
	$(MAKE) -C $(FIRMWARE_DIR)
	$(VVP) -N $(SIM) +firmware=$(FIRMWARE) +rom_words=$$(wc -l < $(FIRMWARE))
