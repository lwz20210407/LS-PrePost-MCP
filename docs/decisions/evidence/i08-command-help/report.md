# I08 命令帮助的目录复核

在提交 `ee5d35c810e1eec60c47a9795940f082dfe33741` 的独立 Git 导出目录中，通过 MCP 标准输入输出依次采集默认、full、compact 三种目录。采集前后与独立复核时均核对 3,572 个 Git 文件和 1,333 个源码与测试输入。快照摘要为 `ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1`。

默认与 full 均列出 167 个工具，响应逐字节相同。compact 公开 3 个入口，四页共列出 167 项操作。按名称以及操作编号分别核查全部操作，得到 334 份描述。与[上次采集](../i08-field-recording/report.md)相比，只有 `command_help` 新增了可选布尔参数 `include_private`，默认值为 `false`。该变化反映在 compact 的两次操作查询中。必填项、其他参数、说明、目录顺序及迁移信息均保持一致。

[本轮证据](evidence.json)保留原有 20 个产品文件和 4 个测试文件的身份记录，并纳入 `knowledge.py`。独立复核程序仅使用 Python 标准库。检查范围限于目录声明，本次未执行工程操作、原生作业或求解。可在保留完整 Git 历史的检出目录执行 `python -B -m pytest -q tests/test_migration_discovery_evidence.py` 复核。
