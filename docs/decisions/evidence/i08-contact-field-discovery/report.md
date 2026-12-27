# I08 接触配方与场量说明的 MCP 工具发现复测

从提交 `9d77ff8f0070e80a7162c399969cc46dbb07ad93` 导出独立目录，依次连接默认、full 和 compact 三个 stdio 服务。采前、采后和独立复核均逐个校验 3262 个 Git 文件，其中 1276 个源码和测试输入的摘要为 `f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509`。

默认与 full 各列出 167 项工具，含 25 个正式名称、142 个兼容名称。compact 的三个入口均声明拒绝额外字段，分页返回 50、50、50、17 个操作。分别按名称和操作编号查询了 334 份描述。

与[前一轮](../i08-compact-mesh-discovery/report.md)相比，`find_recipe`、`run_recipe` 和 `extract_field` 的说明发生变化，分页摘要仅 `run_recipe` 更新。操作名称、顺序、所有参数模式、必填字段、兼容期和迁移元数据保持一致。四个已绑定产品文件有变化，另纳入 `automation/contact_recipes.py`，共跟踪 18 个产品文件和 4 个测试文件。

[证据](evidence.json)给出协议原件、标准库独立读取程序和源码的摘要。此次只查工具发现和描述，没有执行工程操作、原生作业或求解。复核当前声明及历史源码可在完整检出目录运行 `python -m pytest -q tests/test_migration_discovery_evidence.py`。
