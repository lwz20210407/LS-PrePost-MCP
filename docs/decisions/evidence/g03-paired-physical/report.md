# G03 结果读取与模型入口变更后的配对回放

在干净提交 `2b639fafde8049342b796d389fd52a68b3f0bb22` 上复验 [Bolt B Explicit](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)。读取前后核对 4 个关键字文件和 103 卷结果文件，所有输入均匹配[原始来源检查](../g03-selector-states/source-check.json)。

full 和 compact 通过 stdio 各执行 11 个请求。[本轮记录](observations.json)与[上一轮](../g03-paired-audit/report.md)的计算结果逐项相同。17 个节点的集合、参考坐标和变形坐标均经独立核对。未配对时操作拒绝查询，另有参考位置、所有权、连接顺序及梁方向不一致四类拒绝。未核实的材料和截面属性仍标为缺失，不计作完整属性覆盖。

13 个已跟踪文件中，`model_target_tools.py` 和 `domain/results/lasso_backend.py` 在本次发生变化。四轮共 88 份作业、交换记录和回执各自唯一。早期 6 个探测样本另存。此处仅记录主机实测，未启动原生应用或求解器，未更改验收状态。

在带完整历史的检出目录运行 `python -m pytest -q tests/test_paired_set_receipts.py` 可复核各轮来源、输入摘要和逐个请求的结果。
