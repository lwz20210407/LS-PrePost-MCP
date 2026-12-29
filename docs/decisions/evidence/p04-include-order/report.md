# 普通 INCLUDE 中的节点集顺序

在 [Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip) 的四文件装配上，按 120、110、20、10 的顺序读取四个节点集，分别得到 21、49、17、45 个成员。[工作流](../../../../examples/workflows/ordered_include_sets.md)按首次出现的顺序把 132 个节点写入主文件副本中的 LIST 602。源文件未改动，三个子文件的副本也保持原字节。

通过 full 和 compact 两个 MCP 入口各执行一次创建、保存和重开。LS-PrePost 4.13 分别在保存前和重开后读到 1,946 个节点、1,341 个单元以及部件 10、20、100。另按固定列宽独立读取原始四个集合与每份保存件，逐项核对集合 ID、全部成员及顺序。两个入口写出的四份文件摘要逐一相同。

full 的外层检查脚本复用变量，导致两个原生作业结束后误将成员列表与源码摘要比较。保留首次失败及原始作业，修正脚本后独立复核，未重跑。compact 的外层检查与离线复核均通过。[实测记录](observations.json)区分了这两次运行的外层状态。[回归检查](../../../../tests/test_ordered_include_receipts.py)核对来源与输出摘要、作业身份和顺序摘要。

此处验证的是重开的 K 文件中的显式 LIST。未验证 LS-PrePost 内部的集合槽位，也未改变已有 ADD 的顺序或运行求解器。
