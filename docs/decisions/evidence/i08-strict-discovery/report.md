# I08 严格参数与双入口元数据复测

[本次证据](evidence.json)保留两次独立的真实 MCP stdio 采集，
[历史证据](../i08-selector-discovery/evidence.json)保留原有数组长度字段和原始摘要。
本项是客户端发现机制的 L1 检查，没有启动 LS-PrePost，也没有执行任何模型操作。

| 取样提交 | 核对的 Git 对象 | 源文件 | 默认及 full | compact | 主环境回归 | 无可选 SDK 环境 |
| --- | ---: | ---: | --- | --- | --- | --- |
| c7e5663c | 2,797 | 1,180 | 各 167 项 | 3 个工具、334 次描述 | 31 通过 | 18 通过、2 未选 |
| b946e7b5 | 2,798 | 1,181 | 各 167 项 | 3 个工具、334 次描述 | 31 通过 | 18 通过、2 未选 |

两次使用各自提交的独立 Git 导出，逐个比对对象并记录换行差异。前后只变更
`model_target_tools.py` 和 `test_model_check_unused_tolerance.py`。
两次的默认、full、compact 三份原始协议记录逐字节相同，独立复读仅使用标准库，
无导入客户端及产品实现。当前绑定为第二次采集的十个产品文件和四个测试文件。
完整环境各含 6 个 stdio 测试，最小环境未选的测试没有计作通过。

- 167 项操作中，25 个为主名称，142 个为兼容名称。沿用 v0.6 兼容期。工具登记不证明后端可用或新旧调用语义完全一致。
- 完整模式新增 20 个主名称拒绝额外参数，累计 25 个。精简模式的 167 个直接调用入口均拒绝额外参数。通过短名及操作 ID 查询时，两者返回相同的方法名。
- model_info 新增 fields、keyword、match 可选参数，check_model 新增 native_keyword_check，默认关闭。所有已有必填项保持不变。
- query_entities 的七处数组约束由字符长度字段改为 minItems 和 maxItems。特征角选择的起始壳单元数为 1 至 20,000，布尔组合的操作数为 2 至 32。旧协议记录保留实际发布过的 minLength 和 maxLength。

可用 `python -m pytest -q tests/test_migration_discovery_evidence.py` 核对两次提交差异、所有主名称和兼容名称的公开参数表及历史证据链。
