# v2.0.0 版本范围与证据

本版本在 v1.0.0 的精简发布仓库上增加量化模型、布局编译器、真实 SoC 推理、综合 PPA 与 4×4 物理实现。原工程分别为 tinyriscv-systolic-npu 与 tinyriscv-difftest-fuzz。发布仓库只保留自主实现、必要改动、复现脚本和可审查数据。未修改的上游教学代码由固定提交和逐文件 SHA-256 恢复。

| 内容 | 代码与数据 |
|---|---|
| 处理器逐条差分 | [DiffTest 报告](difftest_report.md)、[ISS](../tools/difftest/iss.py) |
| 参数化 NPU 与 IRQ SoC | [升级 RTL](../rtl/upgrade/)、[60 组配置](npu_profile.csv) |
| 训练、量化与布局编译 | [应用目录](../apps/digit_mlp/)、[PTQ 参数](digit_mlp/ptq.json) |
| 真实推理逐位验证 | [AI 报告](e2e_ai_inference_report.md)、[逐图黄金张量](digit_mlp/golden.jsonl) |
| 两种阵列综合结果 | [PPA 报告](ppa_report.md)、[汇总](ppa_summary.csv) |
| 4×4 布线、RC 与 GDSII | [物理实现报告](gdsii_pnr_report.md)、[机器可读归档](../sim/upgrade/pnr/reference/summary.json) |

升级目录的六份 RTL 相对 v1.0.0 逐字节不变。与原验收工程比较，顶层文件已有一行发布来源注释，其余内容相同。这项差异保留用于上游归属说明。NPU 功能与 DiffTest 保持各自比较点。

JALR 定向程序独立复现并定位了与上游 [Issue #18](https://github.com/liangkangnan/tinyriscv/issues/18) 一致的 bit0 缺陷。本项目不主张首次报告该问题。正常测试的 31,609 条提交不包含这个预期失败定向程序。

复现入口如下。完整依赖与使用边界见根 README 和各实验报告。

```bash
make prepare
make all
make ppa
make ai-demo
make pnr
```

编译顺序执行，Verilator 最多两个编译任务，OpenROAD 限两个线程。重跑 pnr 只展开 ARRAY_SIZE=4。

## 发布副本复验记录

2026-12-17 在 WSL2 Ubuntu 26.04 重跑以下入口。上游源码取自固定版本，本机复用了预编译工具和工艺库缓存。

| 命令 | 本次检查结果 |
|---|---|
| `make all` | 47 个 ISA、50 个随机程序通过，共 31,609 条动态提交。独立 JALR 用例捕获 RTL 0x15 和 ISS 0x14。NPU 两种阵列合计 256 组随机测试，连同定向测试比对 159,072 字。60 组 SoC 周期与 1,152 次反压扫描匹配归档 |
| `make ppa` | 4×4 和 8×8 依次综合。汇总及 60 行性能换算 CSV 与归档逐字节相同 |
| `make ai-demo` | 360 图 × 4 路径，23,040 个 INT32 logits 全部匹配。五份归档逐字节相同。在另一个仅有 Git 归档的目录内，单独执行 `make -C sim/upgrade ai-check`，恢复上游依赖并再次通过 |
| `make pnr` | 4×4 详细布线 4,352 → 587 → 270 → 3 → 0。抽取 26,393 条网，回读 GDSII 52,125 个实例，两个 KLayout 渲染图与原图一致 |
| `make -C sim/upgrade/pnr archive` | 对照原工程验收数据，GDSII、DEF、布线网表 SHA-256 相同。SPEF 只有生成日期变化。两版 STA 的结果、线长、过孔、面积等统计均匹配，仅进程峰值内存随运行环境波动 |

最后一项读取 [独立校验脚本](../sim/upgrade/pnr/check_archive.py) 和原始摘要。SPEF 文件包含生成日期，直接用旧摘要检查新 SPEF 时会报告哈希差异。比较时只略去经格式核实的第三行，保留全部寄生网络、端口和 RC 数据。原始生成文件和归档摘要均不改写。

## 发布范围与体积限制

GDSII、DEF、SPEF、ODB、工具缓存、波形与固件二进制均不入 Git。版图可用 make pnr 本地生成。如以后提供预构建版图，应作为 GitHub Release 附件另行发布。本次未上传附件。

Git 无法通过通配规则按文件大小忽略任意文件，5,000,000 字节上限由索引审计、提交钩子和推送钩子执行。审计还扫描本地所有引用可达的历史 blob，避免构建产物进入历史。

```bash
make audit
python3 tools/audit_release.py --history --ref HEAD
```

图中 FPS 和延迟按 NPU 综合频率等频换算。Post-Route 主表沿用历史 OpenSTA，同版工具对比。天线阈值缺失、缺少 I/O Pad Ring 与 Sign-off DRC/LVS 等边界完整保留，详见物理实现报告。
