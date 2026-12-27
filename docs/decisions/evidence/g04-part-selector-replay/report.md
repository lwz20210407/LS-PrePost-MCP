# G04 部件范围检查后的结果实体识别

在干净提交 `612b716bdc6fc79ab7f228a440b8d74fa89a3c64` 上复用[实体查询](../g04-result-selectors/report.md)的 19 组输入、命令与判据。工作树快照含 1,116 份文件。[新记录](geometry-replay.json)逐个绑定 38 个识别作业与 14 个 Q03 场量作业。和[前一轮](../g04-target-replay/geometry-replay.json)的五个来源相比，只有 `entity_query.py` 改动。

full 与 compact 各 19 次读取，合计返回 4,238 行、4,204 个标量。14 次 Q03 读取对照 2,854 个值，全部一致。识别作业中 28 次按原记录保留部分属性缺失，10 次按预期拒绝。逐项比对用户编号、位置、数值、警告、拒绝原因及存储点，均匹配原记录。不沿用先前五轮的 260 个作业编号。

本轮采用主机 LASSO 读取，未启动原生程序或求解器。可用 `python -m pytest -q tests/test_result_entity_receipts.py` 复查历史链、当前源码和归档摘要。
