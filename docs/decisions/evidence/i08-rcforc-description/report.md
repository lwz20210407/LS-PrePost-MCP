# I08 复核 RCFORC 的原生读回说明

提交 `3c0f23f734e02362c47e6c15b6b65d5889f37034` 在 `extract_database` 的帮助中说明如何按接触编号和侧别核对 `binout0000` 中的 RCFORC 横向力与力矩。与[上次核对](../i08-blank-view/report.md)相比，22 个接口发现相关的产品文件中只有 `results_target_tools.py` 发生变化。

本次核对了 4,325 个 Git 对象。采集前、采集后和独立复核时，1,472 个源码和测试输入的快照摘要均为 `51f316c432172443a5c86374cae6f79b4a8907047ebea280612dd954d1d229ee`。

通过 MCP 标准输入输出依次采集了 default 和 full 各 167 项工具，以及 compact 的 3 个入口、4 页目录和 334 份描述。default 和 full 中只有 `extract_database` 的说明改变。compact 按名称和 `results.extract_database` 查询均得到同一份新说明。逐项比较了全部参数定义、目录摘要、迁移关系与其他描述，结果保持一致。

[采集摘要](evidence.json)和[核对测试](../../../../tests/test_migration_discovery_evidence.py)只覆盖接口发现。此次未执行数据库读回，也未启动 LS-PrePost 或求解器。
