# I08 配方与扫描更新后的 MCP 元数据复采

在提交 `50c24e30fc6573bd18aa3d175a760423a996d87a` 导出的独立目录按顺序连接默认、full 与 compact 三个真实 stdio 客户端。采前、采后与独立复核时，检查过 2973 个 Git 文件和 1207 份源码与测试输入。三次源码摘要均为 `f20a34e6f0bc482e945579fff77dfabaa06231a32bc1b708b1596a7f8ccc87be`。证据保存了原始字节和 LF 两种文件摘要。

默认与 full 各列出 167 项工具，包含 25 项正式名称与 142 个兼容名称。compact 列出 3 个入口，分页返回 50、50、50、17 项。按名称和操作编号分别请求描述，共检查 334 份回应。所有正式名称的 full 入参及全部 compact 入参继续拒绝未声明字段。兼容名称保留原迁移说明。

与前一档相比，15 份产品绑定文件中只有 `automation/recipes.py` 和 `automation/sweeps.py` 变化。三种配置的原始协议记录各自逐字节相同。`catalog.changed_schemas` 和 `changed_descriptions` 继续以严格参数版本为比较基线，便于核对场量与时程的两处查询变更。

[前一档记录](../i08-result-selector-discovery/report.md) 和原始摘要均保留。[本次证据](evidence.json) 列出独立读取器、客户端、源码与三份协议记录的摘要。标准库读取器在隔离模式下逐项检查协议，未导入产品或客户端。仅执行发现和描述请求，未运行工程工具、LS-PrePost 或求解器。L1 结果仅覆盖发现元数据，任务状态未改变。

可在完整 Git 历史中运行以下测试，核对历史来源及当前 full 与 compact 的名称、操作编号和参数表。

```powershell
python -m pytest -q tests/test_migration_discovery_evidence.py
```
