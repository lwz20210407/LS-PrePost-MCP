# G03 共边特征角、表面节点和跨帧对照

在提交 `b946e7b515ffe656b47f4b25f36d8f148b241640` 的干净工作树上，使用 full 和 compact 两种 stdio MCP 配置，复查[前轮的三个公开输入](../g03-feature-predicate/report.md)。两种配置都绑定 1,181 份执行源码的快照。选择器和跨帧示例均有修改，下表列出重新执行的主机结果。

| 场景 | 独立作业数 | 结果 |
| --- | ---: | --- |
| [表面与节点选择](surface.json) | 62 | 16 组，396 条曲线，34,416 个样本 |
| [按共边特征角选择壳片](states.json) | 56 | 12 组，15,046 行范围内场量，154 行选中场量，256 条曲线，21,482 个样本 |
| [直接传入特征角谓词](direct.json) | 36 | 6 组范围分别查询模型、参考帧和变形帧，逐行与前后两轮按 ID 选取的结果比对 |

直接查询使用种子壳片、部件范围、夹角阈值，必要时与质心盒求交。Bolt B 的窄选区从 0 片变为 1 片，另一个选区从 1 片变为空。HAT 由 700 片变为 1 片。各条件选中的壳片编号、属性和告警与前次实测一致。对不完整的连接和缺失材料或截面身份保留 partial。

本次查询仅在主机执行，没有启动 LS-PrePost 或求解器。独立复核可运行 `python -m pytest -q tests/test_result_surface_receipts.py tests/test_feature_angle_states_receipts.py tests/test_direct_feature_angle_receipts.py`。
