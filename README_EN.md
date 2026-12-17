**English** · [中文](README.md) · [Live Demo](https://nvy-max.github.io/riscv-systolic-npu-soc/)

# RISC-V Systolic NPU SoC · v2.0.0

![Final 4×4 NPU GDSII in Nangate45, rendered by KLayout](docs/figures/npu4x4_gdsii_full.png)

A reproducible digital IC portfolio covering RV32IM differential testing, an INT8 systolic accelerator, AXI DMA and interrupts, quantization and layout compilation, handwritten digit inference, and physical implementation in an open 45 nm library. The repository packages the sources, automation and recorded results of two related experiments for academic and engineering review.

**A 4×4 matrix product falls from 356 to 151 cycles, integer digit classification reaches 97.50% on 360 held-out images, and the 4×4 NPU reaches GDSII with zero routing DRC violations.** Cycles come from SoC RTL simulation. Frequency and power come from analysis models. The reports preserve a layout regression, quantization errors and differences between analysis tools.

[Architecture](docs/arch_upgrade_spec.md) · [NPU verification](docs/heterogeneous_npu_report.md) · [DiffTest](docs/difftest_report.md) · [Synthesis PPA](docs/ppa_report.md) · [AI inference](docs/e2e_ai_inference_report.md) · [Physical implementation](docs/gdsii_pnr_report.md)

## System architecture

Open [docs/index.html](docs/index.html) directly for offline use. Run `python3 scripts/export_site_data.py --check` to verify the bundle, or omit `--check` to rebuild it. To refresh the DMA traces, run `make all`, then `python3 scripts/capture_site_trace.py` and rebuild the bundle. A passive SoC monitor samples from the first command push through the first IRQ acknowledgement.

```mermaid
flowchart TB
    data["digits · fixed train/test split"] --> ptq["PyTorch training + PTQ"]
    ptq --> compiler["Python compiler<br/>compact tiles + fixed-point parameters + schedules"]
    compiler --> fw["RV32IM bare-metal C firmware"]
    ptq --> golden["Independent Python integer GEMM"]

    subgraph soc["TinyRISC-V + NPU · Verilator"]
        cpu["TinyRISC-V · RV32IM"] <-->|RIB| ram["Shared RAM"]
        cpu -->|MMIO| q["Command FIFO · 8 entries<br/>LOAD / COMPUTE / STORE / FENCE"]
        q --> dma["AXI4 burst DMA"]
        dma <-->|32-bit INCR| ram
        dma <--> sp["Ping-Pong scratchpad<br/>Bank 0 / Bank 1"]
        q --> pe["4×4 / 8×8 INT8 array<br/>INT32 accumulators"]
        sp <--> pe
        q -->|completion / error| irq["IRQ"]
        irq -->|CLINT| cpu
    end
    fw --> cpu
    ram --> trace["RAM results and intermediate tensors"]
    trace --> compare["Bit-exact comparison"]
    golden --> compare

    subgraph diff["Independent CPU DiffTest"]
        program["ISA / random / directed JALR programs"] --> dut["Upstream CPU + commit monitor"]
        program --> iss["Python RV32IM ISS"]
        dut --> check["Per-commit PC / instruction / writeback / GPR comparison"]
        iss --> check
        check --> replay["First divergence and replay"]
        replay -.-> program
    end
```

The scheduler enforces bank ownership and dependencies, allowing the next LOAD to overlap the current COMPUTE. STORE releases a bank after the write response. FENCE waits for outstanding work and raises an interrupt. The CPU waits through the existing fetch interlock. Command decoupling draws on XiangShan XSAI/CUTE ideas and is implemented in Verilog/SystemVerilog.

## Six layers of evidence

| Layer | Accepted result | Sources and data |
|---|---|---|
| CPU and DiffTest | Instruction-by-instruction comparison of **31,609 dynamic commits** from 47 ISA and 50 random RV32IM programs. An independent directed test locates the JALR target bit-0 defect also described in upstream [Issue #18](https://github.com/liangkangnan/tinyriscv/issues/18) | [ISS and driver](tools/difftest/) · [Commit monitor](tb/difftest/) · [Report](docs/difftest_report.md) |
| Heterogeneous NPU and verification | AXI4 burst DMA, Ping-Pong scratchpad, eight-entry command FIFO and IRQ. **356→151 cycles, 2.36×** for 4×4, **2,393→233 cycles, 10.27×** with a native 8×8 array. The old layout on 4×4 takes 2,400 cycles for 8×8, seven slower than MMIO. 256 random GEMM runs, 159,072 checked INT32 words, 0–8-cycle AXI stalls and 4 KiB boundary tests pass | [Upgrade RTL](rtl/upgrade/) · [Verification](sim/upgrade/) · [60 configurations](docs/npu_profile.csv) |
| Synthesis, timing and power | Nangate45 typical. 4×4 **49.74 kGE, 511.03 MHz, 11.27 mW**, 8×8 **185.22 kGE, 444.54 MHz, 42.51 mW**. Power is estimated at 200 MHz. DMA accounts for 2.39% / 0.67% of cell area | [Yosys / OpenSTA](sim/upgrade/syn/) · [PPA CSV](docs/ppa_summary.csv) |
| Quantization and small compiler | PTQ calibrated on training data. The 64→32→10 MLP pads its output to 16 lanes. The compiler emits compact 8×8 tiles, static LOAD / COMPUTE / STORE schedules, INT32 biases and integer mult / shift parameters | [Training and reference](apps/digit_mlp/) · [Layout compiler](apps/digit_mlp/compiler/) · [Quantization parameters](docs/digit_mlp/ptq.json) |
| End-to-end integer inference | **351/360 correct, 97.50%** on held-out images. Across four execution paths, 1,440 inferences and 23,040 INT32 logits are bit-exact. Batch=1 achieves **1.37×**, Batch=8 **3.62×**, with **110,968 FPS projected at 444.54 MHz**. Useful tile MACs rise from 11.56% to 92.50% | [Bare-metal firmware](apps/digit_mlp/firmware/) · [Golden tensors](docs/digit_mlp/golden.jsonl) · [Cycles and predictions](docs/digit_mlp/) |
| 4×4 physical implementation | OpenROAD RTL-to-GDSII. Die **315.815 × 315.815 µm**, **59.67 kGE, 522.99 MHz, 15.70 mW at 200 MHz**. Detailed wirelength 344,898 µm, five iterations to **zero routing DRC violations**. Fmax rises 2.34% from synthesis. Removing SPEF gives 525.07 MHz. OpenROAD's STA reports 522.21 MHz with SPEF | [Backend scripts](sim/upgrade/pnr/) · [Statistics](sim/upgrade/pnr/reference/summary.json) · [Critical path](sim/upgrade/pnr/reference/critical_path.txt) |

Each report defines its seeds, timing window and comparison points. The JALR reproducer retains upstream behavior and accepts the expected PC divergence. CPU instruction comparison and the NPU matrix oracle run independently.

## Matrix ablation and layout effects

![End-to-end cycles and speedup relative to MMIO](docs/figures/ablation_speedup.png)

| Same matrix task | Physical array | Path | Cycles | Relative to that task's MMIO |
|---|---|---|---:|---:|
| 4×4 | 4×4 | MMIO baseline | 356 | 1.00× |
| 4×4 | 4×4 | DMA, compact single / ping | **151** | **2.36×** |
| 8×8 | 4×4 | MMIO baseline | 2,393 | 1.00× |
| 8×8 | 4×4 | DMA, original-layout gather-ping | **2,400** | **0.997×, 7 cycles slower** |
| 8×8 | 4×4 | DMA, compact single | 2,007 | 1.19× |
| 8×8 | 4×4 | DMA, compact ping | 1,915 | 1.25× |
| 8×8 | 8×8 | DMA, compact single / ping | **233** | **10.27×** |

The 151-cycle case contains one tile, so single and double buffering tie. For an 8×8 task on the 4×4 array, double buffering saves 92 cycles, from 2,007 to 1,915. The 10.27× result includes both compact layout and expansion to a native 8×8 array.

![Original and compact layouts for the 8×8 task](docs/figures/layout_impact.png)

Gathering and scattering the original layout adds **485 cycles**, cancelling the benefit of double buffering. Compact-path timing excludes prepacking. It applies when a producer supplies packed tiles directly or conversion cost can be amortized. The [CSV](docs/npu_profile.csv) identifies matrix size, array size and memory delay for each configuration.

![Random AXI stalls and fixed-delay SoC measurements](docs/figures/axi_backpressure.png)

The random sweep injects independent 0–g-cycle gaps into AR / AW / W / R / B, for g from 0 through 8 and 1,152 total runs. The fixed-delay SoC plot contains three measured points at 0, 4 and 8 cycles. Timing windows and percentiles are documented with the [stall data](docs/axi_random.csv) and [NPU report](docs/heterogeneous_npu_report.md).

## Handwritten digit inference

![Confusion matrix and measured predictions on held-out images](docs/figures/e2e_digit_accuracy_samples.png)

The scikit-learn `load_digits` dataset supplies 1,797 images. A fixed, stratified split reserves 1,437 for training and calibration and 360 for testing. Both firmware paths use INT8 inputs and weights, INT32 accumulation and bias, and integer requantization. Bare-metal C uses no floating point. The main metric takes argmax over ten INT32 logits and reaches 97.50%. Taking argmax after INT8 output requantization gives **97.22%**. The report includes the sample whose rounded scores become tied.

```text
z = sum(x_int8 * w_int8) + bias_int32
q = clip((z * mult + 2^(shift-1)) >> shift, lower, 127)
```

The hidden layer uses `lower=0` to fuse ReLU, and the output uses `lower=-128`. The compiler checks the range of the requantization multiply and add and pads the six unused output channels with zeros.

![End-to-end inference breakdown for batch 1 and batch 8](docs/figures/e2e_batch_speedup.png)

| Execution path | Batch | Cycles/image | Speedup vs same-batch CPU | Projected FPS | Amortized µs/image | Whole batch µs |
|---|---:|---:|---:|---:|---:|---:|
| CPU | 1 | 14,845.89 | 1.00× | 29,944 | 33.40 | 33.40 |
| CPU + NPU | 1 | 10,814.89 | **1.37×** | 41,104 | 24.33 | 24.33 |
| CPU | 8 | 14,514.26 | 1.00× | 30,628 | 32.65 | 261.20 |
| CPU + NPU | 8 | 4,006.01 | **3.62×** | **110,968** | **9.01** | **72.09** |

The **fraction of issued tile MACs doing useful work** grows from 11.56% to 92.50%. Its denominator is the forty 8×8×8 tile products issued per batch. Including wavefront fill and drain, useful utilization during array-active cycles is 4.20% / 33.64%, and end-to-end utilization is 0.34% / 0.92%.

The timing window includes input staging, both linear layers, CPU reduction across K tiles, IRQ handling, fixed-point postprocessing and classification. It excludes offline packing, startup and initial weight placement. FPS and time assume the entire SoC runs at the **444.54 MHz NPU synthesis frequency**, which has not been established for the CPU or interconnect. For batch 8, 9.01 µs is amortized per image. A ready batch takes 72.09 µs, excluding batch-formation delay.

## Synthesis PPA and physical implementation

![Nangate45 synthesis PPA summary](docs/figures/ppa_summary.png)

| Stage | Array | Cell area µm² | kGE | Theoretical Fmax MHz | Power mW at 200 MHz |
|---|---|---:|---:|---:|---:|
| Post-synthesis / pre-layout | 4×4 | 39,690.924 | 49.738 | 511.03 | 11.27 |
| Post-synthesis / pre-layout | 8×8 | 147,805.560 | 185.220 | 444.54 | 42.51 |
| Post-route, original OpenSTA | 4×4 | 47,612.936 | 59.665 | **522.99** | **15.70** |

The final 4×4 core occupies 91,814.688 µm² at 51.86% cell utilization, with 164 CTS buffers and 660 hold-repair buffers. Routing violations converge through **4,352→587→270→3→0**, with 344,898 µm of detailed wirelength. Peak routing memory is 1.28 GiB.

![Standard-cell rows, vias and metal interconnect in the final GDSII](docs/figures/npu4x4_gdsii_zoom.png)

Cell resizing and clock skew offset part of the RC cost, raising the original OpenSTA estimate by 2.34% relative to its synthesis baseline. With the final netlist held fixed, omitting SPEF gives 525.07 MHz and including SPEF gives 522.99 MHz. OpenROAD's STA reports 522.21 MHz against its own 544.14 MHz pre-layout reference. Power estimates differ substantially between tool versions. The [physical implementation report](docs/gdsii_pnr_report.md) preserves both sets of results.

## Reproduce on WSL2 / Ubuntu

Functional regression requires Git, GNU Make, a C++ compiler, Verilator, Icarus Verilog, RISC-V GCC and Python 3. The accepted environment uses Ubuntu 26.04, Verilator 5.032, RISC-V GCC 14.2.0 and Icarus 12.0. Compiler and numerical-library versions can affect cycle counts and retraining. Each report records its versions.

```bash
git clone https://github.com/nvy-max/riscv-systolic-npu-soc.git
cd riscv-systolic-npu-soc
git checkout v2.0.0
make prepare
make all
```

`make prepare` restores required, unmodified inputs from a pinned upstream revision and checks SHA-256. With a matching local Git checkout, use `TINYRISCV_SRC=../tinyriscv make prepare` for offline restoration. Install the base tools and cross-compiler first. Synthesis and physical implementation fetch platform files and prebuilt EDA tools as needed.

| Command from repository root | Entry point and result |
|---|---|
| `make all` | Functional regression, DiffTest, 60-row profile and stall reproduction. NPU-only entry point is `make -C sim/upgrade all` |
| `make ppa` | Prepare user-local sv2v / Yosys / OpenSTA, synthesize 4×4 and 8×8 serially, and compare PPA archives |
| `make ai-demo` | Train, quantize, pack, build both bare-metal paths, simulate all test images and compare archives. Direct entry point is `make -C sim/upgrade ai-demo` |
| `make pnr` | Prebuilt OpenROAD, CTS, detailed routing, extraction, analysis and KLayout rendering for 4×4 only. Direct entry point is `make -C sim/upgrade pnr` |

AI reproduction requires the pinned PyTorch, NumPy, scikit-learn and Matplotlib versions in the [AI report](docs/e2e_ai_inference_report.md#reproduce). The backend uses user-local prebuilt packages with the Python interpreters and shared libraries documented in the [backend report](docs/gdsii_pnr_report.md#reproduce). Stages run serially with at most two compilation or OpenROAD threads and no full waveforms, fitting the 7.6 GiB WSL2 environment.

GDSII, DEF, SPEF, ODB and large intermediate files are excluded from Git. `make pnr` generates `npu_top.gds` under `sim/upgrade/pnr/build/` for local KLayout inspection. Run `make -C sim/upgrade/pnr archive` to compare the layout, netlist, parasitics and PPA with the archived run. A separately distributed copy can be attached to a GitHub Release.

## Scope and attribution

- **Analysis levels.** RTL cycles, post-synthesis PPA and post-route PPA use different physical assumptions. PPA covers the NPU subsystem, excluding CPU, shared RAM and interconnect. FPGA and silicon validation remain open.
- **Storage and memory.** Scratchpad and queues map to DFFs and combinational logic, with no SRAM macro. Shared RAM does not model real DDR or cache coherence. DMA permits one outstanding burst and does not cover cross-ID reordering.
- **Physical sign-off.** The flow uses the Nangate45 typical corner. Antenna checking reports zero violations, but the technology LEF lacks antenna ratio limits, preventing a compliance conclusion. I/O pads, foundry sign-off DRC/LVS, multi-corner OCV/SI, EM/IR and silicon measurements are outside this result.
- **Verification.** The CPU ISS does not jointly verify NPU MMIO, privileged CSRs, interrupts or asynchronous DMA. Separate testbenches check matrix results and interrupts. Power uses vectorless input activity of 0.1, without inference VCD/SAIF.
- **Attribution.** Derived from [liangkangnan/tinyriscv](https://github.com/liangkangnan/tinyriscv/tree/7cb8c8aa0676a27bacb574a80ac20a3c4508c939). Project code is under [Apache-2.0](LICENSE), with upstream notices and contribution boundaries in [NOTICE](NOTICE). MMIO baseline, upgrade RTL, DiffTest, AI compiler, synthesis and physical scripts occupy separate directories. Pinned upstream inputs are restored separately. External tools and platform libraries retain their own licenses.

See [release scope and archive checks](docs/release_v2.md). Enable the supplied audit hooks before committing locally.

```bash
git config core.hooksPath .githooks
make audit
```
