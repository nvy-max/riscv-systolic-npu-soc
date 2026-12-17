**中文** · [English](README_EN.md) · [交互演示 Live Demo](https://nvy-max.github.io/riscv-systolic-npu-soc/)

# RISC-V Systolic NPU SoC · v2.0.0

![Nangate45 上的 4×4 NPU 最终 GDSII 全景，KLayout 渲染](docs/figures/npu4x4_gdsii_full.png)

从 RV32IM 指令级差分、INT8 脉动阵列、AXI DMA 与中断，到量化编译、手写数字识别和 45 nm 开放工艺库物理实现。本仓库整合两套实验的源码、可复现脚本和原始统计，供数字 IC 教学与工程审查使用。

**4×4 矩阵乘从 356 降至 151 拍，360 张独立测试图整数识别准确率 97.50%，4×4 后端完成 0 路由 DRC 的 GDSII。** 周期来自 SoC RTL 仿真，频率与功耗来自模型估算。报告保留未提速的布局反例、量化精度损失及工具差异。

[架构规格](docs/arch_upgrade_spec.md) · [NPU 验证报告](docs/heterogeneous_npu_report.md) · [DiffTest](docs/difftest_report.md) · [综合 PPA](docs/ppa_report.md) · [真实 AI 推理](docs/e2e_ai_inference_report.md) · [物理后端](docs/gdsii_pnr_report.md)

## 系统架构

双击 [docs/index.html](docs/index.html) 即可离线浏览。运行 `python3 scripts/export_site_data.py --check` 核对站点数据，去掉 `--check` 可重新导出。若需重采 DMA 波形，先完成 `make all`，再运行 `python3 scripts/capture_site_trace.py` 及导出命令。观测模块只读取 SoC 信号，采样范围为首条命令入队至首个 IRQ 清除。

```mermaid
flowchart TB
    data["digits · 固定训练/测试划分"] --> ptq["PyTorch 训练 + PTQ"]
    ptq --> compiler["Python 编译器<br/>紧凑块 + 定点参数 + 静态调度"]
    compiler --> fw["RV32IM 裸机 C 固件"]
    ptq --> golden["独立 Python 整数 GEMM"]

    subgraph soc["TinyRISC-V + NPU · Verilator"]
        cpu["TinyRISC-V · RV32IM"] <-->|RIB| ram["共享 RAM"]
        cpu -->|MMIO| q["Command FIFO · 8 项<br/>LOAD / COMPUTE / STORE / FENCE"]
        q --> dma["AXI4 Burst DMA"]
        dma <-->|32-bit INCR| ram
        dma <--> sp["Ping-Pong Scratchpad<br/>Bank 0 / Bank 1"]
        q --> pe["4×4 / 8×8 INT8 阵列<br/>INT32 累加"]
        sp <--> pe
        q -->|完成 / 错误| irq["IRQ"]
        irq -->|CLINT| cpu
    end
    fw --> cpu
    ram --> trace["RAM 写回与中间张量"]
    trace --> compare["Bit-Exact 比较"]
    golden --> compare

    subgraph diff["独立 CPU DiffTest"]
        program["ISA / 随机 / JALR 定向程序"] --> dut["原版 CPU + 提交监视器"]
        program --> iss["Python RV32IM ISS"]
        dut --> check["逐条 PC / 指令 / 写回 / GPR 比较"]
        iss --> check
        check --> replay["首个分歧与重放"]
        replay -.-> program
    end
```

命令队列按 bank 所有权与依赖调度，允许下一块 LOAD 与当前块 COMPUTE 重叠。STORE 收到写响应后释放 bank，FENCE 等待在途工作完成并触发 IRQ。CPU 通过既有取指互锁等待中断。解耦思路参考香山 XSAI/CUTE，当前实现为 Verilog/SystemVerilog。

## 六层成果与审查证据

| 层次 | 已验收结果 | 源码与数据 |
|---|---|---|
| 处理器与 DiffTest | RV32IM 的 47 个 ISA、50 个随机程序逐条比对 **31,609 条动态提交**。独立定向用例定位与上游 [Issue #18](https://github.com/liangkangnan/tinyriscv/issues/18) 相同的 JALR 目标 bit 0 未清零缺陷 | [ISS 与驱动](tools/difftest/) · [提交监视器](tb/difftest/) · [报告](docs/difftest_report.md) |
| 异构 NPU 架构与验证 | AXI4 Burst DMA、Ping-Pong、8 项命令 FIFO 与 IRQ。4×4 **356→151 拍，2.36×**，原生 8×8 **2,393→233 拍，10.27×**。4×4 阵列执行 8×8 旧布局需 2,400 拍，比 MMIO 慢 7 拍。256 次随机矩阵测试、159,072 个 INT32 写回字、0–8 拍 AXI 反压与跨 4 KiB 边界检查通过 | [升级 RTL](rtl/upgrade/) · [验证平台](sim/upgrade/) · [60 组配置](docs/npu_profile.csv) |
| 综合、时序与功耗 | Nangate45 typical。4×4 **49.74 kGE、511.03 MHz、11.27 mW**，8×8 **185.22 kGE、444.54 MHz、42.51 mW**。功耗均为 200 MHz 估算，DMA 面积占比 2.39% / 0.67% | [Yosys / OpenSTA](sim/upgrade/syn/) · [PPA CSV](docs/ppa_summary.csv) |
| 量化与极简编译器 | 训练集校准 PTQ，将 64→32→10 MLP 的输出补到 16 维。生成紧凑 8×8 分块、静态 LOAD / COMPUTE / STORE 调度、INT32 偏置与定点 mult / shift | [训练与参考模型](apps/digit_mlp/) · [布局编译器](apps/digit_mlp/compiler/) · [量化参数](docs/digit_mlp/ptq.json) |
| 端到端整数 AI 推理 | 360 张独立测试图 **351 张正确，97.50%**。四种路径合计 1,440 次推理、23,040 个 INT32 logits 逐位一致。Batch=1 **1.37×**，Batch=8 **3.62×**，分块有效 MAC 占比从 11.56% 升至 92.50%，后者折算 **110,968 FPS @444.54 MHz** | [裸机固件](apps/digit_mlp/firmware/) · [逐图参考](docs/digit_mlp/golden.jsonl) · [周期与预测](docs/digit_mlp/) |
| 4×4 物理后端 | OpenROAD RTL-to-GDSII，Die **315.815 × 315.815 µm**，**59.67 kGE、522.99 MHz、15.70 mW @200 MHz**。344,898 µm 详细布线线长，5 轮收敛至 **0 路由 DRC**。相对同版综合主频 +2.34%，移除 SPEF 为 525.07 MHz，内置 STA 复核为 522.21 MHz | [后端脚本](sim/upgrade/pnr/) · [统计](sim/upgrade/pnr/reference/summary.json) · [最差路径](sim/upgrade/pnr/reference/critical_path.txt) |

测试种子、计时窗口与比较点见各报告。JALR 用例保留上游行为，复现成功时会捕获预期的 PC 分歧。CPU 差分与 NPU 的矩阵黄金比对分别运行。

## 矩阵乘消融与数据布局

![端到端周期及相对 MMIO 提速](docs/figures/ablation_speedup.png)

| 同一矩阵任务 | 物理阵列 | 路径 | 周期 | 相对该任务 MMIO |
|---|---|---|---:|---:|
| 4×4 | 4×4 | MMIO 基线 | 356 | 1.00× |
| 4×4 | 4×4 | DMA，紧凑 single / ping | **151** | **2.36×** |
| 8×8 | 4×4 | MMIO 基线 | 2,393 | 1.00× |
| 8×8 | 4×4 | DMA，旧布局 gather-ping | **2,400** | **0.997×，反慢 7 拍** |
| 8×8 | 4×4 | DMA，紧凑 single | 2,007 | 1.19× |
| 8×8 | 4×4 | DMA，紧凑 ping | 1,915 | 1.25× |
| 8×8 | 8×8 | DMA，紧凑 single / ping | **233** | **10.27×** |

151 拍场景只有一个块，单、双 bank 持平。8×8 任务在 4×4 阵列上的双缓冲收益为 2,007→1,915 拍，节省 92 拍。10.27× 同时包含紧凑布局和原生阵列扩展的收益。

![8×8 任务的旧布局与紧凑布局对比](docs/figures/layout_impact.png)

旧布局收集与散回增加 **485 拍**，抵消了双缓冲收益。紧凑路径的预排布成本在计时外，适用于生产者直接提供紧凑块、或可摊销转换成本的情况。图表使用相同输入组，矩阵尺寸、阵列尺寸与内存延迟均可在 [CSV](docs/npu_profile.csv) 中定位。

![AXI 随机停顿与 SoC 固定延迟对比](docs/figures/axi_backpressure.png)

随机扫描对 AR / AW / W / R / B 通道分别施加 0–g 拍间隔，g 从 0 到 8，共 1,152 次运行。右侧 SoC 固定延迟仅实测 0、4、8 拍三个点。两类测量窗口与样本分位数见 [反压数据](docs/axi_random.csv) 和 [NPU 报告](docs/heterogeneous_npu_report.md)。

## 真实手写数字识别

![360 张测试图的混淆矩阵及真实预测](docs/figures/e2e_digit_accuracy_samples.png)

使用 scikit-learn 内置 `load_digits` 的 1,797 张图，固定种子分层划分 1,437 张训练与校准、360 张独立测试。CPU 和 NPU 都执行 INT8 输入与权重点积、INT32 累加和偏置，以及整数重缩放。裸机 C 不使用浮点。主指标在前 10 个 INT32 logits 上取最大值，准确率 97.50%。输出先缩成 INT8 再分类时为 **97.22%**，报告保留了发生舍入并列的具体错例。

```text
z = sum(x_int8 * w_int8) + bias_int32
q = clip((z * mult + 2^(shift-1)) >> shift, lower, 127)
```

隐藏层 `lower=0` 合并 ReLU，末层 `lower=-128`。编译器检查重缩放乘加范围，并将最后 6 个无效输出通道补零。

![Batch=1 与 Batch=8 的端到端推理分解](docs/figures/e2e_batch_speedup.png)

| 执行路径 | Batch | 周期/图 | 同批 CPU 加速比 | 折算 FPS | 摊销 µs/图 | 整批 µs |
|---|---:|---:|---:|---:|---:|---:|
| 纯 CPU | 1 | 14,845.89 | 1.00× | 29,944 | 33.40 | 33.40 |
| CPU + NPU | 1 | 10,814.89 | **1.37×** | 41,104 | 24.33 | 24.33 |
| 纯 CPU | 8 | 14,514.26 | 1.00× | 30,628 | 32.65 | 261.20 |
| CPU + NPU | 8 | 4,006.01 | **3.62×** | **110,968** | **9.01** | **72.09** |

Batch=1 到 Batch=8 的**分块有效 MAC 占比**由 11.56% 提高至 92.50%，分母为每批实际发出的 40 个 8×8×8 块乘。计入波前填充和排空后，阵列活跃期间有效利用率为 4.20% / 33.64%，端到端为 0.34% / 0.92%。

周期含输入搬运、两层乘法、跨 K CPU 归并、IRQ、定点后处理与分类。离线排布、启动和权重首次驻留在计时外。FPS 和时间按 **444.54 MHz 的 NPU 综合频率**等频换算，CPU 与整颗 SoC 尚无该频率的时序保证。Batch=8 的 9.01 µs 为摊销时间，一批响应需 72.09 µs，未计入等待凑批。

## 综合 PPA 与物理实现

![Nangate45 综合 PPA 汇总](docs/figures/ppa_summary.png)

| 阶段 | 阵列 | 标准单元面积 µm² | kGE | 理论 Fmax MHz | 功耗 mW @200 MHz |
|---|---|---:|---:|---:|---:|
| Post-Synthesis / Pre-Layout | 4×4 | 39,690.924 | 49.738 | 511.03 | 11.27 |
| Post-Synthesis / Pre-Layout | 8×8 | 147,805.560 | 185.220 | 444.54 | 42.51 |
| Post-Route，原版 OpenSTA | 4×4 | 47,612.936 | 59.665 | **522.99** | **15.70** |

4×4 最终核心面积 91,814.688 µm²，标准单元利用率 51.86%，插入 164 个 CTS 缓冲器和 660 个 hold 修复缓冲器。布线违例依次为 **4,352→587→270→3→0**，详细金属线长 344,898 µm。内存峰值 1.28 GiB。

![最终 GDSII 的标准单元行、过孔与互连细节](docs/figures/npu4x4_gdsii_zoom.png)

物理优化后的单元驱动能力与时钟偏斜抵消部分 RC 代价，原版 OpenSTA 的主频相对历史基线提高 2.34%。固定最终网表时，无 SPEF 的结果为 525.07 MHz，加入 SPEF 后为 522.99 MHz。OpenROAD 内置 STA 得到 522.21 MHz，其自身前布局参考为 544.14 MHz。两套工具的功耗估算差异较大，完整数据见 [后端报告](docs/gdsii_pnr_report.md)。

## WSL2 / Ubuntu 复现

基础功能验证需要 Git、GNU Make、C++、Verilator、Icarus Verilog、RISC-V GCC 和 Python 3。本次验收使用 Ubuntu 26.04、Verilator 5.032、RISC-V GCC 14.2.0 和 Icarus 12.0。工具链或数值库版本变化可能改变周期及重新训练结果，各报告记录了固定版本。

```bash
git clone https://github.com/nvy-max/riscv-systolic-npu-soc.git
cd riscv-systolic-npu-soc
git checkout v2.0.0
make prepare
make all
```

`make prepare` 从固定上游提交恢复运行需要的未修改文件并校验 SHA-256。已有对应上游 Git 仓库时，可用 `TINYRISCV_SRC=../tinyriscv make prepare` 离线恢复。请预装上述基础工具及交叉编译器。综合与后端目标按需取得工艺数据和预编译 EDA 工具。

| 根目录命令 | 对应入口与结果 |
|---|---|
| `make all` | 功能验证、DiffTest、60 组数据与反压复现。NPU 单独入口为 `make -C sim/upgrade all` |
| `make ppa` | 用户态准备 sv2v / Yosys / OpenSTA，串行综合 4×4 和 8×8，并核对 PPA 归档 |
| `make ai-demo` | 训练、量化、布局、两套裸机固件、全部测试图推理及归档比对。直接入口为 `make -C sim/upgrade ai-demo` |
| `make pnr` | 仅 4×4，预编译 OpenROAD、CTS、详细布线、提取、分析和 KLayout 出图。直接入口为 `make -C sim/upgrade pnr` |

AI 实验需要固定版本 PyTorch、NumPy、scikit-learn 与 Matplotlib，安装步骤见 [AI 报告](docs/e2e_ai_inference_report.md#reproduce)。后端部署采用用户态预编译包，需要报告指定的 Python 解释器与共享库，详见 [后端环境](docs/gdsii_pnr_report.md#reproduce)。默认顺序运行、最多两个编译或 OpenROAD 线程，关闭全量波形，适配 7.6 GiB WSL2。

GDSII、DEF、SPEF、ODB 和所有大型中间文件不进入 Git。运行 `make pnr` 会在 `sim/upgrade/pnr/build/` 生成 `npu_top.gds`，可用 KLayout 打开。执行 `make -C sim/upgrade/pnr archive` 可对照验收归档检查版图、网表、寄生参数与 PPA。如需另行分发 GDSII，可作为 GitHub Release 附件发布。

## 工程边界与贡献范围

- **评估层级**。RTL 周期、Post-Synthesis、Post-Route 使用不同物理假设。综合和布线 PPA 仅覆盖 NPU 子系统，CPU、共享 RAM 和互连不在面积与时序边界内。尚未 FPGA 上板或流片。
- **存储与内存**。Scratchpad 与队列映射为 DFF 和组合逻辑，未使用 SRAM Macro。共享 RAM 不代表真实 DDR 或缓存一致性，DMA 最多一个突发在途，未覆盖跨 ID 乱序。
- **物理签核**。Nangate45 typical 单角，天线检查虽返回 0，但技术 LEF 缺少天线比值阈值，无法确认工艺合规。未含 I/O Pad Ring、晶圆厂 Sign-off DRC/LVS、全角 OCV/SI、EM/IR 与硅片实测。
- **验证范围**。CPU ISS 未联合验证 NPU MMIO、特权 CSR、中断和异步 DMA。矩阵写回与中断由独立测试台检查。功耗为默认输入 activity=0.1 的无向量估算，未使用真实推理 VCD/SAIF。
- **归属**。基于 [liangkangnan/tinyriscv](https://github.com/liangkangnan/tinyriscv/tree/7cb8c8aa0676a27bacb574a80ac20a3c4508c939) 二次开发，项目代码采用 [Apache-2.0](LICENSE)，原始声明与修改范围见 [NOTICE](NOTICE)。原 MMIO 基线、升级 RTL、DiffTest、AI 编译器、综合和后端各保留独立目录。未修改的上游依赖通过固定清单获取，外部工具与工艺库遵循其各自许可证。

[版本范围与归档门禁](docs/release_v2.md)。本地提交前可执行以下命令，启用随仓库提供的审计钩子。

```bash
git config core.hooksPath .githooks
make audit
```
