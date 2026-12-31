# A05 / Q06 按 MATSUM 写出编号核对内能与动能

[客户端](../../../../examples/workflows/macro_matsum.py)用固定自编宏，通过 MCP 分别读取 `inten` 和 `kinen`，再用 LS-PrePost 的 ASCII 图表复核。它只接收[登记表](runs.json)中三份已复查的 MATSUM 文件。编号取原文 `mat.#`。程序不通过标题或存储列推断材料 MID，不换算单位，不插值，不把原生数值回填为读取器输出。

## 使用

下载地址及完整 SHA-256 见 `runs.json` 的 `source_files`。只读本地已有的 `matsum` 文件，输出位置需为输入目录外的新目录。以 PowerShell 变量 `$bolt` 表示该文件的本地路径，`$exe` 表示希望测试的版本。

```powershell
python -m examples.workflows.macro_matsum --matsum "$bolt" --id 100 --profile compact --output "$outPreview"
python -m examples.workflows.macro_matsum --matsum "$bolt" --id 100 --profile full --output "$outRun" --native-executable "$exe"
```

默认只生成两份主机 CSV、宏源文件、冻结的命令包及预览。指定可执行文件后，仅执行预览指向的同一个程序包。`capture.json` 记录原生作业原始应答。完整核对成功后输出 `summary.json` 中的 `curves_verified` 及来自读取器的 `energy.csv`。单独存在 CSV、可执行文件返回零或进程层记录 `unverified` 均不足以通过。

[Ansys 的命令行说明](https://ansyshelp.ansys.com/public/Views/Secured/corp/v271/en/lsdyna_prepost/lspp_ug_cmd_index_cmd_line.html)将 `m=` 列为装载。这里沿用[项目批处理](../../../../src/ls_prepost_mcp/native_batch.py)中的 MATSUM 绘图方式，主机绑定一个正整数及两个固定文件名，编译后执行 `c= -nographics`。本次没有按名触发面板 Macro/Exec，没有启动 GUI 会话，没有执行下载的外部脚本，新增真实教程宏计数为零。未修改 `extract_database(native_check=True)` 的支持范围。

## 录制与复核

服务端提交为 `a67a31de85ef87a8a75208967d5b7c5092e7c799`。七组原始探针使用相同的固定宏及其编译命令。每组均用最终客户端的读取、命令和输出检查重审。对每个编号，绘图代码 1、2 分别对应 `internal_energy`、`kinetic_energy`。用[原文字段核验器](../../../../tools/verify_ascii_matsum_corpus.py)独立核对每个写出的编号、时间和能量值。

| 已登记输入 | 写出编号 | 实测版本与 MCP 配置 | 每个分量时刻数 | 内能峰值 | 动能峰值 |
| --- | ---: | --- | ---: | ---: | ---: |
| [螺栓连接](https://github.com/jascott4427/PILLARS-LSDyna/tree/d1533914f3fe10b3427059f73665adc4996a201c/Bolt_B_Explicit) | 100 | 4.10、4.11、4.12 full，4.13 compact | 1001 | 34.256 | 1.1851 |
| [导线压接](https://github.com/praveenvenky110395/LS-DYNA-Crimping-Simulation/tree/337cc9b13e8ad01af5a8ac5fbe2242a6ea6ead60/results) | 2 | 4.13 full | 131 | 60.71 | 1.2517e-5 |
| [落块算例](https://github.com/LLK-LL/K-agent/tree/ef4235c60f0e09619b3005346e5c6a0ec13653f4/skills/lsdyna-kfile/template_build/drop_e2e_full)的铝板 | 1 | 4.13 compact | 201 | 1963.5 | 451.11 |
| 同一算例的刚性钢块 | 2 | 4.13 full | 201 | 0 | 2019.4 |

共 14 条曲线、9,074 对时刻与数值。记录中的每个原生值和时刻都等于对应的原始十进制数转为 IEEE 754 单精度后按 `%.10e` 打印的数值。这条观察限定在本次数据和格式。四版的两份螺栓导出分别逐字节相同。最终入口另以 4.13 compact 重做钢块 2，两份曲线与此前 full 逐字节相同，汇总表与两列原文逐点相同。这次重复单列于 `repeat`，没有增加覆盖模型或版本数。

- 作业记录区分进程层 `unverified`、程序声明文件检查 `succeeded` 和客户端曲线核验。需要命令源、实际启动参数、程序包、模型标题、写出 ID、分量、时序及全曲线数值全部相符。程序日志里的第二次打开报告 `File already loaded!`，复核了实际两次绘图和两个文件。
- 刚性钢块的内能 201 点均为原文写出的零。仅在核准的该文件、指定编号和非恒定的配套动能同时被验证的条件下接受。单独的全零曲线不能辨别对象。
- 首次对压接导出的检查要求全长标题而被拒绝。源首行去除首尾空白后有 71 个字符，原生输出恰为前 60 个字符。复查保留首次拒绝和原始文件，不重跑、不替换数据。只对登记的源摘要检查精确的 60 字符截取，仍拒绝任意更短前缀。落块也实测到同一限制。
- 七次原生作业的每条曲线各进行六次离线反例，分别替换写出 ID、分量、标题、首时刻，删除末点，或按错误分量检查数值。84 项均被拒绝。这些反例不计为另外的原生执行。自动化边界见[测试](../../../../tests/test_macro_matsum.py)。

## 同时刻的部件和与全局能量

以下只是对配套 ASCII 文件的独立核查，不在客户端的 `curves_verified` 范围内。钢块与[钢球算例](https://github.com/LLK-LL/K-agent/tree/ef4235c60f0e09619b3005346e5c6a0ec13653f4/skills/lsdyna-kfile/template_build/cold_start)各自有 201 次 MATSUM 与 GLSTAT 输出。按原始顺序配对，以各个非零十进制数最后一位单位的一半为打印误差上界，写出的零按精确零处理。比较部件之和与全局值时将相应三项界限相加。该准则只检查打印精度，不代表求解器守恒定律。

- 钢块 201 对时间中 19 对字面数值相同，全部 201 对在打印精度内，最大时差 `5e-8`，跨序号重叠为 0。错配到钢球 GLSTAT 会有 76 个时间超出范围。
- 钢块两部件动能之和与全局动能有 **134 帧**超出上述范围，最大绝对差 **7.63**。内能有 2 帧超出，分别为第 1 和 67 个样本。钢球的动能有 0 帧超出，内能有 1 帧超出。没有删除异常帧，没有据此推断差异成因或能量守恒。
- 时序及能量差异详见 `runs.json` 中 `paired_ascii`。本次没有额外运行 GLSTAT 原生导出。
