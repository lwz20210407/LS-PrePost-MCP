# I08 复核 ELOUT 梁单元读回说明

提交 `00c2391e4b2ce3ef3d72e3106aa9ded392ade36f` 在 `extract_database` 的帮助中说明如何核对 `binout0004` 中的 ELOUT 梁轴力与局部力矩。此路径要求所有状态下只有同一根梁。与[上次核对](../i08-rcforc-description/report.md)相比，22 个接口发现相关的产品文件中只有 `results_target_tools.py` 发生变化。

本次核对了 4,339 个 Git 对象。采集前、采集后和独立复核时，1,477 个源码和测试输入的快照摘要均为 `3a6275efe72f2cb80d7b6f09b17504497ffff42263ef203148dc7d1c2c585df1`。

通过 MCP 标准输入输出依次采集了 default 和 full 各 167 项工具，以及 compact 的 3 个入口、4 页目录和 334 份描述。default 和 full 中只有 `extract_database` 的说明改变。compact 按名称和 `results.extract_database` 查询均得到同一份新说明。逐项比较了全部参数定义、目录摘要、迁移关系与其他描述，结果保持一致。

[采集摘要](evidence.json)和[核对测试](../../../../tests/test_migration_discovery_evidence.py)只覆盖接口发现。此次未执行数据库读回，也未启动 LS-PrePost 或求解器。
