# G04 结果查询与 Q03 场量交叉核对

在提交 `5e3412a8` 上，用两种 MCP 入口复跑[原始查询](../g04-result-selectors/observations.json)。38 次查询中，28 次因属性不完整返回部分结果，10 次按预期拒绝。14 次场量提取完成，共核对 4,238 行记录、4,204 个标量和 2,854 个对应场量值。各项读数与[前次记录](../g04-field-precision/geometry-replay.json)相同。

[本轮记录](geometry-replay.json)的 52 个作业与前 624 个作业没有重用。[离线核对](../../../../tests/test_result_entity_receipts.py)逐项比较请求结果与来源摘要。读取使用 lasso-python 2.0.4。此处只核验数据查询，未执行求解器或原生窗口操作。
