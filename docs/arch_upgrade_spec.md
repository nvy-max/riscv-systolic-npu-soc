# TinyRISC-V 异构加速 SoC 微架构规格书

**版本 v1.0 · 2026-12-15 · 设计冻结**

G0 记录原 MMIO 硬件的实测行为。其余章节定义升级版的接口、时序、软件契约与门禁。实现结果见[实验报告](heterogeneous_npu_report.md)。

| 冻结项 | 决策 |
|---|---|
| 工具和资源 | WSL2 Ubuntu 26.04，7.6 GiB 内存，Verilator 5.032，RISC-V GCC 14.2.0。RTL 限可综合 Verilog-2001 / SystemVerilog，仿真用 SV 和 Python 标准库。单任务最多 2 路编译，默认关闭波形 |
| CPU 和存储 | 保留 RV32IM、RIB、16 KiB ROM 与 16 KiB RAM 地址空间。新顶层把 s1 接至同一份双端口 RAM，s7 接控制面。单时钟，无缓存、虚拟地址和外部 DDR |
| 数据面 | 一台 32 位 AXI4 INCR DMA，读写合计最多一笔突发在途。两个完整 A/B/C bank，一台现有 `npu_systolic`，有符号 INT8 × INT8 → INT32 |
| 控制面 | 8 项 × 32 位命令 FIFO，单次 SW 原子提交，队首按序发射，DMA 与计算异步完成。FENCE 在写响应完成后退休，成功和出错均可触发电平中断 |
| 边界 | 编译时 N=4 或 8，固定方块、紧凑行主序。每次计算清零累加器。跨 K 分块由软件归并，v1 无硬件累加到旧 C、二维步长描述符或新 CPU 指令 |

## 1. 现有实现与实测瓶颈

### 1.1 审查依据

两套实验共享上游 `7cb8c8a`。发布版按用途恢复未修改的依赖，使用独立编译清单隔离 NPU 和 DiffTest。AXI 设计参考 verilog-axi `516bd5d`。

| 代码入口 | 已核对的行为及其约束 |
|---|---|
| [原报告](systolic_npu_report.md) · [固件](../tests/npu_bench/main.c#L110) · [链接脚本](../tests/npu_bench/link.ld) · [SoC 测试台](../sim/npu_bench/npu_bench_tb.v) | 每种尺寸 8 例，固定随机种子 `0x400f1c2d`。计时包含调用、栈、三重分块循环和 RAM 落盘。输入生成和逐元素检查在区间外。原数组行距固定为 8 个元素，4×4 子块在 RAM 中不紧凑 |
| [MMIO](../rtl/perips/npu/npu_mmio.v) · [阵列](../rtl/perips/npu/npu_systolic.v#L17) · [独立激励](../sim/npu/npu_mmio_tb.v) · [黄金模型](../sim/npu/verify_npu.py) | 行主序小端，输出驻留。START 清零，忙时禁止重启，DONE 保持到下次接受启动。原 NumPy 模型先扩到 INT32 再做矩阵乘。原脚本运行 Icarus，默认测 4 和 3，3 用于检查尾字节 |
| [顶层](../rtl/soc/tinyriscv_soc_top.v) · [总线](../rtl/core/rib.v#L127) · [RAM](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/perips/ram.v) · [流水线控制](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/core/ctrl.v) | m3 串口调试 > m0 访存 > m2 JTAG > m1 取指。s1/s7 接收去掉最高 4 位的局部地址，组合读、上升沿写，没有从端 ready 或读使能。m0 使用 RIB 会阻塞取指。直接在 s1 串入可变延迟 AXI 从端会改变 CPU 时序 |
| [差分驱动](../tools/difftest/difftest.py#L97) · [ISS](../tools/difftest/iss.py#L103) · [随机生成](../tools/difftest/fuzz_gen.py) · [提交监视](../tb/difftest/tinyriscv_difftest_tb.v) | 影子有效位过滤气泡，DIV/REM 延迟提交，下降沿采样 PC、指令、rd、写回值和 32 个 GPR。ISS 没有 MMIO、特权 CSR、IRQ 或异步 DMA 模型，存储效果靠后续读取观察。原 `x26/x27` 结束签名与 NPU 邮箱不同 |
| [本仓库压力激励](../sim/upgrade/stress.cpp) · [读 DMA](https://github.com/alexforencich/verilog-axi/blob/516bd5dadc3365b7f9e225d2af8fe0b8d804fe53/rtl/axi_dma_rd.v) · [写 DMA](https://github.com/alexforencich/verilog-axi/blob/516bd5dadc3365b7f9e225d2af8fe0b8d804fe53/rtl/axi_dma_wr.v) · [RAM](https://github.com/alexforencich/verilog-axi/blob/516bd5dadc3365b7f9e225d2af8fe0b8d804fe53/rtl/axi_ram.v) | 借鉴描述符锁存、4 KiB 分段、五通道独立反压和保护字检查。原 DMA 实验使用 16 位地址、允许非对齐，原 RAM 无 RIB 口。新设计用专用小型 DMA 和共享 RAM 适配器，避免截断物理地址或维护两份内存 |

### 1.2 356 拍如何分配

**优先消除回读循环。** 4×4 的 16 次读 C、16 次写 RAM 及其循环共占 186 拍。A/B 输入循环占 58 拍。二者共 244 拍，占 68.54%。单纯把轮询换成中断只能针对其中 8 拍独占等待，ISR 还会引入保存和恢复开销。中断应按批次使用。

Verilator 与 Icarus 在重新编译的同一 ROM 上逐拍交叉检查。8 个样本的边界完全一致。为使五项可相加，把入口准备分配给输入，把收尾分配给输出。另列出净循环和公共开销，避免把函数开销当作总线占用。下表的 t 是**闭区间**，数组忙时同时执行的轮询只计入计算。

| 五项互斥归因 | 相对拍 t | 每例周期 | 占 356 | 8 例总周期 | 其中真正发生的操作 |
|---|---:|---:|---:|---:|---|
| 数据写入，含准备 | 0–103 | 104 | 29.21% | 832 | 前置 46 + 输入循环 58。8 次 RAM 读，A/B 各 4 次 MMIO 写 |
| 控制启动 | 104 | 1 | 0.28% | 8 | `SW 1 → 0x70000000` 且阵列空闲，接受一次 START |
| 阵列计算 | 105–114 | 10 | 2.81% | 80 | 10 个有效推进沿，包含第一次状态读 |
| 轮询等待，扣除重叠 | 115–122 | 8 | 2.25% | 64 | 再读状态，检查 DONE，退出分支 |
| 结果回读，含收尾 | 123–355 | 233 | 65.45% | 1,864 | 回读循环 186 + 外层循环退出、恢复寄存器、返回与结束采样 47 |
| **合计** | **0–355** | **356** | **100%** | **2,848** | **每例 s7 合计 27 个访问沿，含两次 STATUS 读** |

按代码段独立列账为 `46 + 58 + 1 + 10 + 8 + 186 + 47 = 356`。其中公共开销 93 拍，占 26.12%。若按 CPU 视角，启动后的轮询段为 t105–122 共 18 拍，其中 10 拍与阵列重叠。只统计 s7 访问沿则为 8 写 + 1 启动 + 2 状态读 + 16 结果读。三种口径不可相加。

| 测量锚点 | 上升沿采样，在非阻塞赋值更新前读取 |
|---|---|
| 输入与启动 | t46 的 EX PC 为 `0x0d8`。读 A/B 源字在 49、54、63、68、77、82、91、96。写 A 在 53、67、81、95，写 B 在 59、73、87、101。102 为循环分支，103 为取指气泡，104 为真正的 `PC=0x108` 写启动 |
| 完成与轮询 | s7 读 `+4` 在 110 返回 1，118 返回 2。114 沿更新最后一项，沿后 DONE=1，115 沿首次采到高。122 为 `PC=0x124` 退出判断，123 为 `PC=0x128` |
| 回读与收尾 | 对 r,c ∈ [0,3]，读 C 在 `129+46r+10c`，写 RAM 在 `132+46r+10c`。最后一读 297，最后一写 300，308 为 `PC=0x164` 行循环结束，309 为 `PC=0x168`。355 时 ID 采结束计数值 |
| 核验方法 | 用 `m0_req_i && m0_addr_i[31:28]==7` 加方向、局部地址和 s7 写使能识别事务。本基准关闭调试主机。不能仅用 EX PC 或 s7 默认地址判定访问，气泡可能保留相同 PC |

**计数器旁路造成 1 拍差异。** 令 S、E 为 `0x560`、`0x574` 两条读 cycle 指令写回的值。按硬件原始计数 `Craw` 的 `(S,E]` 取样，`t=Craw−S−1`。第一组 S=2021，E=2377。两条指令的 EX 沿为 2023、2378，相隔 355 拍。原因是 `0x55c` 的软件结束计时和 `0x560` 连续读同一 CSR，[译码](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/core/id.v#L270)对 CSRRS 置写使能，[执行级](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/core/ex.v#L830)送出旧值，[CSR 旁路](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/core/csr_reg.v#L142)让后一次读取沿用了前一次的值。t0 属于计时开销。t356 只用于取回 E，不再收费。保留 356 作为历史基线，新旧方案另用同一个无相邻 CSR 读的测试框架对比。

| 复测场景 | 软件周期 | 硬件周期 | 结论 |
|---|---:|---:|---|
| 原 N=4，4×4，8 例 | 4,528 | 2,848 | 566 / 356 ≈ 1.590× |
| 原 N=4，分块 8×8，8 例 | 27,472 | 19,144 | 每例 8 次启动、2,393 拍。两组共检查 640 个 INT32，72 次启动 |
| 原阵列独立 N=4 / N=8 | — | 10 / 22 拍 | Verilator 各 100 组，独立 Python 整数黄金比对 1,600 / 6,400 个字全通过。N=8 为原生阵列，区别于上行的分块实验 |

`10/356=2.81%` 表示阵列忙时间占比。若按每 PE 每拍最多 1 MAC 计，阵列内部有效槽利用率为 `64/(16×10)=40%`，端到端为 `64/(16×356)=1.12%`。每个数字都要注明分母。

## 2. 系统边界与接口

新文件置于 `rtl/upgrade/`，顶层名 `tinyriscv_npu_dma_top`。原 `tinyriscv_soc_top`、`ram`、`npu_mmio` 和现有仿真入口保持独立。新顶层沿用原 CPU、RIB、调试口、定时器、GPIO、UART、SPI、ROM，仅替换 s1 和 s7 的实例，在顶层接入 IRQ。沿用 `u_tinyriscv`、`u_rom._rom`、`u_ram._ram`、`u_rib` 层次，便于复用邮箱和提交观测。

```mermaid
flowchart LR
    CPU[RV32IM] <-->|m0 数据 / m1 取指| RIB[RIB]
    RIB <-->|s0| ROM[16 KiB ROM]
    RIB <-->|s1 组合读 / 同步写| RAM[共享 RAM 16 KiB]
    RIB <-->|s7| CS[CSR 与 IRQ]
    CS -->|电平| INT["int_flag 1"]
    INT --> CPU
    CS --> Q[8 项 FIFO 与依赖检查]
    Q --> DMA[32 位 Burst DMA]
    DMA <-->|AXI4| AD[单事务 RAM 适配器]
    AD <-->|端口 B| RAM
    DMA <-->|逐字| SP[双 bank A/B/C]
    Q --> EX[计算控制]
    EX --> PE[现有脉动阵列]
    SP -->|完整 A/B| PE
    PE -->|整块 C| SP
```

### 2.1 端口清单

方向均相对表中模块。方括号内为位宽，省略即 1 位。所有时序模块都输入 `clk,rst`，同域上升沿采样，TinyRISC-V 的 `rst=0` 同步复位。内部 AXI 使用同一个 `clk` 和低有效 `aresetn=rst`，复位期间双方 VALID 为零，解除复位后下一有效沿开始工作。所有 pulse 均为一拍。V/R 表示发送端输出 valid、接收端返回 ready，两者同时为 1 的上升沿完成一次转移。

| 模块 | 输入 | 输出 / 双向 |
|---|---|---|
| `tinyriscv_npu_dma_top` | clk, rst, delay_i[4], uart_debug_pin, uart_rx_pin, jtag_TCK, jtag_TMS, jtag_TDI, spi_miso | compute_active, dma_active, over, succ, halted_ind, uart_tx_pin, jtag_TDO, spi_mosi, spi_ss, spi_clk。双向 gpio[2]。AXI、IRQ 仅内部连接。新版 over / succ 低有效，由 s1 邮箱 PASS / FAIL 写入驱动 |
| `npu_top`，s7 | addr_i[32], data_i[32], we_i，AXI 从端返回信号 | data_o[32], irq_o, compute_active, dma_active，§3 全套 AXI 主端输出 |
| `npu_top` 内 CSR 和命令队列 | s7、DMA/计算完成与错误 | RUN、两个 bank 的状态、IRQ、读数据、引擎启动及地址 |
| `npu_dma32` | start, store, bank, x[11], y[11], c_word[32]，AXI 返回 | busy, done, error[8], sp_bank, ab_we, ab_sel, ab_idx[4], ab_word[32], c_idx[6]，AXI 主端输出 |
| `npu_tiles`，合并执行控制与寄存器组 | start, bank, sp_bank, ab_we, ab_sel, ab_idx[4], ab_word[32], c_idx[6] | busy, active, done, c_word[32]。内部平铺 A/B[8N²]、C[32N²] 连接一份原阵列 |
| `axi_ram_port` | delay_i[4]、§3 主端输出，mem_rdata[32] | §3 主端输入，mem_en, mem_we, mem_idx[12], mem_wdata[32] |
| `rib_dma_ram`，s1 | addr_i[32], data_i[32], we_i，来自适配器的 mem_en, mem_we, mem_idx[12], mem_wdata[32] | data_o[32]、mem_rdata[32] |

队首等待期间保持，发射时引擎锁存 bank 与偏移，后续从锁存值取数。DMA 的 done/error 和执行器的 done 直接对应本引擎唯一在途 bank，DMA 的 error 非零即错误事件。active 为阵列推进拍，busy 还包括捕获阶段。

### 2.2 RAM 与软件所有权

| 物理字节地址，含首尾 | 容量 | 归属 |
|---|---:|---|
| `0x00000000–0x00003fff` | 16 KiB | 原 s0 ROM，DMA 不可达 |
| `0x10000000–0x100000ff` | 256 B | 原邮箱，首字最后写 PASS/FAIL |
| `0x10000100–0x10000fff` | 3,840 B | 新固件 .data/.bss，链接时检查边界 |
| `0x10001000–0x10002fff` | 8 KiB | 两页共享 DMA 池，固定基址 P=`0x10001000`，固件以固定指针访问，链接脚本将池排除在普通段外，包含 A/B/C 和保护字 |
| `0x10003000–0x10003fff` | 4 KiB | 栈，SP 初值 `0x10004000` 向下生长，保留嵌套调用与 ISR 空间 |
| `0x70000000` 起 | s7 | §6 寄存器与旧窗口。s2–s5 不变 |

- 仅新固件链接脚本划分 DMA 池，旧固件在原地址运行。CPU 端 A 组合读，写使能沿更新整字，索引 `addr_i[13:2]`，先检查 `addr_i[31:14]==0`，保留 CPU 的 SB/SH 读改写语义。越界读零、写忽略。第二端口 B 仅由适配器使用，检查完整物理地址后减去 `0x10000000` 再取字索引。两个端口由同一数组驱动，复位不清 RAM。
- 可测性端口 delay_i 在测试期间保持常数，每个数据拍额外插入指定数量的空拍，生产配置绑零。compute_active 和 dma_active 分别输出阵列有效推进和 DMA 非空闲状态。B 口读请求采样旧字，进入 R 保持寄存器，允许每拍发一字。W 握手即写入 RAM。CPU 与 DMA 可以同时访问不同字。CPU 与 B 同字双读允许，同字一写即为软件所有权违例，测试台必须报错。仿真定义同沿读旧值、双写 CPU 优先，不依赖器件的跨端口冲突模式。
- 从成功入队开始至对应 FENCE 完成，CPU 和调试主机不得改源或读写目标，启动前写好输入并执行编译器内存屏障，完成后再执行读屏障。本核同步 RAM 无写缓冲。源可共享只读，批内各 C 区互斥且与源不重叠。后续批次依赖前一批 C 时插入 FENCE。驱动以扩展位宽检查范围、重叠和对齐，硬件检查命令编码与范围，跨命令别名由软件和验证记分板检查。
- 原固件 `lhs/rhs` 行距为 8 B，`hw_result` 行距为 32 B。N=4 单块若沿用此 ABI，须先把源行打包为 4 B，再把结果从 16 B 行距散回 32 B 行距。禁止直接 DMA 连读 16 B 跨过这些间隙。性能验收分开报告原布局与生产方直接写紧凑块的代价。

## 3. AXI4 数据面

使用 [Arm IHI 0022 通道依赖](https://documentation-service.arm.com/static/651c285c15583d1bff972f94#page=44)与[突发边界](https://documentation-service.arm.com/static/651c285c15583d1bff972f94#page=50)约束。单主单从，逻辑 ID 恒 0，省略 ID、USER、QOS、REGION，LOCK=0、普通数据访问。下表为实际端口，方向相对 DMA。全宽 INCR，最多 16 拍，AW 与 W 独立。

| 通道 | 主端输出 | 主端输入 |
|---|---|---|
| AR | arvalid, araddr[32], arlen[8], arsize[3]=2, arburst[2]=1 | arready |
| R | rready | rvalid, rdata[32], rresp[2], rlast |
| AW | awvalid, awaddr[32], awlen[8], awsize[3]=2, awburst[2]=1 | awready |
| W | wvalid, wdata[32], wstrb[4]=15, wlast | wready |
| B | bready | bvalid, bresp[2] |

- 地址按字对齐。每次从当前字节地址 a 发 `b=min(剩余字数,16,(4096−(a&4095))/4)` 拍，AxLEN=b−1。最后一拍后才进入下一突发，写需再等 B。A、B 各自起一组读突发，C 单独写。示例 0x10001ffc 起的 4 字读拆为 1+3。禁止提前截低位、零长度和回绕。
- 发送方独立置 VALID，不等 READY。反压期间保持 VALID、数据、地址、LEN、LAST 稳定。仅握手推进计数。AW 与首个 W 可同拍或任意先后完成，独立记账，二者都完成且 WLAST 已被接收才等 B。RAM 从端允许先接地址再开放 W。AR 握手后逐拍接 R，必须核对每个 RRESP 与最后一拍位置。写回可见性以最后一个 OKAY B 握手为准。
- 非 OKAY 记错，异常 R 数据不得发布为 READY，收完当前读突发再停。早到 RLAST 立即报错，缺少 RLAST 在预期末拍报错，协议损坏需联动复位从端。错误不回滚已写的 C。无响应由仿真超时判失败，硬件不凭空撤销有效传输。正常软件恢复须等引擎空闲。

## 4. Bank 与计算时序

| ARRAY_SIZE | A/B 各字数 | C 字数 | 单 bank / 总字节 | 阵列推进 | 每块最低数据拍 |
|---:|---:|---:|---:|---:|---:|
| 4 | 4 | 16 | 96 / 192 | 10 | 24 |
| 8 | 16 | 64 | 384 / 768 | 22 | 96 |

逻辑局部字节地址为 `bank×0x200 + 区偏移 + 4×字索引`，区偏移 A=0、B=0x40、C=0x100。有效长度分别为 N²、N²、4N² 字节，空洞不分配。每个 bank 由平铺寄存器组成，固定索引上限 4 位和 6 位，字 0 对应最低位。PE 接完整 A/B，C 在完成后一拍整块捕获，独立于 DMA 字接口。编译通过 `-GARRAY_SIZE=4` 或 `8`，驱动、仿真和 RTL 使用相同 N。越界参数不得进入回归。

```mermaid
stateDiagram-v2
    [*] --> FREE
    FREE --> LOAD: 发射并锁存读 bank
    LOAD --> READY: B 矩阵最后 R 成功
    READY --> EXEC: 阵列接受启动
    EXEC --> RESULT: DONE 后捕获 C
    RESULT --> STORE: 锁存写 bank
    STORE --> FREE: 最后 B 成功
```

每个 bank 独立经历上述状态，编码依次 0–5。交换由命令的 bank 位及当前所有权决定，无全局无条件翻转。一次计算独占本 bank 到 C 捕获。启动沿记 s，s+1 至 s+3N−2 推进，s+3N−1 沿检测保持的 DONE 并捕获，下一拍可再启动。禁止依据粘滞 DONE 重复完成。没有第二个空 bank 时队首等待。DMA 与计算并行时 bank 必须不同，单缓冲软件只用 bank 0。

## 5. 异步指令与依赖

借鉴 [XSAI 控制缓冲](https://docs.xiangshan.cc/projects/design/zh-cn/kunminghu-v2r2a/backend/CtrlBlock/AMUCtrlBuffer/)与 [CUTE 任务调度](https://docs.xiangshan.cc/projects/design/zh-cn/kunminghu-v2r2a/cute/)的操作分离。这里用 MMIO 提交、FIFO 和 bank 所有权代替乱序窗口，保留全局屏障。无 ROB、TLB、缓存一致性或 AME 指令依赖。

| CMD[31:30] | bit29 | 其余位，未列位必须为零 | 入队预测状态变化 |
|---|---|---|---|
| 00 LOAD | bank | [21:11]=A、[10:0]=B，均为相对 P 的字偏移 | FREE → READY |
| 01 COMPUTE | bank | 无 | READY → RESULT |
| 10 STORE | bank | [10:0]=C 的字偏移 | RESULT → FREE |
| 11 FENCE | 0 | [15:0] 完成令牌 | 两个预测状态都须为 FREE |

入队按已接收的整个序列预测每个 bank 最终状态，非法次序立即报错。预测和实际状态分离。每拍最多入队、出队各一次，按沿前容量判满。没有旁路，只有队首所需资源空闲且实际状态正确才能发射，等待期间不跳过队首。发射就出队，队空不能代表完成。FENCE 在两个 bank 实际 FREE、DMA 与执行器空闲后才出队并发布令牌。下一个命令最早下一拍发射。

两块预装示例为 `00000010 40000000 20040090 80000040 60000000 a00000c0 c0000001`。对应 L0、算0、L1、存0、算1、存1、屏障。第 0 块 A/B/C 相对 P 的字节偏移为 0、0x40、0x100，第 1 块各加 0x200。算0 时预取1，存0 时允许算1。串行 DMA 无法同时读写，无法保证隐藏全部传输。

## 6. MMIO 和 IRQ

s7 基址 `0x70000000`。仅 32 位对齐 LW/SW，读无副作用，空洞读零、忽略写，复位各动态寄存器为零。原顶层保留 +0 START、+4 STATUS 和 +0x1000/2000/3000 的 A/B/C 窗口。升级顶层使用下表独立控制区，软件按所选顶层编译。

| 偏移 | 名称 | 方向 | 语义 |
|---|---|---|---|
| 0x100 | CTRL | RW | bit0 RUN。0 暂停新发射、仍可预装，1 放行。bit1 RECOVER 自清，两个引擎空闲时清队列、故障、bank 和中断，回到暂停 |
| 0x104 | STATUS | RO | [3:0] 队列长度，4 满，5 DMA 忙，6 执行器忙，7 故障，[10:8] 和 [13:11] 分别为 bank 0、1 实际状态 |
| 0x108 | CMD | WO | 一次 SW 入队。软件先查剩余空间，满写拒绝并报错 |
| 0x10c | IRQ_ENABLE | RW | bit0 屏障，bit1 故障 |
| 0x110 | IRQ_PENDING | RW1C | 同上，置位优先于同拍清除，屏蔽不丢失事件 |
| 0x114 | TOKEN | RO | 最近退休屏障的 16 位令牌，软件每批使用不同值 |
| 0x118 | ERROR | RO | 首错码，1 满、2 编码或依赖、3 越界、4 读响应、5 RLAST、6 写响应 |
| 0x11c | SIZE | RO | 当前 ARRAY_SIZE |

故障阻止后续发射，已发射的操作排空，软件丢弃故障批结果，排空后 RECOVER。未清旧事件前不重复承诺独立 IRQ 次数。IRQ 高电平为 `|(pending & enable)`。顶层 `int_flag={6'b0,npu_irq,timer0_int}`。原 [CLINT](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/core/clint.v#L100) 对非零异步请求统一报告 `0x80000004`，没有独立 NPU cause 或 mie 位。ISR 读 pending 和 timer 源区分，写 1 清除已处理位，异步返回保留 mepc。设置 mtvec 和 mstatus[7:3] 中的 MPIE、MIE，原 mret 从 bit7 恢复 bit3。CPU 未实现原生 WFI，升级顶层在取指侧识别等待指令并保持 PC、注入气泡，直到有有效 IRQ。软件先屏蔽全局中断再提交，等待源电平后开中断，防止在等待前被 ISR 清掉事件。

## 7. 分步门禁

所有命令从 NPU 工程根目录在 WSL 运行。G0 直接用文末命令。其余为本版本约定的 Make 入口，每个开发步骤先以 `verilator --lint-only -Wall` 检查新增 RTL，编译和仿真退出码必须均为零，禁止仅凭日志中的 PASS 放行。

| 顺序 | 命令 | 必要条件 |
|---|---|---|
| 1 | `make -C sim/upgrade core` | 4/8 各自独立 C++ 分块整数比对、首尾块、同银行冲突检查、实际加载与计算重叠 |
| 2 | `make -C sim/upgrade dma` | 两种 N，带停顿的从端，五通道稳定性、4 KiB 分段、满队列、非法依赖、错误响应、屏障与 IRQ 清除 |
| 3 | `make -C sim/upgrade soc` | 原始固件结果、真实 CPU 运行单/双 bank、IRQ 唤醒、结果和执行次数核对，列出时钟统计 |
| 4 | `make -C sim/upgrade stress` | 随机矩阵含补零尾块、可重放种子、反压超时、按位结果验证和延迟扫描 |
| 全部 | `make -C sim/upgrade all` | 顺序执行并保留可复核输出 |

## 附录 A · G0 无侵入复测

以下在 WSL 的临时目录重建固件和探针。使用下方 SHA-256 检查固件。探针的编译告警仅涉及原工程，G0 允许原告警，不适用于新增 RTL。使用 Python 正常模式，禁止 -O 跳过 assert。

```bash
set -euo pipefail
python3 tools/prepare.py
mkdir -p build
d=$(mktemp -d build/xs-npu-audit.XXXXXXXX)
echo "TMPDIR=$d"
mkdir -p "$d/tests/npu_bench" "$d/tools"
cp tests/npu_bench/{main.c,start.S,link.ld,Makefile} "$d/tests/npu_bench/"
cp tools/BinToMem_CLI.py "$d/tools/"
make -C "$d/tests/npu_bench" > "$d/gcc.log"
f="$d/tests/npu_bench/firmware.mem"
sha256sum "$d/tests/npu_bench"/firmware.{elf,bin,mem}
cat > "$d/observe.sv" <<'SV'
`timescale 1ns/1ps
module observe;
  npu_bench_tb b();
  `define S b.dut
  `define U b.dut.u_tinyriscv
  wire [31:0] pc = `U.ie_inst_addr_o;
  wire [31:0] idpc = `U.id_inst_addr_o;
  wire [31:0] cyc = `U.u_csr_reg.cycle[31:0];
  integer n = 0;
  reg active = 0;
  always @(posedge b.clk) if (b.rst) begin
    if (idpc == 'h560) begin
      n = n+1;
      active = 1;
    end
    if (active && n<=8)
      $display("T %0d %0d %x %x %x %x %b %b %x %x %x %b %b %b %x",n,cyc,idpc,pc,`U.ie_inst_o,`U.ex_reg_wdata_o,`S.m0_req_i,`S.m0_we_i,`S.m0_addr_i,`S.m0_data_i,`S.m0_data_o,`S.u_npu.busy,`S.u_npu.done,`S.s7_we_o,`S.s7_addr_o);
    if (pc=='h574) active = 0;
  end
endmodule
SV
rtl=(rtl/{core,debug,perips,perips/npu,soc,utils}/*.v)
args=(+firmware="$f" +rom_words="$(wc -l < "$f")")
iverilog -g2012 -Irtl/core -s observe -o "$d/b.vvp" "${rtl[@]}" sim/npu_bench/npu_bench_tb.v "$d/observe.sv"
vvp -N "$d/b.vvp" "${args[@]}" >"$d/icarus.log"
tail -4 "$d/icarus.log"
verilator --binary --timing -j 2 -Wno-fatal -Irtl/core --Mdir "$d/obj" --top-module observe "${rtl[@]}" sim/npu_bench/npu_bench_tb.v "$d/observe.sv" >"$d/vbuild.log" 2>&1 || { tail -25 "$d/vbuild.log"; exit 1; }
"$d/obj/Vobserve" "${args[@]}" > "$d/verilator.log" || { tail -10 "$d/verilator.log"; exit 1; }
tail -7 "$d/verilator.log"
grep -F 'NPU_CYCLES dimension=4x4 cases=8 software=4528 hardware=2848' "$d/verilator.log"
grep -F 'NPU_CYCLES dimension=8x8 cases=8 software=27472 hardware=19144' "$d/verilator.log"
grep -F 'NPU_BENCH_PASS compared=640 npu_starts=72' "$d/verilator.log"
echo 'dd3a270a895d5234049c84a2ddc6057576620f62811cbc869e39da1982d64bb2  '"$f" | sha256sum -c -
python3 - "$d" <<'PY'
import sys,pathlib
p=pathlib.Path(sys.argv[1])
def parse(f):
    rows=[s.split() for s in (p/f).read_text().splitlines() if s.startswith("T ")]
    assert len(rows)==357*8
    return [[r for r in rows if int(r[1])==n] for n in range(1,9)]
for j,(a,b) in enumerate(zip(parse('verilator.log'),parse('icarus.log'))):
    assert len(a)==len(b)==357
    def num(i,k):
        return int(a[i][k],10 if k==2 else 16)
    S,E=num(1,6),num(356,6)
    assert S==num(0,6)==num(0,2)-1 and E==num(355,2) and E-S==356
    for i,(x,y) in enumerate(zip(a,b)):
        assert num(i,2)==S+i+1 and x[:6]==y[:6] and x[7:9]==y[7:9] and x[12:]==y[12:]
        if x[7]=='1':
            assert x[9]==y[9] and x[11-int(x[8])]==y[11-int(x[8])]
    for i,pc in [(0,0x55c),(1,0x560),(46,0xd8),(102,0x104),(104,0x108),(110,0x118),(118,0x118),(122,0x124),(123,0x128),(308,0x164),(309,0x168),(356,0x574)]:
        assert num(i,4)==pc
    assert num(103,5)==1 and num(355,3)==0x574
    def events(lo,hi,we):
        return [i for i,r in enumerate(a) if r[7]=='1' and int(r[8])==we and lo<=num(i,9)<hi]
    assert events(0x70001000,0x70003000,1)==[53,59,67,73,81,87,95,101]
    assert events(0x70000000,0x70000004,1)==[104] and num(104,10)==1
    assert events(0x70000004,0x70000008,0)==[110,118] and (num(110,11),num(118,11))==(1,2)
    assert [i for i,r in enumerate(a) if r[12]=='1']==list(range(105,115))
    assert num(114,13)==0 and num(115,13)==1
    assert events(0x70003000,0x70003040,0)==[129+46*r+10*c for r in range(4) for c in range(4)]
    assert events(0x10000104,0x10000204,1)==[132+46*r+10*c for r in range(4) for c in range(4)]
    assert events(0x10000304,0x10000384,0)==[49,54,63,68,77,82,91,96]
    print('PROFILE_PASS',j,S,E,'CSR',E-S,'EX',num(356,2)-num(1,2))
PY
```

继续在同一 Bash 会话检查现有阵列。黄金计算使用 Python 整数，结果按低 32 位逐字比较。

```bash
for n in 4 8; do
  verilator --binary -j 2 --timing -Wno-fatal -Irtl/core --top-module npu_mmio_tb -GN=$n -GTEST_CASES=100 --Mdir "$d/m$n" sim/npu/npu_mmio_tb.v rtl/perips/npu/{npu_mmio,npu_systolic}.v >"$d/test$n.log" 2>&1 || { tail -20 "$d/test$n.log"; exit 1; }
  python3 - "$d" "$n" <<'PY'
from pathlib import Path
import sys,random,subprocess
d,n=Path(sys.argv[1]),int(sys.argv[2])
rng=random.Random(0x51a70)
words=[]; expect=[]
for t in range(100):
    a,b=([rng.randrange(-128,128) for _ in range(n*n)] for m in range(2))
    if t==0:a[:4],b[:4]=[-128,0,127,-1],[-128,127,0,1]
    for m in (a,b):
        for i in range(0,n*n,4):
            words.append('%08x\n'%sum((m[i+k]&255)<<(8*k) for k in range(4)))
    expect+=[sum(a[i*n+k]*b[k*n+j] for k in range(n))&0xffffffff for i in range(n) for j in range(n)]
(d/'v.hex').write_text(''.join(words))
subprocess.run([d/f'm{n}/Vnpu_mmio_tb',f'+vectors={d}/v.hex',f'+results={d}/r.hex'],check=True)
assert [int(w,16) for w in (d/'r.hex').read_text().split()]==expect
print('ARRAY_PASS',n,len(expect))
PY
done
```
