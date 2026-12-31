# A09 · 50 组节点距离与单组错误隔离

[批处理客户端](../../../../examples/workflows/recipe_sweep.py)通过真实 MCP stdio 调用 `find_recipe` 和 `run_recipe`。本轮 4.13.0.1 用 `c -nographics` 串行执行。两轮共 99 份独立的引擎收据，逐组检查作业 ID、进程、模板、渲染后的 SCL、输入模型和输出哈希。第 100 行是本机在启动引擎前拒绝的无效输入。

| 接口 | 参数表 | 处理前 3 组后暂停 | 续跑结束 | 对比图 |
|---|---|---|---|---|
| compact | [50 个有效终点](plate50.csv) | 成功 3，待跑 47 | 成功 50 | [200 个数据点](compact.svg) |
| full | [含 1 个不存在的节点](plate50-one-missing.csv) | 成功 2，失败 1，待跑 47 | 成功 49，失败 1 | [196 个数据点](full.svg) |

两轮共同的 49 组渲染程序及 CSV 哈希逐个相同。距离最大绝对误差约 3.54×10⁻⁹，单位沿用模型。对照表只改第 2 行的终点，从 8 改成 999999。该行没有作业 ID 和测量值，对比图留空且不跨过该处连线。此处实测的是坏输入隔离。没有故意触发引擎崩溃。

## 在本地复验

模型来自 [LS-DYNA Examples 的 Example 14](https://lsdyna.synopsys.com/example-14/)，取[公开压缩包](https://lsdyna.synopsys.com/wp-content/uploads/dynaexamples/ex_14_solid_elform_1.k.zip)内的 `ex_14_solid_elform_1.k`。[观测摘要](observations.json)列出压缩包、模型、配方、客户端和两轮运行的 SHA-256。模型文件为 43799 字节，含 324 个节点。按原样保存到本地。以下命令从仓库根目录运行。先省略 `--native-executable` 可在独立新目录只做发现和几何预检，状态为 `checked`。

```text
python -m examples.workflows.recipe_sweep --model "<example-14.k>" --recipe node_distance --cases docs/decisions/evidence/a09-recipe-sweep/plate50.csv --profile compact --native-executable "<exe>" --output "<new>" --stop-after 3
python -m examples.workflows.recipe_sweep --model "<example-14.k>" --recipe node_distance --cases docs/decisions/evidence/a09-recipe-sweep/plate50.csv --profile compact --native-executable "<exe>" --output "<new>" --resume
```

复验错误隔离时，将两条命令中的表换为 `plate50-one-missing.csv`，接口换为 `full`，另用新目录。两条均预期退出码 1。`summary.csv` 包含各组参数和产物，`comparison.svg` 给出分量和距离曲线，`state.json` 保存每组状态和失败原因。`summary.json` 的哈希与上述文件对照。失败组和成功组续跑时都不再提交，需要改输入时另建结果目录。compact 完成后再次 `--resume`，检查点及两份输出摘要保持相同。

前提是使用原始模型、表、接口、模式、客户端、配方和安装版本。首个 Ctrl+C 请求在当前作业结束时暂停。若进程在提交后被强制中断，续跑只接收一份与当组完全对应、可验证的完整收据。收据缺失或不唯一时会停止，防止重复执行。强制中断和 N=3 个并发 Python 子进程在[隔离模拟测试](../../../../tests/test_recipe_sweep.py)中验证，未用本机引擎并行或强杀。对 `part_bounds` 和 `node_set_stats`，参数表头分别改用 `id,part_id` 和 `id,set_id`。这些接口已经过小型模型预检，本页的 50 组实际执行仅覆盖 `node_distance`。

## 独立校验

[逐组记录](runs.csv)保留 100 行、原生数值文本、执行时间和作业摘要。仅公开哈希，不含用户路径或原始日志。对第 i 行从 0 开始编号，以 i 除 9 求得商 x 和余数 y。若 x 为奇数，令 y 取 8−y。起点固定为节点 1，坐标为原点。终点为节点 4(9x+y+1)，坐标为 (1.25x, 1.25y, 1)。原始模型的固定列坐标已与此式逐项对齐。

`python -m pytest -q tests/test_recipe_sweep_evidence.py` 可在没有引擎时核对行号、解析解、两轮共同的渲染程序哈希、原生 CSV 的 CRLF 字节哈希、99 个不同的作业 ID、无重叠时间区间和 SVG 点数。该检查验证保存的记录，不能代替在新版本上运行。

A09 保持部分完成。当前实现是对固定模型进行测量的有界客户端。真正的并行原生批处理、通用模型输入参数扫描和完整的 `run_sweep` 工具仍待验证。
