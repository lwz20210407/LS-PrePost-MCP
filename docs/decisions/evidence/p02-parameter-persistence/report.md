# P02 保存模块更新后的参数化 INCLUDE 操作复测

[本轮清单](evidence.json)来自干净源码 `648be4db083f78f8b7304190093100e4593787ae`。用 [include_card_edits.py](../../../../examples/workflows/include_card_edits.py) 的 full 和 compact 入口重放[公开 Bolt A Explicit 四文件模型](../p02-five-builds/report.md)。按案例采用 kg、mm、ms。先核实[主机编辑和错误处理](../p02-p03-material-routing/report.md)，再用五版 LS-PrePost 读取和重开保存结果。[前版回执](../p02-parameter-replay/report.md)及源文件摘要保持不变。

| mainboltaexpl.k 定义行 | 参数 | 引用行 | 读取的属性 | 应得数值 |
| ---: | --- | ---: | --- | ---: |
| 23 | `tEnd = 5.0` | 82 | `*CONTROL_TERMINATION.endtim` | 5 ms |
| 36 | `dtPlot = TEnd/100.0` | 135 | `*DATABASE_BINARY_D3PLOT.dt` | 0.05 ms |

用 `model_info` 在编辑前后逐项核实原始参数名、表达式、引用和数值。在 `bolted_connection_a.k` 第 159 行把屈服强度由 0.18 改成 0.19 GPa，在第 157 行插入材料 901，再删除这条材料。删除后四个文件都与仅改屈服强度时逐字节一致。另尝试删除被第 153 行部件引用的材料 10，系统拒绝写出模型，保留悬空引用的文件与行号。

## 五版分别验证的输出

| LS-PrePost | 文件版本 | MCP 入口 | 原生进程 |
| --- | --- | --- | ---: |
| 4.13 | 4.13.0.1 | full | 4 |
| 4.14 | 4.14.0.1 | compact | 4 |
| 4.10.11 | 4.10.0.1 | full | 4 |
| 4.11 | 4.11.0.1 | compact | 4 |
| 4.12 | 4.12.0.1 | full | 4 |

每版含 4 次编辑请求、2 次保存和 4 次原生读取。分别在材料 901 插入、删除后保存，逐份核对模型原件和保存副本。20 次原生读取均得到 1,946 个节点、1,341 个单元和部件 10、20、100。原生引擎记录为 `unverified`，以独立读取和模型比对为准。另有 8 个独立主机作业，共 58 个作业标识，包含按预期被拒绝的删除请求。没有运行求解器。

在具备完整 Git 历史的目录，用 `python -m pytest -q tests/test_material_host_routes.py tests/test_parameter_binding_replay.py` 核对新旧输入、源码、文件内容与逐版回执。
