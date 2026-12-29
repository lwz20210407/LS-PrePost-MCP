# I08 时程表格校验改动后的接口发现复测

从提交 `76d4aff0815fcca9292c0b0eeda88cc1c5389560` 导出 4,098 个 Git 文件，逐一核对 Git 对象。采集前后和复核时分别检查 1,416 个源码和测试输入。三次快照的 SHA256 均为 `61597f3e923a58ab6efbd2334ed4ba0672b389fb6824a7b3b53e0bdc37405ef4`。

[上次复测](../i08-legacy-validation/report.md)绑定的 22 个产品文件中，只有 `history_tools.py` 有变化。通过 MCP 标准输入输出重新列举默认和 full 模式的 167 个工具，分别核对 compact 模式的 3 个入口、4 页操作目录及 334 份描述。按操作名和操作标识符读取的描述一致。三份原始响应逐字节匹配上次记录，全部工具的参数、必填字段和迁移关系保持不变。

[采集摘要](evidence.json)和[复核测试](../../../../tests/test_migration_discovery_evidence.py)只覆盖接口发现。本次未运行时程提取、LS-PrePost 或求解器。
