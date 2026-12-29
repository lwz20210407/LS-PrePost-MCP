# G04 端点归属调整后的结果查询复测

在提交 `3b497c60` 上，用 full 和 compact 两种 MCP 入口复跑[六组公开结果文件的 19 个请求](../g04-result-selectors/observations.json)。每个入口都返回了 14 个带缺失属性提示的部分结果，并按预期拒绝 5 个无效请求。两个入口共核对 4,238 行实体、4,204 个标量。另用 Q03 提取了 14 组场量，逐项比较 2,854 组实体值与存活标记，均与查询一致。

[本轮记录](geometry-replay.json)的 52 个作业与此前的 676 个作业没有重复。用例、结果摘要及输入文件族与[上轮记录](../g04-save-schema/geometry-replay.json)逐项相同。原有五个模块中只有 `entity_query.py` 更改，本次还记录了 `selectors.py` 和 `endpoint_ownership.py` 的源码摘要。[离线检查](../../../../tests/test_result_entity_receipts.py)核对当前源码、历史文件与作业身份。读取使用 lasso-python 2.0.4。没有运行原生程序或求解器。
