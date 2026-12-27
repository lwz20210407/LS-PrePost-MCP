# G04 结果实体与 Q03 场值复验

在干净提交 `b946e7b515ffe656b47f4b25f36d8f148b241640` 上，沿用[上一轮的六组公开输入和判据](../g04-feature-predicate/geometry-replay.json)。五项绑定源码中，`model_target_tools.py` 和 `domain/results/lasso_backend.py` 有变动。[本轮回执](geometry-replay.json)记录 52 个独立主机作业，与此前 364 项无重复。未调用 LS-PrePost 或求解器。

full 和 compact 各执行 19 次查询。28 次部分返回合计 4,238 行，其中 4,204 个标量可用。10 次不支持或无效的请求按预期被拒绝。14 次 Q03 读取逐项对照 2,854 个场量值。两种模式的行、属性、数值和拒绝理由均与历史观测一致。缺失材料或属性的实体保持原有限制，未用默认值补全。

复核命令为 `python -m pytest -q tests/test_result_entity_receipts.py`。
