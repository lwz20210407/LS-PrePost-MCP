# Bolt A 壳部件的两轮原生导出

[四文件装配复核](../p04-shell-selector/report.md)使用的原始资料来自 [Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip)。本次另外从 `bolted_connection_a.k` 摘取 20 号部件、关联截面和材料、556 个四节点壳单元及其 617 个节点。数据行保留原固定列，组成单文件网格。这个副本不包含其他部件、载荷或分析控制卡。

两种 MCP 入口分别对网格副本执行 `create_entities`。沿用同一部件选择器创建壳集 801 和正负 Y 两个方向的 Segment 集 802、803。两份输入及两份创建结果的摘要分别一致。随后每个入口调用一次 `export_keyword`，再以这次实际写出的文件为输入，重开并执行第二次原生导出。四次作业均使用 LS-PrePost 4.13。

| 核对内容 | MCP 创建件 | 首次原生导出 | 重开后再次导出 |
| --- | --- | --- | --- |
| 集合卡在文件中的先后 | 801、802、803 | 802、803、801 | 802、803、801 |
| 801 内部成员 | 556 个壳 ID | 全部按原顺序 | 全部按原顺序 |
| 802、803 内部成员 | 各 556 行，方向相反 | 每行及行内节点顺序相同 | 每行及行内节点顺序相同 |
| 节点与单元 | 617 个坐标、556 个壳连接 | 逐 ID 相同 | 逐 ID 相同 |

LS-PrePost 首次导出时把两张 Segment 卡移到了壳集之前。集合内部顺序与卡片在文件中的先后单独记录。节点坐标和单元归属、连接均与原始子网格逐一比对。此处未核对内部槽位、整个 INCLUDE 装配的原生导出或求解行为。

[独立校验脚本](../../../../tests/test_shell_export_receipts.py)中的 `part20` 可从原模型恢复测试输入。已取得导出文件时可在项目根目录运行以下命令，复核固定列、方向及有序成员。脚本只读取给定文件，不会启动 LS-PrePost。

```text
python -m tests.test_shell_export_receipts bolted_connection_a.k first/model.k second/model.k
```

[实测记录](observations.json)保留两条输入链、各次作业身份、请求与输出摘要。
