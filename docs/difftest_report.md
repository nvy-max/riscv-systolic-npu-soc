# TinyRISC-V RV32IM DiffTest 验证报告

基于 TinyRISC-V `7cb8c8a`，以原版 RIB 和 SoC 顶层独立编译带提交监视器的 CPU。官方套件 **47/47**、常规随机套件 **50/50** 通过，共逐条比对 **31,609** 条动态提交。额外的定向用例复现了原生 RTL 的 JALR 目标低位缺陷。

## 验证方法

- [RV32IM ISS](../tools/difftest/iss.py) 实现 RV32I、M 和官方用例使用的 `FENCE.I`，处理除零、带符号除法溢出和寄存器 `x0`。仿真环境提供 16 KiB ROM、`0x1000_0000` 起的 16 KiB RAM，以及一致的全零初始状态。ROM 允许写入，以运行会改写指令的官方 `fence_i` 用例。`ECALL`、`EBREAK`、非法指令与访问错误作为精确陷阱返回给调用者。[RV32I 规范](https://docs.riscv.org/reference/isa/v20260120/unpriv/rv32.html) · [M 扩展规范](https://docs.riscv.org/reference/isa/v20240411/unpriv/m-st-ext.html)
- [RTL 提交追踪](../tb/difftest/rtl/tinyriscv.v#L370) 由 `TINYRISCV_DIFFTEST` 启用。影子有效位随流水线传递，过滤 RIB 气泡与被冲刷的指令。`DIV/REM` 在发起时保存 PC 和指令字，在实际完成时提交。[SoC 测试台](../tb/difftest/tinyriscv_difftest_tb.v)在下降沿采样写回后的全部 32 个寄存器。
- [差分驱动](../tools/difftest/difftest.py)流式比对每条提交的 `PC`、指令字、`rd/wdata` 和 32 个 GPR。一旦不一致，当即停止该程序的仿真，打印周期、指令、发生变化的寄存器和前四次成功提交。批次继续收集其余用例结果，任一用例失败会使进程返回非零状态。每次运行保留 `summary.json`、逐用例 `trace.log`，以及随机程序的 `.S`、`.elf` 与 `.bin`。

本次逐条对比覆盖裸机程序的正常提交。内存效果通过后续加载或取指观察。特权 CSR、中断、MMIO 和异常入口时序不在本轮端到端对比范围内。关闭追踪宏后，Icarus 重新编译 SoC，官方 ADD 单测仍输出 `TEST_PASS`。

## 官方与随机测试结果

环境为 Ubuntu 26.04 WSL 2、Icarus Verilog 12.0、Python 3.14.4 和 RISC-V GCC 14.2.0。先执行官方 `tests/isa/generated/` 下 39 个 RV32I 和 8 个 RV32M 镜像，再运行 50 个不同种子的随机 `.S`。随机种子为 `0xd1ff5000` 至 `0xd1ff5031`，每程序 24 个随机块并带固定边界用例，单程序比较 344–445 条动态指令。

```text
DIFFTEST_SUMMARY suite=isa passed=47/47 commits=12497 mnemonics=46
DIFFTEST_SUMMARY suite=fuzz passed=50/50 commits=19112 mnemonics=46
UNINSTRUMENTED_ADD_PASS
```

两套通过的用例合计覆盖 47 种助记符。下表为动态提交次数。

| 指令类型 | 官方 RV32I/M | 随机压测 |
| --- | ---: | ---: |
| 整数算术与比较 | 7,658 | 8,127 |
| 逻辑与移位 | 443 | 2,920 |
| `LUI`、`AUIPC` | 1,618 | 1,665 |
| 条件分支 | 2,198 | 1,995 |
| `JAL`、`JALR` | 12 | 970 |
| 加载 | 224 | 1,475 |
| 存储 | 108 | 885 |
| 四种乘法 | 198 | 313 |
| 四种除法与取余 | 36 | 712 |
| `FENCE`、`FENCE.I` | 2 | 50 |
| **合计** | **12,497** | **19,112** |

随机套件观察到 7,514 次相邻提交的 RAW 依赖、1,192 次条件分支跳转、803 次条件分支顺序执行、2,162 次 PC 重定向、238 次除零和 100 次有符号溢出。RAW 统计按当前指令有效源寄存器是否匹配上一条提交的目标寄存器计数。常规套件的 `JALR` 目标是对齐地址，带低位标记的目标由下列独立用例覆盖。

## 原生 RTL 缺陷复现

**JALR 应清除目标 bit 0。** 复现程序将 `x5` 置为 `0x15`，在 PC `0x0c` 执行 `jalr x6, 0(x5)`。链接寄存器正确写入，下一条提交的 PC 发生分歧。RISC-V 要求跳到 `0x14`，基线执行级对 JAL、JALR 共用未清零的加法结果，PC 寄存器直接使用该地址。ROM 按 `addr[31:2]` 取指，因此两侧得到相同的 `0x00100d93`，单靠程序最终签名可能遗漏该偏差。[规范中的 JALR 定义](https://docs.riscv.org/reference/isa/v20260120/unpriv/rv32.html) · [执行级](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/core/ex.v#L777) · [PC 寄存器](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/core/pc_reg.v#L41) · [ROM](https://github.com/liangkangnan/tinyriscv/blob/7cb8c8aa0676a27bacb574a80ac20a3c4508c939/rtl/perips/rom.v#L46)

```text
FAIL replay after 4 matched commits
cycle=9 RTL PC=0x00000015 insn=0x00100d93
ISS PC=0x00000014 insn=0x00100d93 (addi)
JALR_LSB_REPRO_CONFIRMED exit=1
```

该用例的退出码 1 表示差分框架成功捕获了基线的 PC 分歧。RTL 修复时应在 JALR 跳转地址进入 PC 之前清零 bit 0，并用同一程序回归。

## 复跑命令

在 Ubuntu WSL 中运行。驱动需要 `python3`、`iverilog`、`vvp`，随机套件还需要 `riscv64-unknown-elf-gcc` 和 `riscv64-unknown-elf-objcopy`。

```bash
python3 tools/prepare.py --isa
python3 tools/difftest/difftest.py isa
python3 tools/difftest/difftest.py fuzz --count 50 --seed 0xd1ff5000 --blocks 24
```

单条官方用例可用 `isa --case rv32ui-p-add`，单个随机用例可用 `fuzz --count 1 --seed 0xd1ff5000`。每次运行的产物目录由 `DIFFTEST_ARTIFACTS` 输出。各次运行的机器可读统计保存在对应目录的 `summary.json`。一键入口为 `make difftest`。

复现 JALR 缺陷，末条命令预期返回 1。

```bash
repro=tools/difftest/build/jalr-lsb
mkdir -p "$repro"
python3 tools/difftest/fuzz_gen.py --repro-jalr-lsb -o "$repro/repro.S"
riscv64-unknown-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax \
  -nostdlib -nostartfiles -static -Wl,-Ttext=0,-e,_start,--no-relax,--build-id=none \
  -o "$repro/repro.elf" "$repro/repro.S"
riscv64-unknown-elf-objcopy -O binary -j .text "$repro/repro.elf" "$repro/repro.bin"
python3 tools/difftest/difftest.py bin "$repro/repro.bin" --jobs 1
```
