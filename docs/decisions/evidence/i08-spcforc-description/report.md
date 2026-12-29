# I08 复核 SPCFORC 原生读回说明

提交 `7fd277db18e96c12f0dc126fcb75edd2b3420b36` 更新了 `extract_database` 的说明，明确列出不同版本下 SPCFORC 力和力矩的原生读取方式。与[上次核对](../i08-complete-part-view/report.md)相比，22 个接口发现相关产品文件中仅 `results_target_tools.py` 的摘要发生变化。

本次核对了导出的 4,271 个 Git 对象。采集前、采集后及独立复查时，1,459 个源文件和测试输入的快照摘要均为 `be8531ddaadf3848329302e54a9d13321ccef4f9097d6e57372187a9532b24cc`。

通过 MCP 标准输入输出分别核对 default 和 full 模式的 167 项工具。compact 模式有 3 个入口、4 页目录和 334 份描述。三种模式中仅 `extract_database` 的说明改变。compact 模式按 `extract_database` 和 `results.extract_database` 查询得到相同的新说明，其他参数定义、目录摘要和迁移关系均保持不变。

[采集摘要](evidence.json)和[核对测试](../../../../tests/test_migration_discovery_evidence.py)只覆盖接口发现。本次未读取 SPCFORC 数据，未启动 LS-PrePost 或求解器。
