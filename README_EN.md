[中文](README.md) · **English**

# TinyRISC-V SoC for INT8 GEMM and CPU differential testing

Two experiments share an RV32IM core. The first measures how much time a CPU can save by handing tiled matrix transfers to a DMA engine. The second checks whether a CPU that produces the expected final output also executes each instruction at the correct address.

**The 4×4 array runs for 10 cycles inside a 356-cycle MMIO call.** DMA cuts that call to 280 cycles with the original row stride, or 151 cycles if the producer supplies packed tiles. For an 8×8 product, converting the original layout consumes the entire benefit of double buffering.

[Architecture and cycle trace](docs/arch_upgrade_spec.md) · [NPU report](docs/heterogeneous_npu_report.md) · [DiffTest report](docs/difftest_report.md) · [60 SoC configurations](docs/npu_profile.csv) · [Regression results](docs/npu_acceptance.txt)  
The detailed reports are in Chinese.

## Hardware and verification

```mermaid
flowchart TB
    subgraph soc["NPU SoC · Verilator"]
        cpu["TinyRISC-V · RV32IM"] <-->|RIB| ram["16 KiB shared RAM"]
        cpu -->|MMIO| q["8-entry command FIFO<br/>LOAD · COMPUTE · STORE · FENCE"]
        q -->|LOAD / STORE| dma["AXI4 burst DMA"]
        dma <-->|32-bit INCR| ram
        dma <--> sp["Scratchpad<br/>Bank 0 ⇄ Bank 1"]
        q -->|COMPUTE| pe["INT8 systolic array<br/>4×4 or 8×8 · INT32 accumulators"]
        pe <--> sp
        q -->|FENCE / error| irq["IRQ"]
        irq -->|CLINT| cpu
    end
    subgraph diff["CPU DiffTest · Icarus"]
        prog["RV32IM test program"] --> dut["TinyRISC-V + commit monitor"]
        prog --> iss["Python ISS"]
        dut --> cmp["PC · instruction · writeback · GPRs"]
        iss --> cmp
        cmp -->|mismatch| replay["First divergence + replay"]
        replay -.-> prog
    end
```

The [SoC](rtl/upgrade/tinyriscv_npu_dma_top.sv) retains combinational CPU reads on RIB. Firmware submits commands through slave s7. The [in-order scheduler](rtl/upgrade/npu_top.sv) checks bank ownership so a LOAD for the next tile can overlap COMPUTE on the current tile. STORE releases its bank after the write response. FENCE waits for outstanding work and raises an interrupt. The [driver](sim/upgrade/driver.c) waits using a fetch interlock and the [ISR](sim/upgrade/irq.S) acknowledges the source. XiangShan's [XSAI](https://docs.xiangshan.cc/projects/design/zh-cn/kunminghu-v2r2a/backend/CtrlBlock/AMUCtrlBuffer/) and [CUTE](https://docs.xiangshan.cc/projects/design/zh-cn/kunminghu-v2r2a/cute/) informed the separation of commands.

The CPU test builds the original bus and SoC with a [commit monitor](tb/difftest/rtl/tinyriscv.v). The NPU harness independently checks writebacks against an integer GEMM model.

## End-to-end cycles

![Cycles and speedup over MMIO for the same 8×8 product](docs/figures/ablation_speedup.png)

Each row averages eight matched inputs with zero additional RAM stalls. Firmware reads the `cycle` CSR around the call, including transfers, waits and software reduction across K tiles. The `single` and `ping` paths start and end with packed tiles, excluding prepacking. The `gather-ping` measurement includes gathering inputs and scattering results to the original arrays. Speedup uses MMIO for the **same matrix size**.

| Matrix | Array | Path | Total cycles | Compute cycles | vs. MMIO |
|---|---|---|---:|---:|---:|
| 4×4 | 4×4 | MMIO | 356 | 10 | 1.00× |
| 4×4 | 4×4 | DMA · gather-ping | 280 | 10 | 1.27× |
| 4×4 | 4×4 | DMA · single / ping | **151** | 10 | **2.36×** |
| 8×8 | 4×4 | MMIO | 2,393 | 80 | 1.00× |
| 8×8 | 4×4 | DMA · gather-ping | **2,400** | 80 | 0.997× |
| 8×8 | 4×4 | DMA · single | 2,007 | 80 | 1.19× |
| 8×8 | 4×4 | DMA · ping | **1,915** | 80 | **1.25×** |
| 8×8 | 8×8 | DMA · single / ping | **233** | 22 | **10.27×** |

- **356 → 151 cycles.** The original call spends 104 cycles preparing and writing data, 1 launching, 10 computing, 8 polling outside compute and 233 reading results and returning. The array is active for 2.81% of the call. One tile leaves no opportunity to prefetch, so both DMA schedules take 151 cycles.
- **2,007 → 1,915 cycles.** Enabling the second bank on the same 4×4 hardware saves 92 cycles for an 8×8 task. DMA overlaps computation for 76 cycles.
- **2,393 → 233 cycles.** The native 8×8 array replaces eight tile products with one, removing intermediate scheduling and software reduction. The 10.27× ratio includes both array scaling and the layout change. The scalar implementation in the same firmware takes 3,438 cycles.

### Layout cost and stalls

![The original stride costs seven more cycles than MMIO while packed data saves 478](docs/figures/layout_impact.png)

On identical 4×4 hardware with the same inputs and scheduling, layout conversion adds **485 cycles**. A caller that converts every time needs 2,400 cycles, seven more than MMIO. The packed result applies when a producer can supply tiles directly or amortize conversion across calls.

![Random channel stalls and fixed SoC delays measured in separate windows](docs/figures/axi_backpressure.png)

The [additional sweep](docs/axi_random.csv) on the left varies the upper bound g of random 0–g cycle gaps on five channels. Each bound has 64 paired seeds across two schedules, for 1,152 runs in total. Timing spans the first command through IRQ for two 4×4 tile products. Lines show medians and shading covers the 10th to 90th percentiles. The right panel times complete 8×8 firmware calls at three measured delays of 0, 4 and 8 extra cycles per beat. Ping-pong takes 1,915, 2,683 and 3,451 cycles respectively.

## Verification evidence

| Check | Result and scope |
|---|---|
| [RV32IM differential tests](tools/difftest/difftest.py) | 47 ISA programs and 50 generated programs passed. The checker compared PC, instruction, writeback and all 32 GPRs for 12,497 + 19,112 = **31,609** commits. |
| [Directed JALR case](tools/run_difftest.sh) | After four matched commits the original core failed to clear target bit 0. RTL reached `0x15` and the ISS reached `0x14`. Word-indexed ROM returned identical instructions. The bug is preserved and the test requires this specific divergence. |
| [Random GEMM](sim/upgrade/stress.cpp) | 128 seeds per array size, **256 runs** across two arrays, 124 distinct rectangular shapes and **159,072 INT32 writebacks** checked. Additional tests cover zero, −128, 127 and wraparound across tiles. |
| [AXI and recovery](sim/upgrade/dma.cpp) | Independent 0–8 cycle gaps on AR, AW, W, R and B. Tests cover W before AW, 4 KiB burst splitting, FIFO saturation, write responses and fault recovery. A deliberate bit flip tests replay. |

## Reproduction on WSL2 / Ubuntu

Tested on Ubuntu 26.04 with Verilator 5.032, RISC-V GCC 14.2.0, Icarus 12.0 and Python 3.14. The build uses up to two compiler jobs and disables waveforms. The baseline firmware must match a pinned SHA-256. Other compiler versions may change code generation and timings.

```bash
sudo apt-get update
sudo apt-get install -y git make g++ verilator iverilog gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf python3 python3-matplotlib python3-numpy ca-certificates
git clone https://github.com/nvy-max/riscv-systolic-npu-soc.git
cd riscv-systolic-npu-soc
make check
```

The first run retrieves [pinned files](tools/upstream.json) from GitHub and verifies each SHA-256. For an offline run with a local upstream Git checkout containing `7cb8c8a`, use `TINYRISCV_SRC=../tinyriscv make check` from this repository root. Standalone array and DMA tests require no downloads.

| Command | Purpose |
|---|---|
| `make check` | NPU regression, 60-row comparison, CPU differential tests, JALR reproducer and latency sweep |
| `make -C sim/upgrade all` | Verilator array, DMA, SoC, stress and replay tests |
| `make difftest` | Run CPU tests and the directed reproducer |
| `make sweep` | Regenerate and compare all random latency samples |
| `make figures` | Rebuild three PNGs from archived CSV files and the MMIO results |
| `make audit` | Scan the Git index. Enable the commit check with `git config --local core.hooksPath .githooks` |

## Attribution and limits

Based on [liangkangnan/tinyriscv](https://github.com/liangkangnan/tinyriscv/tree/7cb8c8aa0676a27bacb574a80ac20a3c4508c939) under [Apache-2.0](LICENSE). [NOTICE](NOTICE) identifies changes and credits. The [MMIO experiment](docs/systolic_npu_report.md) lives in `rtl/perips/npu/` and `tests/npu_bench/`. The upgraded hardware and tests live in `rtl/upgrade/` and `sim/upgrade/`. CPU verification lives in `tools/difftest/` and `tb/difftest/`.

Results are from RTL simulation. Synthesis, timing, power analysis and FPGA bring-up remain open. Shared RAM does not model external DDR or cache coherence. DMA allows one outstanding burst, so cross-ID reordering is outside the coverage. The CPU ISS does not jointly verify MMIO, CSRs, interrupts and asynchronous DMA. Cycle ratios alone establish neither wall-clock speedup nor area efficiency.
