# Q12 整体与分部件能量差额

[检查记录](observations.json)保留两类不同的比较。第一类核对 LS-PrePost 与主机读取的各个原始值。第二类逐时刻计算 GLSTAT 全局值减去全部已存 MATSUM 部件值之和。即使原始值完全对应，第二类差额仍可能非零。

| 输入 | 状态数 | 部件数 | 动能最大绝对差所在时刻的差额 | 内能最大绝对差所在时刻的差额 |
|---|---:|---:|---:|---:|
| [pyansys-heart](https://github.com/ansys/pyansys-heart/tree/24a476c3a4b5348b1ac92365c9a8c7564a45c79d/tests/heart/assets/post/main) | 161 | 8 | 0.0272242 | 6.1332054 |
| [Bolt B](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) | 1,000 | 7 | 1.6774704 | −9.5367432e−6 |
| [qd-cae](https://github.com/qd-cae/qd-cae-python/tree/805e19645c2acaf8725194a0803e2e86fda7201d/qd/cae/dyna_cpp/dyna/binout/lsda) | 3,201 | 9 | 1.4894466 | 3.6379788e−12 |

三个案例的整体与部件时轴逐值相同。每个分量按绝对差最大的记录单独选取，表中保留原符号和模型单位。复核脚本把每个输入的二进制浮点数表示为精确分数，先对全部存储部件累加，再转回浮点。结果与客户端逐行一致。在 qd-cae 第 103 态的原始时刻 1.019894477，整体动能 4285.876829，部件和 4284.387383。现有记录不能认定差异的成因或据此判定模型合格。

## 运行

在含完整结果依赖的环境中将 src 与仓库根加入 PYTHONPATH。把上述各案例单独放在输入目录，保留分片名称。qd-cae 使用 binout 和 binout0001，Bolt B 从第 4 号分片发起请求并读取同目录的完整文件族。每次使用新输出目录。

```text
python -m examples.workflows.energy_partition heart/binout output-heart --profile compact
python -m examples.workflows.energy_partition bolt/binout0004 output-bolt --profile compact
python -m examples.workflows.energy_partition qd/binout output-qd --profile full --residual-ratio-limit 0.009
```

以上三次 MCP 调用只做主机读取。若希望同时执行原生原始列对照，可提供 `--native-executable`。每个输出目录内的 `partition.csv` 包含六个分量的逐状态记录，`summary.json` 列出各分量的最大差额、缺失次数及原始报告的筛查结果。不同部件的行允许交错排列，单个部件必须依序覆盖全部相同时刻。任一部件缺少某个值时，对应和与差额留空。若只有全局值缺失，仍可保留完整的部件和。

## 原生原始值与用户阈值

前两例另见[双次读取的历史原生记录](../q12-native-binout/guarded.json)。本轮还以 compact 入口在 LS-PrePost 4.14.0.1 中运行 qd-cae 的 `check_energy`，开启原生核对和部件输出，未传阈值。GLSTAT 10 条曲线和 MATSUM 9 个部件各 5 条曲线共 176,055 个值。原生时间和值逐项等于对应原始值转成 float32 后的结果。第 24、26 号部件的内能分母全为零，沙漏比例保持未知。全局缺少侵蚀沙漏能，3,201 态的侵蚀能总量均未填零。

原始外功全为零，最大绝对能量残差为 52.9191433132，出现在第 1,924 态。按全局能量峰值归一化后，最大相对残差为 0.009797178424362507。这里存储的求解器能量比使用初始总能作分母，各态逐一复核得到峰值 1.0098941128129417。两种分母需要分开解释。

在同一 qd-cae 输入上又以 full 和 compact 分别验证了阈值边界。各次的原始能量表与部件表逐字节一致。下列数值仅用于测试比较运算。

| 调用条件 | 观察结果 |
|---|---|
| 不提供阈值 | 只报告指标，`passed` 为空 |
| 四个上限分别等于动能比、沙漏比、滑移比和相对残差的实测峰值 | 四项均通过 |
| 三个正上限各取下一个更小的可表示浮点数，零上限保持为零 | 三项超限，沙漏比仍为零且通过 |
| 仅给出相对残差上限 0.009 | 相对残差超限，部件差额照常输出 |

全局内能比值计算中有 30 个时刻未达到分母要求，保留为空。原生程序没有执行这些阈值判断。部件差额也没有预置通过阈值。
