# Tiny-RISC-V INT8 脉动阵列

加速器是 RIB 从设备 `s7`，基地址为 `0x7000_0000`。默认阵列以 16 个处理单元并行计算 `C = A × B` 的 4×4 输出块。每个处理单元保留本地有符号 INT32 累加器，输入为有符号 INT8，乘积以有符号 INT16 计算并符号扩展到 INT32。

## 数据流

```mermaid
flowchart LR
    CPU[RV32IM CPU] <-->|32 位 MMIO| RIB[RIB s7]
    RIB --> CTRL[START 和状态]
    RIB --> AB[A 和 B 打包阵列]
    CTRL --> IDX[步计数和输入错位]
    AB --> IDX
    IDX -->|A 每行从西侧输入| P00
    IDX -->|B 每列从北侧输入| P00
    IDX -->|B 第 1 列晚一拍| P01
    IDX -->|A 第 1 行晚一拍| P10
    subgraph OS[输出驻留阵列的左上 2×2]
        P00[PE 0,0] -->|A 东移| P01[PE 0,1]
        P00 -->|B 南移| P10[PE 1,0]
        P01 -->|B 南移| P11[PE 1,1]
        P10 -->|A 东移| P11
    end
    P00 --> OUT[C 窗口，按行读出]
    P01 --> OUT
    P10 --> OUT
    P11 --> OUT
    OUT --> RIB
```

对行 `r`，`A[r,k]` 在计算拍 `k+r` 进入西侧边缘。对列 `c`，`B[k,c]` 在拍 `k+c` 进入北侧边缘。两者在 `k+r+c` 拍同时到达 `PE[r,c]`。`START` 接受时清空流水状态和累加器，之后从拍 0 起推进。最后一个乘积在拍 `3N−3` 进入累加器，因此启动边沿后经过 `3N−2` 个计算时钟进入 `DONE`。默认 `N=4` 对应 10 拍。读写 MMIO 和 CPU 搬运时间另计。

阵列与 MMIO 模块位于 `rtl/perips/npu/`。`npu_mmio` 的参数 `N` 同时设置行、列与点积长度，支持 1–32。SoC 使用默认的 4×4 实例。

## 寄存器映射

相对于 `0x7000_0000` 的偏移如下。地址必须 4 字节对齐。矩阵按行连续排列，索引为 `row×N+col`。

| 偏移 | 权限 | 功能 |
| --- | --- | --- |
| `0x0000` | 写 | bit 0 为 `START`。空闲时写 1 启动，清除上次 `DONE`。 |
| `0x0004` | 读 | bit 0 为 `BUSY`，bit 1 为 `DONE`。`DONE` 保留到下一次有效启动或复位。 |
| `0x1000 + 4×w` | 读写 | A。每个字依次放入索引 `4w` 到 `4w+3`，第一个元素位于 bit 7:0。 |
| `0x2000 + 4×w` | 读写 | B。布局同 A，末字多余的输入字节不参与计算。 |
| `0x3000 + 4×i` | 读 | C。每个字是一个有符号 INT32 累加结果，`DONE=1` 后有效。 |

A 和 B 窗口各有 `ceil(N²/4)` 个字，C 有 `N²` 个字。忙时忽略 A、B 和 `START` 写入。未完成时读取 C 返回 0。未映射或未对齐的地址读回 0，写入被忽略。

## 复跑

以下命令从仓库根目录运行。在 Ubuntu 中安装 NumPy 和 Icarus 后执行独立测试。

```bash
python3 sim/npu/verify_npu.py
```

在 Ubuntu WSL 中运行 SoC 基准和独立的 ISA 差分回归。基准程序通过交叉编译生成 RV32IM 裸机 ROM 镜像，Icarus 从 RAM 邮箱读回结果并核对启动次数。

```bash
python3 tools/prepare.py --isa
make -C sim/npu_bench run
python3 tools/difftest/difftest.py isa
```

## 独立随机验证

NumPy 2.2.6 使用种子 `0x51a70` 生成 100 组 4×4 的 A、B 矩阵，并在两种输入中显式加入 `-128`、`0` 和 `127`。参考模型先把两个操作数转换为 INT32 再做矩阵乘法。Icarus 测试台经外设寄存器装载 A、B，读回全部 C，并把结果作为 32 位字比较。

```text
NPU_INPUT_COVERAGE: N=4 cases=100 min=-128 max=127 negative=1587 zero=23
NPU_MMIO_PASS: N=4 cases=100 compute_clocks=10
NPU_GOLDEN_PASS: 100/100 4x4 cases, 1600/1600 INT32 words bit-identical
NPU_MMIO_PASS: N=3 cases=4 compute_clocks=7
NPU_GOLDEN_PASS: 4/4 3x3 cases, 36/36 INT32 words bit-identical
```

自动测试还核对了 `BUSY/DONE`、忙时 START 与操作数写入保护、未对齐及越界访问、C 只读和末字填充。3×3 用例验证了紧凑布局的末字只包含一个有效输入字节。开发过程还对 1×1 和 32×32 进行了定向仿真，对应 1 拍和 94 拍。

## SoC 周期实测

裸机程序为每种尺寸生成 8 组可复现的输入，两条路径使用相同数据。纯软件路径使用 RV32IM 指令，对行、列和公共维度做 4 元素分块。硬件路径计算 4×4 时启动一次。计算 8×8 时，四个输出块各由两个 4×4 点积块相加，共启动八次。

每个矩阵乘法调用前后读取 Tiny-RISC-V 的 `cycle` CSR（`0xC00`），用两个读数的差计时。硬件计时覆盖操作数打包、MMIO 写入、启动、轮询、结果回读和分块累加。输入生成与逐元素比对安排在计时区间之外。加速比为软件总周期除以硬件总周期。

| 尺寸 | 用例数 | 软件总周期 | 硬件总周期 | 软件平均周期 | 硬件平均周期 | 实测加速比 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4×4 | 8 | 4,528 | 2,848 | 566 | 356 | 1.590× |
| 分块 8×8 | 8 | 27,472 | 19,144 | 3,434 | 2,393 | 1.435× |

```text
NPU_CYCLES dimension=4x4 cases=8 software=4528 hardware=2848 speedup=1.590x
NPU_CYCLES dimension=8x8 cases=8 software=27472 hardware=19144 speedup=1.435x
NPU_BENCH_PASS compared=640 npu_starts=72
```

Icarus 直接观察了 RIB 上的 72 次 `START`，并核对固件报告的 640 个输出。基准使用 Ubuntu 26.04 WSL 2、Icarus Verilog 12.0、RISC-V GCC 14.2.0 和 `-O2`。官方 ADD 单测也输出 `TEST_PASS`，ISA 回归通过 47/47 个用例。
