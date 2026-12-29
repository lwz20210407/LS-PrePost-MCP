# I08 模型标识诊断更新后的 MCP 工具发现复测

在提交 `2b639fafde8049342b796d389fd52a68b3f0bb22` 的独立 Git 导出目录中重新采集工具目录。三次逐一核对 3263 个 Git 文件，其中 1277 份源码和测试输入的摘要为 `0739c7e7ba92ab87e4c6d74f9044574826856cd4af6dec6ecbdaa9c10ce1c62d`。

默认和 full 各返回 167 项工具，包含 25 个正式名称与 142 个兼容名称。compact 有三个入口，分页结果为 50、50、50、17 项。按名称与操作编号分别核对 334 份描述。三份协议原件逐字节匹配[前一轮采集](../i08-contact-field-discovery/report.md)。18 个已绑定产品文件中，只有 `model_target_tools.py` 变化。四个已绑定测试文件保持原样。

[本轮证据](evidence.json)保留先前记录、Git 对象和协议原件的摘要。独立读取程序仅使用标准库。工具目录和描述一致只说明发现接口保持兼容。本轮没有执行工程操作、原生作业或求解。

在带完整历史的检出目录运行 `python -m pytest -q tests/test_migration_discovery_evidence.py` 可核对各版绑定与当前工具声明。
