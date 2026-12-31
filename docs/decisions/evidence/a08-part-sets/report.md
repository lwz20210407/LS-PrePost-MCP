# A08 · 用部件和集合的用户 ID 查询网格

这六条内置配方通过 `find_recipe(task_id="A08", channel="scl")` 发现，`run_recipe` 在单独的批处理作业中执行。原生阶段输出 CSV。[核对程序](../../../../examples/workflows/measure_selection.py)通过 full 或 compact 的真实 stdio 连接调用相同接口，核对源文件、配方定义、模板、暂存输入、进程、CSV 和全部用户 ID，再用[原文复算器](../../../../examples/workflows/mesh_reference.py)检查每列。原始 `run_recipe` 的文件验证不包含这项独立复算。

| 配方 | 参数 | 结果 |
|---|---|---|
| part_bounds | part_id | 部件节点总数、三轴最小值、最大值和跨度 |
| part_connectivity | part_id | 壳或实体部件的逐单元连接关系和原始节点顺序，未用列补零 |
| part_set_summary | set_id | 部件集的非空部件 ID、原生类型和单元数，壳为 2，实体为 3 |
| shell_set_members | set_id | 壳单元集中的单元用户 ID 及所属部件 ID |
| node_set_stats | set_id | 节点集的成员、坐标、数量和等权坐标平均值 |
| node_set_overlap | first_id、second_id | 两个非空节点集的交集、并集和各自独有的成员数量 |

## 复查方法

在已装完整依赖并绑定项目 src 和根目录的环境中运行，每次指定新的输出目录。节点集 31 和 35 各有四个节点，其中 23、37 重合，并集六个。壳集和部件集也使用编号 31。用同号集合验证不会跨类型取值。

```text
python -m examples.workflows.measure_selection --model examples/native/part_sets/panels.k --recipe node_set_overlap --ids 31 35 --profile compact --native-executable "<exe>" --output "<fresh-dir>"
python -m pytest tests/test_part_set_recipes.py -m native --run-native --native-strict --native-executable "<exe>" --native-output "<new-directory>"
```

[原生小板记录](native.json)对应[回归用例](../../../../tests/test_part_set_recipes.py)。每个文件版本在 c 加 -nographics 与 runc 两种模式下都对六条配方跑一次正确参数和一次缺失 ID，共 48 个有效报告作业及 48 个拒绝作业。每条配方另有真实 MCP stdio 调用。4.10 和 4.11 文件字符串与固定资源字段不同，按文件字符串分组。

[公开输入来源](models.json)包含 23 个不重复的网格，211,788 个节点、255,191 个壳和实体单元。输入留在本机，以来源和文件摘要复查，保留各来源的使用限制。[运行表](runs.csv)共 171 次，其中 163 次对齐全部 CSV，8 次未生成合格报告。各版共享基础案例，4.13 扩展到全部 23 例。运行表用竖线分隔同一作业的文件名、行数和 SHA-256。后续核对要逐个读取产物，不要只比较行数。

坐标使用模型原单位。跨度或均值存在相消时，另将原文坐标先按单精度表示再计算目标，保留这两种口径。普通浮点相对容差 1e-6，单精度输入重算的相对容差 1e-7，不增加固定绝对容差。试验中的 shell2solid 部件 2 原文 Z 跨度为 0.047281，单精度输入后为 0.04728078842。实体和壳可出现相同的单元编号，核对时同时使用类型。独立复查限定单文件的普通节点和壳、实体卡，节点选择上限一百万，部件集按十万个部件和一百万单元限制。未验证大于这些界限的模型、变换装配或会话。

## impact-a 的失败与受控复验

[原件](https://lsdyna.synopsys.com/impact-a/)中节点集与部件集均用编号 1。节点集有 22 个成员，部件集包含 1、2 两部件，涉及 1,488 个节点。四版的两种启动方式均在加载时报告找不到部件集 1，随后选择失败。原件没有合法的空集结果。此项保留为 8 次失败。

[对照记录](ordering.json)中只改部件集字段宽度仍失败。将该卡移至耦合卡之前，或在两者之间插入一行空白，四版分别读出 210、480 个实体。额外补数值行只作解析边界试验，可能改变耦合参数，不能用于交付。此现象不足以证明求解器对任何改写的语义。

显式添加 `--diagnose-part-set` 只允许在两行耦合数据后、目标部件集前插入一个空白行。工具另存诊断副本，对比原件与副本的部件成员和计数，在摘要中保留两个 SHA-256 与空白行号，并返回 `diagnostic_only`。不会覆盖原件，也不会在正常调用失败时自动改写。

```text
python -m examples.workflows.measure_selection --model "<impact-a.k>" --recipe part_set_summary --ids 1 --diagnose-part-set --native-executable "<exe>" --output "<new-directory>"
```
