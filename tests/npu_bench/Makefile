RISCV_PREFIX ?= riscv64-unknown-elf-
PYTHON ?= python3

ARCH_FLAGS := -march=rv32im_zicsr -mabi=ilp32 -mno-relax -msmall-data-limit=0
CFLAGS := -O2 -Wall -Wextra -Werror -ffreestanding -ffunction-sections -fdata-sections
LDFLAGS := -nostdlib -T link.ld -Wl,--build-id=none,--gc-sections
BIN_TO_MEM := ../../tools/BinToMem_CLI.py

.DELETE_ON_ERROR:
.PHONY: all clean

all: firmware.mem

firmware.elf: start.S main.c link.ld Makefile
	$(RISCV_PREFIX)gcc $(ARCH_FLAGS) $(CFLAGS) $(LDFLAGS) start.S main.c -o $@

firmware.bin: firmware.elf
	$(RISCV_PREFIX)objcopy -O binary $< $@

firmware.mem: firmware.bin $(BIN_TO_MEM)
	$(PYTHON) $(BIN_TO_MEM) $< $@

clean:
	rm -f firmware.elf firmware.bin firmware.mem
