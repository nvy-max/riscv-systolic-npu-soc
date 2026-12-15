**中文** · [English](README_EN.md)

# TinyRISC-V 异构加速 SoC 与指令级差分验证

在同一颗 RV32IM 软核上，分别验证两个问题。对于有符号 INT8 矩阵乘，CPU 把搬运交给 DMA 后能省多少周期？对于处理器本身，程序最后算对了，能否保证中间每一次跳转都正确？

**4×4 阵列只算 10 拍，原 MMIO 调用却需 356 拍。** 在相同的 4×4 输入上，继续使用原数组行距需 280 拍，上游直接提供紧凑块时需 151 拍。把任务放大到 8×8 后，旧布局会抵消双缓冲带来的收益。

[微架构与逐拍拆解](docs/arch_upgrade_spec.md) · [完整实验报告](docs/heterogeneous_npu_report.md) · [DiffTest 报告](docs/difftest_report.md) · [60 组 SoC 数据](docs/npu_profile.csv) · [验收记录](docs/npu_acceptance.txt)

## 硬件与验证边界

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

[升级顶层](rtl/upgrade/tinyriscv_npu_dma_top.sv)保留 RIB 组合读通路。CPU 在 s7 写入命令，[调度器](rtl/upgrade/npu_top.sv)按序检查 bank 所有权，允许下一块 LOAD 与当前块 COMPUTE 并行。STORE 收到写响应后释放 bank。FENCE 等待在途任务完成并触发中断，裸机[驱动](sim/upgrade/driver.c)通过取指互锁等待 IRQ，由 [ISR](sim/upgrade/irq.S)清源。命令分离思路参考香山 [XSAI](https://docs.xiangshan.cc/projects/design/zh-cn/kunminghu-v2r2a/backend/CtrlBlock/AMUCtrlBuffer/) 和 [CUTE](https://docs.xiangshan.cc/projects/design/zh-cn/kunminghu-v2r2a/cute/)。

CPU 差分测试单独编译原版总线和带[提交监视器](tb/difftest/rtl/tinyriscv.v)的处理器。NPU 使用独立 GEMM 模型核对写回。两条路径各自有明确的比较点。

## 同一任务的周期对比

![8×8 矩阵乘的周期与相对 MMIO 加速比](docs/figures/ablation_speedup.png)

每行取相同任务的 8 组配对输入均值，RAM 额外延迟为 0。裸机程序读取 `cycle`，计入调用、搬运、等待和跨 K 分块归并。`single` 与 `ping` 从紧凑输入到紧凑输出，预排布在计时外。`gather-ping` 另计从旧数组收集输入、散回结果的成本。加速比的分子是**同任务**的 MMIO 拍数。

| 矩阵 | 阵列 | 路径 | 端到端拍数 | 计算拍数 | 相对 MMIO |
|---|---|---|---:|---:|---:|
| 4×4 | 4×4 | MMIO | 356 | 10 | 1.00× |
| 4×4 | 4×4 | DMA · gather-ping | 280 | 10 | 1.27× |
| 4×4 | 4×4 | DMA · single / ping | **151** | 10 | **2.36×** |
| 8×8 | 4×4 | MMIO | 2,393 | 80 | 1.00× |
| 8×8 | 4×4 | DMA · gather-ping | **2,400** | 80 | 0.997× |
| 8×8 | 4×4 | DMA · single | 2,007 | 80 | 1.19× |
| 8×8 | 4×4 | DMA · ping | **1,915** | 80 | **1.25×** |
| 8×8 | 8×8 | DMA · single / ping | **233** | 22 | **10.27×** |

- **356 → 151 拍**。原路径用 104 拍准备并写入、1 拍启动、10 拍计算、8 拍额外轮询、233 拍回读与收尾。计算忙占比 2.81%。单块没有预取机会，151 拍下单、双 bank 持平。
- **2,007 → 1,915 拍**。4×4 阵列执行 8×8 任务时，使用同一份硬件启用第二个 bank，节省 92 拍，其中计算与 DMA 重叠 76 拍。
- **2,393 → 233 拍**。原生 8×8 阵列一次完成矩阵乘，省去八个部分积之间的调度与软件归并。10.27× 同时包含阵列扩展和布局变化。同版 CPU 软算为 3,438 拍。

### 反例与反压

![8×8 任务，原行距比 MMIO 慢 7 拍，紧凑布局快 478 拍](docs/figures/layout_impact.png)

保持 4×4 阵列、双缓冲和输入值不变，布局转换多花 **485 拍**。如果真实应用必须逐次转换，2,400 拍比原来的 2,393 拍慢 7 拍。只有生产者能直接输出紧凑块，或转换成本能跨任务摊销时，才适合采用紧凑路径的估计。

![随机通道停顿与 SoC 固定延迟的两种测量窗口](docs/figures/axi_backpressure.png)

左图是[补充扫描](docs/axi_random.csv)。每个上限 g 对五通道分别注入 0 到 g 拍的随机间隔，64 对种子、两种调度，共 1,152 次。测量两个 4×4 块从第一条命令至中断的周期，中线为中位数，阴影为第 10 至 90 百分位。右图是完整 8×8 固件任务，仅实测每数据拍固定增加 0、4、8 拍三个点。双缓冲耗时分别为 1,915、2,683、3,451 拍。

## 验证证据

| 检查 | 结果与边界 |
|---|---|
| [RV32IM 差分](tools/difftest/difftest.py) | 47 个 ISA 程序与 50 个随机程序全部通过。逐条核对 PC、指令、写回与 32 个通用寄存器，共 12,497 + 19,112 = **31,609** 条提交。 |
| [JALR 定向复现](tools/run_difftest.sh) | 独立用例在 4 条匹配后发现原版 RTL 的目标最低位未清零。RTL 跳至 `0x15`，ISS 跳至 `0x14`。ROM 按字取址，两者仍读到相同指令。保留原缺陷，脚本只接受这一特定分歧。 |
| [随机 GEMM](sim/upgrade/stress.cpp) | 128 个种子在两种阵列各跑一次，合计 **256 次**，其中 124 种非方阵。核对 **159,072 个 INT32 写回字**。另测全零、−128、127 和跨块 INT32 回绕。 |
| [AXI 与恢复](sim/upgrade/dma.cpp) | AR、AW、W、R、B 分别注入 0–8 拍停顿。检查 W 先于 AW、跨 4 KiB 拆分、满队列、写响应与故障恢复。故意翻转一位验证错误重放。 |

## WSL2 / Ubuntu 复现

实测环境为 Ubuntu 26.04、Verilator 5.032、RISC-V GCC 14.2.0、Icarus 12.0、Python 3.14。默认最多两路编译，关闭波形。基线固件按 SHA-256 验收，工具链版本变化可能改变指令布局与拍数。

```bash
sudo apt-get update
sudo apt-get install -y git make g++ verilator iverilog gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf python3 python3-matplotlib python3-numpy ca-certificates
git clone https://github.com/nvy-max/riscv-systolic-npu-soc.git
cd riscv-systolic-npu-soc
make check
```

首次自动从 GitHub 按[固定清单](tools/upstream.json)下载依赖并校验 SHA-256。已有包含 `7cb8c8a` 的本地上游 Git 仓库时，可从本仓库根目录执行 `TINYRISCV_SRC=../tinyriscv make check` 离线运行。独立阵列和 DMA 测试无需下载依赖。

| 命令 | 用途 |
|---|---|
| `make check` | 完整 NPU 回归、60 行数据对账、CPU 差分、JALR 复现和反压扫描 |
| `make -C sim/upgrade all` | Verilator 阵列、DMA、SoC、随机压力和重放自测 |
| `make difftest` | 单独运行 CPU 差分及定向复现 |
| `make sweep` | 重测随机曲线，逐行比对归档数据 |
| `make figures` | 从归档 CSV 和 MMIO 验收记录重绘三张 PNG |
| `make audit` | 扫描 Git 暂存快照。用 `git config --local core.hooksPath .githooks` 启用提交前检查 |

## 贡献范围与局限

基于 [liangkangnan/tinyriscv](https://github.com/liangkangnan/tinyriscv/tree/7cb8c8aa0676a27bacb574a80ac20a3c4508c939) 二次开发，采用 [Apache-2.0](LICENSE)。[NOTICE](NOTICE) 列出修改与归属。[原 MMIO 实验](docs/systolic_npu_report.md)位于 `rtl/perips/npu/` 与 `tests/npu_bench/`，升级设计及验证位于 `rtl/upgrade/` 与 `sim/upgrade/`，CPU 差分位于 `tools/difftest/` 与 `tb/difftest/`。

当前仅验证 RTL 仿真，尚未综合、评估时序功耗或上板。共享 RAM 没有模拟真实 DDR 和缓存一致性。DMA 最多一个突发在途，未覆盖跨 ID 乱序。CPU ISS 未联合验证 MMIO、CSR、中断与异步 DMA。不同阵列的周期比不直接等于同频、同面积或实测时间的收益。
