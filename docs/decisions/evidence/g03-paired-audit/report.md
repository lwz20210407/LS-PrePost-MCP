# G03 在模型检查变更后复核关键字集合与结果配对

从 [Bolt B Explicit 的固定版本](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)
逐个核对 4 份关键字文件和 103 卷结果。107 个 SHA-256 与[上游核验](../g03-selector-states/source-check.json)
及 [I01 原始清单](../i01-result-family/evidence.json) 一致。原文件在两次运行前后未变。

在干净提交 `b01da85d37537780e38dd9ed6b0ebbef50b1a003` 上，用原控制器和原客户端分别启动 full 与 compact
两个 stdio MCP 服务。每个服务发起 11 次 `query_entities` 查询，无原生作业或求解器运行。
[上一轮的命令和反例](../g03-paired-sets/report.md)仍可复现原测试范围。

| 条件 | 关键字模型 | 参考构形 | 第 102 状态 |
|---|---:|---:|---:|
| 节点集 20 | 17 | 17 | 17 |
| 节点集 20 且 X 大于 77.5 | 0 | 0 | 17 |

两个服务的结果相同。对 17 个节点逐个核对 ID 和坐标，参考 X 为 75，变形后为 80。
结果文件查询均保留 `partial`，因为未确认所请求的材料及截面属性。每个服务另外拒绝 5 次查询，
分别对应未显式配对、参考坐标不同、壳归属不同、实体连接顺序不同和梁方向不同。4 个反例只改动隔离副本。

13 个绑定文件中，变化的 3 处为 `model_target_tools.py`、`domain/model/geometry.py`
和 `domain/model/selectors.py`。[本轮回执](observations.json)与旧回执逐条对照，22 个新作业均有独立
作业号、请求及结果摘要，业务字段、状态、告警与拒绝事由均相同。[回归测试](../../../../tests/test_paired_set_receipts.py)
额外核查三轮 Git 树和各个文件的 LF 摘要。此处只记录主机复验，未变更验收状态。

与[单独更新选择器后的复验](../g03-paired-selector/report.md)相比，本轮绑定范围内再变更了
`model_target_tools.py` 和 `domain/model/geometry.py`。三批共 66 个请求的作业号、
交换记录摘要和回执摘要均各自唯一。六个历史探测样本另外保留。
