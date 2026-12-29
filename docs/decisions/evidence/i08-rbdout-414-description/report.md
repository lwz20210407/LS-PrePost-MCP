# I08 核对 4.14 的 RBDOUT 帮助说明

从 `d694781810934979c9b577628a641c2eea14635c` 的干净检出导出 Git 归档，核对全部 4,418 个文件。采集前、采集后和独立复核时，1,496 个源码及测试输入的快照摘要均为 `828442cd191640049863302379cafbc2a8b9e551460b322849bf9113683279c4`。

通过标准输入输出逐项核对 default 和 full 各 167 个工具、compact 的 3 个入口、4 页目录和 334 份详细说明。与[上一版](../i08-rbdout-description/report.md)相比，唯一差异是在 `extract_database` 的 RBDOUT 刚体 `global_dy` 说明中加入 `4.14.0.1`。按名称和 `results.extract_database` 查询得到同一段新说明。完整输入参数、目录摘要、迁移关系及其他工具描述均一致。

[采集摘要](evidence.json)和[核对测试](../../../../tests/test_migration_discovery_evidence.py)只覆盖接口发现。22 个发现相关产品文件中仅 `results_target_tools.py` 有变化。本次未启动 LS-PrePost、求解器或数据库读回作业，4.14 读回兼容性需查阅相应的原生实测。
