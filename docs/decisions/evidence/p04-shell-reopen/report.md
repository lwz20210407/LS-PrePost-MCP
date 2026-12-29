# Bolt A 四文件装配的集合保存与重开

沿用 [556 个壳面的选区与法向验证](../p04-shell-selector/report.md) 中两个 MCP 入口分别创建的装配。源文件来自 [Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip)。保留原文件和 INCLUDE 结构，在独立作业中对副本执行 `save_model`。

full 和 compact 各由 LS-PrePost 4.13 在保存前、直接重开保存件后检查一次。四次无图形界面检查均读到 1,946 个节点、1,341 个单元和部件 10、20、100。每个入口保存的四份文件分别与其输入逐字节一致。

独立读取两份保存件的固定列，核对 801 壳单元集的 556 个 ID 和 802、803 两个方向相反的 Segment 集的全部 556 行及各行节点顺序。再对两份保存件调用 `query_entities`。801 返回的 ID、部件和节点坐标逐项相符。由于模型还含梁，壳查询仍报告 `partial` 与 `*ELEMENT_BEAM` 连接信息缺失提示。802、803 的节点查询分别返回相同的 617 个节点，坐标与原模型一致。

这里的顺序核对仅针对保存件的 K 文件内容，未读取 LS-PrePost 内部集合槽位。未运行求解器。可查看[作业与摘要](observations.json)和[回归检查](../../../../tests/test_shell_reopen_receipts.py)。
