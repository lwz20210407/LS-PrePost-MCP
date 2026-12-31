# Q12 核对原生与主机端的 binout 能量

`check_energy` 增加可选的 `native_check`。开启后，主机先读取整个标准 binout 文件族，再由 LS-PrePost 的 SCLBinout 独立读取已确认包含目标分支的副本。比较每个存储状态、每个已选分支的全部可核对列及 MATSUM 中全部已存零件编号。未启用时沿用主机读取路径，无需启动原生程序。

## 使用

full 配置下调用 `check_energy`。这里以 [pyansys-heart](https://github.com/ansys/pyansys-heart/tree/24a476c3a4b5348b1ac92365c9a8c7564a45c79d/tests/heart/assets/post/main) 为例，将单个 binout 文件放入工作区的 `heart` 目录。

~~~json
{
  "path": "heart/binout",
  "input_format": "binout",
  "units": "as_stored",
  "time_units": "as_stored",
  "include_parts": true,
  "native_check": true
}
~~~

compact 配置下调用 `lspp_run_operation`。将 [Bolt B](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) 的四片文件放在 `bolt` 目录内。为检验跨片查找，本例从只含其他数据库的 `binout0004` 发起。

~~~json
{
  "operation": "check_energy",
  "execution": "direct",
  "arguments": {
    "path": "bolt/binout0004",
    "input_format": "binout",
    "units": "as_stored",
    "time_units": "as_stored",
    "include_parts": true,
    "native_check": true
  }
}
~~~

程序需预先配置可用的 LS-PrePost 和 LASSO 结果读取环境。支持工作区相对路径或许可目录中的绝对路径。启用原生核对时仅支持直接、无图形批处理。若只看 GLSTAT，可设 `include_parts=false`。两个示例均未提供阈值，工程结论为 `metrics_only_no_thresholds`，`passed` 保持为空。

## 核对范围与结果

| 分支 | 有存储数据时核对的列 |
| --- | --- |
| GLSTAT | 动能、内能、总能、外功、沙漏能、滑移能、系统阻尼能、弹簧与阻尼器能量、侵蚀动能、侵蚀内能、侵蚀沙漏能 |
| MATSUM | 动能、内能、沙漏能、侵蚀动能、侵蚀内能 |

SCL 枚举依据 [LS-PrePost Scripting Rev. 11 的 Binout_Datatype Enumeration List](https://web.archive.org/web/20260304012532id_/https://ftp.lstc.com/anonymous/outgoing/lsprepost/SCLexamples/lsppscripting.pdf)。主机以 `sliding_energy` 和 `damping_energy` 分别表示文件中的 `sliding_interface_energy` 与 `system_damping_energy`。MATSUM 的侵蚀沙漏能未建立原生映射。ASCII 文件的 `eroded_he` 也未由本次工作解释。

- 先检查任务的 `status`、必需检查项 `native_binout_energy_subset` 和文件摘要。返回值 `data.native_comparison` 中的 `verified_subset` 只针对列出的原始列。`branches` 逐分支记录核对的分量、时刻数、已存但未核对的能量列及零件编号。`jobs` 给出原生作业编号、文件散列、最大时间误差和最大数值误差。
- 分支间按各自的原始时刻逐行核对，不插值。时间误差上限为读取时间绝对值的百万分之一，时间为零时要求精确相同。单个数值的容差为 `2e-5 × |读取值| + 1e-6 × 该条曲线读取值的最大绝对值`。物理单位来自调用者声明，不作换算。
- 核对所请求的分支时，若同一分支分布在多个分片中、所属文件有容量续卷、缺少可用的 MATSUM、时间不严格递增或总计超过一百万个标量样本，明确拒绝。不同分支各自只有一个所属文件时允许分开核对。输入文件、程序、脚本或曲线发生变化，或原生值不一致时，不交付能量报告。
- `energy_balance.csv`、`part_energy.csv` 与 `summary.json` 保留主机端精度。原生核对不认证派生的能量余额、单位、工程阈值或物理有效性。未记录的量保持空值。例如心脏模型缺少沙漏能，不能将该列当作零。

## 真实输入和两版记录

| 来源 | 入口及版本 | 状态数 | 零件数 | 每次原生曲线数 | 每次数值对 |
| --- | --- | ---: | ---: | ---: | ---: |
| pyansys-heart | 4.13.0.1 full、4.14.0.1 compact | 161 | 8 | 42 | 6,762 |
| Bolt B | 4.13.0.1 full、4.14.0.1 compact | 1,000 | 7 | 46 | 46,000 |

[本轮记录](observations.json)覆盖 4 个主作业、4 个原生子作业、176 条曲线和 105,524 个采样点，同一算例的两个版本分别计数。四片 Bolt B 的 SHA-256 均在原生调用前后核对，目录识别结果表明 GLSTAT 与 MATSUM 都仅存于 `binout0000`。此例验证跨片查找与完整输入身份，尚未验证相同算例的并行和串行计算结果相等。

另用独立脚本枚举每个分片并读取 LSDA 各分支，逐行核对三个 CSV、时刻、原始分量、零件编号、侵蚀能分项之和及能量平衡残差。时间偏差均为零。Bolt B 的最大数值误差为零，心脏模型为 `3.0495733085444954e-05`。两例的原生数值均与读取值转换为 float32 的结果逐项相同。各版本对同一输入生成的原生 CSV、全局 CSV 和零件 CSV 分别逐字节一致。

[首轮基线](baseline.json)记录当时未核对的 6 个已存 GLSTAT 列。扩展后两个算例被识别的已存原始能量列全部得到核对，包含 967 个非零滑移能与 160 个非零系统阻尼能。两例的侵蚀分量全为零，尚缺发生真实侵蚀的非零对照。**基线的 91,592 个样本不再累加**。

[基线回归](../../../../tests/test_native_energy_baseline.py)和[当前回执回归](../../../../tests/test_native_energy_receipts.py)检查数量、输入与适用边界。[隔离测试](../../../../tests/test_native_energy_comparison.py)覆盖缺失、分片冲突、输入改变、伪造列与错误状态，均不启动 LS-PrePost。

## 2026-12-27 复测原生数组是否确实写入

若 SCL 返回成功却没有写入调用方缓冲区，复用上一个分量的数值可能漏报错误，尤其是相邻的全零曲线。新增回归先确认旧脚本的 14 个测试读取点都只有一次读取。现在每个时间或场量数组使用两个不同初值的缓冲区分别读取。任一原生调用失败、两份数组不同或当前部件编号改变都会中止核验。一个真实值恰好等于初值仍可通过两份数组的一致性检查。

[复测记录](guarded.json)保留树 `b45ac1313a6de7555af90c128d6cea97217b43fd` 下四组新作业。心脏模型的生成脚本含 16 处双读检查，Bolt B 含 18 处，部件分支对每个存储 ID 重复执行。采用上表相同输入、入口、版本、时间与数值容差。逐项核对原生程序、配置、暂存文件、命令回显、输入列和两张能量表。每组的原生、全局、部件 CSV 都与[改动前记录](observations.json)逐字节相同。共复核 105,524 个样本。重复试验只验证兼容性，未扩大本表案例范围。

## 接入 ASCII 原生核对后的 binout 回归

在提交 a4f39922f9941ded1c950ecef9f7f10bb503c3af 上，用原参数重新运行 4.13 full 和 4.14 compact 的四组 binout 作业。[新记录](replayed.json)保留 4 个主作业、4 个原生子作业及前次脚本摘要。核验了 176 条曲线的 105,524 个样本。每次的全局能量、分部件能量和原生导出表都与上轮逐字节相同，SCL 仅有输入和输出文件的作业目录发生变化。保留原有非零覆盖边界。
