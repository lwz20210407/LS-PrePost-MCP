# I08 场量与时程选择器的 MCP 元数据复采

在提交 `037bf4e6214f077456841d628237456d2977a931` 导出的独立目录按顺序连接默认、full 与 compact 三个真实 stdio 客户端。采前、采后与独立复核时，检查过 2959 个 Git 文件和 1202 份源码与测试输入。三次源码摘要均为 `116a1086e1e14fe87c9806c3bead9bc518eedb40939814607e0846ccffe064d4`。证据保存了原始字节和 LF 两种文件摘要。

默认与 full 各列出 167 项工具，包含 25 项正式名称与 142 个兼容名称。compact 列出 3 个入口，分页返回 50、50、50、17 项。按名称和操作编号分别请求描述，共检查 334 份回应。所有正式名称的 full 入参及全部 compact 入参继续拒绝未声明字段。兼容名称保留原迁移说明。

与前一档相比，只有 `extract_field` 与 `extract_history` 的描述和参数发生变化。二者新增可选的 `selector`，默认值为 `null`。两份定义与 `query_entities` 的 12 个类型定义逐项相同。既有参数、必填项、路由、别名和分页摘要均保持一致。

[前一档记录](../i08-strict-discovery/report.md) 和原始摘要均保留。[本次证据](evidence.json) 列出独立读取器、客户端、源码与三份协议记录的摘要。标准库读取器在隔离模式下逐项检查协议，未导入产品或客户端。仅执行发现和描述请求，未运行工程工具、LS-PrePost 或求解器。L1 结果仅覆盖发现元数据，任务状态未改变。

可在完整 Git 历史中运行以下测试，核对历史来源及当前 full 与 compact 的名称、操作编号和参数表。

```powershell
python -m pytest -q tests/test_migration_discovery_evidence.py
```
