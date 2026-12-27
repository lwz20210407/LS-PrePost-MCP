# P02 引用字段、参数定义和 INCLUDE 编辑的五版复核

在干净提交 `b946e7b515ffe656b47f4b25f36d8f148b241640` 上，通过 [include_card_edits.py](../../../../examples/workflows/include_card_edits.py) 运行[前轮 Bolt A Explicit 的四文件输入](../p02-five-builds/report.md)。单位为 `kg-mm-ms`。先分别验证 full 和 compact 的纯主机路径，再在 4.13、4.14、4.10.11、4.11、4.12 上依次执行原生重开。4.10.11 的文件版本为 4.10.0.1。

[本轮回执](evidence.json)中每次编辑前后都通过 `model_info` 读取参数清单、两个参数化字段和材料屈服强度。主文件 `mainboltaexpl.k` 中的行号按 1 起算。

| 定义行 | 定义 | 使用行 | 读取的字段 | 数值 |
| ---: | --- | ---: | --- | ---: |
| 23 | `tEnd = 5.0` | 82 | `*CONTROL_TERMINATION.endtim`，原文 `&tEnd` | 5 ms |
| 36 | `dtPlot = TEnd/100.0` | 135 | `*DATABASE_BINARY_D3PLOT.dt`，原文 `&dtPlot` | 0.05 ms |

将 `bolted_connection_a.k` 第 159 行的屈服强度从 0.18 改成 0.19 GPa，在第 157 行插入材料 901，随后删除它。逐步比对所有四份文件字节，删除后与仅更改屈服强度的模型相同。删除在用的材料 10 时因第 153 行的部件引用而被拒绝，拒绝的作业没有生成 deck。

每版分别保存插入后和删除后的模型，先读入模型再从保存目录原样重开。20 个原生进程均确认 1,946 个节点、1,341 个单元、部件 10、20、100。原生记录保留 `engine_status=unverified`。没有运行求解器。

复核命令为 `python -m pytest -q tests/test_include_card_matrix.py tests/test_parameter_binding_replay.py`。
