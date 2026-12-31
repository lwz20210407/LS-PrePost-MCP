# G03 网格质量覆盖修复后的配对回放

在干净提交 `a443cb2110d84ec6e51b8ea3cbd551f17d9368cd` 上复验 [Bolt B Explicit](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)。读取前后核对 4 个关键字文件和 103 卷结果文件，所有输入均匹配[原始来源检查](../g03-selector-states/source-check.json)。

full 和 compact 通过 stdio 各执行 11 个请求。[本轮记录](observations.json)与[上一轮](../g03-paired-physical/report.md)的计算结果逐项相同。17 个节点的集合、参考坐标和变形坐标均经独立核对。未配对时操作拒绝查询，另有参考位置、所有权、连接顺序及梁方向不一致四类拒绝。未核实的材料和截面属性仍标为缺失，不计作完整属性覆盖。

13 个已跟踪文件中，`model_target_tools.py` 在本次发生变化。`domain/model/quality.py` 由独立质量测试覆盖。五轮共 110 份作业、交换记录和回执各自唯一。早期 6 个探测样本另存。此处仅记录主机实测，未启动原生应用或求解器，未更改验收状态。

在带完整历史的检出目录运行 `python -m pytest -q tests/test_paired_set_receipts.py` 可复核各轮来源、输入摘要和逐个请求的结果。

## 结果读取器变更后的复查

[本轮 22 个查询](observations-68.json)在干净提交 `ee5d35c8` 上执行，均使用 Bolt B 的 4 份关键字文件和 103 份结果文件作为源数据。两种 MCP 入口分别验证了 17 个节点在参考位置和第 102 个状态的位置，以及与平面筛选的交集。缺少配对关键字、坐标不符、壳归属错误、实体连接顺序错误和梁方向错误的请求都被拒绝。材料及截面关联仍未确认。

本轮换用新的启动脚本，查询脚本和客户端保持原样。[回归测试](../../../../tests/test_paired_set_receipts.py)逐条比对七轮回执，核对 154 个不同作业编号。此项仅验证主机读取结果文件。

## 更新端点归属判断后的复测

[22 次新请求](observations-80.json)在 full、compact 两个入口重新读取 Bolt B 的关键字和 d3plot。先核对全部 107 个输入文件，再逐次检查用户编号、参考和变形坐标选择及拒绝原因。两种入口的结果均与[之前的复测](observations-74.json)一致。连接、部件归属和梁方向不匹配的样本仍被拒绝。这次只运行 MCP 读取，未启动 LS-PrePost 或求解器。
