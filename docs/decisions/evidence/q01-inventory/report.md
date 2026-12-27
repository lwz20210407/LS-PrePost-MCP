# Q01 末态清点与历史变量通道校准

[channels.json](channels.json) 记录 2026-12-27 三次独立 4.13.0.1 无图形作业。输入是自建三态 d3plot，含三个实体和三个壳，每族三个独立历史变量。实体有效塑性应变恒为 0.25，壳恒为 0.5。原生执行均返回 0，第一次和第二次取值错误，保留为数值反例。第三次才得到与原始数组相同的 36 个值。

| DataCenter 查询方式 | 末态结果 |
|---|---|
| 使用 `historyvar` 和 `id=1/2/3` | 三个通道均返回有效塑性应变 |
| 直接拼接数字，如 `historyvar1` | 仍返回有效塑性应变 |
| 在数字前加分隔符，如 `historyvar 1` | 实体取到 19 至 27，壳取到 104 至 130，逐值相等 |

本样本的 MIDDLE、LOWER、UPPER 依次对应壳存储点 1、2、3。客户端对每个请求在活跃单元全集上重新查找匹配点，报告所有匹配，出现零匹配时拒绝。校准只说明这三条已有通道可读，不推断原生通道上限或通用层序。标题号也不能替代缺失的用户 PID。MCP 客户端还核对有序时间轴、按用户 ID 关联的部件标题、单元族、全模型末态活跃 ID、同目录 binout 分片和 ASCII 文件。

在仓库根目录使用完整结果依赖并把 src 与仓库根加入 PYTHONPATH。前两步只生成输入、读取结果。第三步需明确提供原生程序和已初始化的临时配置，使用新的工作目录。

```text
python -m examples.workflows.inventory_calibration D:/scratch/inventory-source
python -m examples.workflows.inventory_readback D:/scratch/inventory-source/d3plot D:/scratch/inventory-reader
python -m examples.workflows.inventory_readback D:/scratch/inventory-source/d3plot D:/scratch/inventory-native --native-executable <exe>
```

历史记录中的 source_tree 是执行时集成树，作业标识和摘要均来自当次真实执行。历史校准没有启动求解器，不代表其他版本或整项正式验收。

## 五次独立 MCP 实测

[mcp413.json](mcp413.json) 记录同日 compact 配置下五次独立客户端复测。每组先调用 result_info 读取，再由 run_script 在单独的 LS-PrePost 4.13.0.1 进程中读取同一文件族。客户端逐项核对暂存输入、原生脚本、配置副本、命令回显、可用部件身份、全部状态时间和末态活跃单元集合。此处的时间对照由客户端执行，result_info 内置的时间检查没有重复启动。原始数据留在仓库外。

| 输入 | 状态 | 节点 | 结果 |
|---|---:|---:|---|
| [Bolt B](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) | 102 | 2126 | 7 个部件标题按用户 ID 一致，784 个实体、648 个壳、70 个梁均活跃。另列出 4 个分片的 10 个数据库及 ASCII glstat |
| [Projectile](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile) | 16 | 7668 | 5664 个实体中 614 个已删除。缺少独立用户 PID，保留 part_identity 缺项与 partial |
| [order_d3plot](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/order_d3plot) | 7 | 106 | 16 个实体的 HSV 同时匹配点 1 和 5，最大差分别为 0 和 4.0233×10⁻⁷。16 个壳的中、下、上层分别匹配 1、2、5 |
| [d3plot_solid_int](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) | 22 | 106 | 16 个实体的 HSV 匹配点 1，16 个壳中、下、上层分别匹配 1、2、5，均逐值相等 |
| 自建校准族 | 3 | 24 | 三通道复测与上表一致 |

Projectile 最大时间差为 4.1376×10⁻⁶，低于按该文件最大绝对时间乘 10⁻⁶ 得到的 7.0028×10⁻⁵。其余四组时间差为零。对照只覆盖表中样本可读的 HSV 和活跃单元，未确定所有构建的通道上限。

## 将清点的部件号用于场量和时程

在干净提交 `20131ff2fbde4a017b1e871f561f9405f9fcb234` 上通过 full 和 compact 两种 MCP 入口，对同一批 Bolt B、Projectile 原始文件族执行了 [8 次主机调用](pid.json)。这批调用没有启动原生进程，也没有为原模型推定单位。下列复核逐个读取 CSV，并直接对照完整 d3plot 数组。

| 模型 | 用户请求 | 每个入口的结果 |
|---|---|---|
| Bolt B | 依次提取部件 110、101、120、20 的 `internal_energy` | 四条时程各 102 个时间和值逐一相等。原始部件顺序为 10、20、100、110、120、101、310。按用户 ID 在原始数组中的位置核对，避免将 101 排在 110 之前造成错列 |
| Bolt B | 部件 10，末态实体应力张量，第 1 个存储点 | 784 个实体的用户编号、活跃标记、六分量全部相等 |
| Projectile | 用标题号 2 请求部件内能时程和实体应力张量 | 两项均明确拒绝，结果数据及产物均为空。文件含两列部件内能，缺少可证明列归属的用户 PID |

设置 `LSPP_CORPUS_DIR` 指向已登记的语料目录后，运行 `python -m pytest -q tests/test_inventory_pid_contract.py` 可重读公开输入并复验上述部件选择。未配置语料时仅检查已存回执。

## 首次五版本原生清点的标题反例

[原始清点记录](d27-first.json)保留了提交 `20131ff2` 上的 25 次 `result_info` 调用。五版各跑上述五个文件族，每次仅启一个原生进程。模型、脚本准备、主机解析和原生回执都有作业编号。4.10.11 和 4.11 的文件版本字符串与产品字符串一致，固定版本资源均显示 4.9.0.1，记录分别绑定可执行文件哈希并保留资源冲突标记。

| 构建 | 成功 | 部分返回 | 失败 | 观察结果 |
|---|---:|---:|---:|---|
| 4.10.11、4.11、4.12 | 0 | 3 | 12 | 原生 Python 按用户部件号读标题，8 次 UTF-8 解码失败，2 次空标题，2 次重复错误标题。3 次 Projectile 均把两条标题读成同一个名称，保留未确认身份 |
| 4.13、4.14 | 8 | 2 | 0 | 四个有用户 PID 的文件族逐号核对成功。Projectile 仍未确认，标题不用于选择 |

这些作业原生退出码都为 0。12 次失败均未返回清点数据或产物。另有 [8 次独立的标题探针](d27-probes.json)。第一轮脚本漏调入口，虽经解析也未生成表格。补上调用后的四次试验读取了 15 个部件，用 `SCLGetUserId` 和 `SCLGetInternalID` 核对双向映射，再将零基内部编号交给 `SCLGetDataCenterString` 读取标题，逐一与 4.13 结果相符。探针只覆盖部件标题，不计入完整清点。

## 修复标题后的五版本复测

在干净提交 `deaef99a682c7651efaa8f4e4de002248aa2d487` 上逐组调用 `result_info(path, native_check=True, native_scope="inventory")`。[25 份作业摘要和独立复核结果](direct.json)分别记录主机、读库、准备与原生作业标识。每次调用只启动一次无图形原生作业，模型间交替使用 full 与 compact。前三个版本改用已核对的内部编号读标题，4.13 和 4.14 仍按用户编号直接读取。五个版本读出的标题均与先前的 4.13 参考结果相同。4.10.11 与 4.11 的固定版本资源仍报告 4.9.0.1，记录同时保留实际文件的版本字符串和可执行文件摘要。

| 文件族 | 状态数 | 每版核对的末态存活单元标量 | 每版多候选通道 | 五版调用结果 |
|---|---:|---:|---:|---|
| 自建三态 | 3 | 120 | 21 | 5 成功 |
| Solid-int | 22 | 512 | 2 | 5 成功 |
| Shell | 7 | 512 | 3 | 5 成功 |
| Bolt | 102 | 19,096 | 0 | 5 成功 |
| Projectile | 16 | 35,350 | 0 | 5 部分返回 |

按用户单元号对齐后，独立比较全部状态时间、末态存活集合以及壳和实体的应力六分量、有效塑性应变和可读历史变量。每版合计 55,590 个标量，五版共 277,950 个。允许的绝对误差为该通道原生绝对峰值的百万分之一加参考值绝对值的十万分之二。多候选通道如实列出全部匹配积分点。Bolt 中的 70 个梁只核对数量与身份。每次清点限 200,000 个单元和 500,000 个原生标量。

Projectile 的 5,664 个实体中有 614 个已删除。其余 5,050 个实体的数值匹配，标题也相符，但结果文件缺少可验证的用户部件号。五次均明确返回 `part_identity=missing`，未用标题替代编号。此前失败和本次部分结果均保留，表内调用数不折算为功能验收率。

如需按部件统计该穿板案例的峰值，可使用[显式配对的关键字及结果文件工作流](paired.md)。仅当两份输入的节点、几何、连接和部件归属全部核对通过后，才会给出限定于该文件组合的部件号。
