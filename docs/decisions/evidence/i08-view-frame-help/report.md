# I08 复核取景时的投影与缩放说明

提交 `e27b1d38051d41fc1ae0d2d1896f9dd2491e9eb5` 更新了 `set_view` 的帮助文字。批处理中显式指定投影并使用 `fit` 或 `center_on` 时，未指定的缩放值默认为 1。与[上次核对](../i08-spcforc-description/report.md)相比，22 个接口发现相关产品文件中只有 `view_tools.py` 的摘要发生变化。

本次核对了 4,304 个 Git 对象。采集前、采集后和独立核对时，1,466 个源码和测试输入的快照摘要均为 `0d379fa70020f64e1d58d2def179a700df27c1dd0bca2f205b3e91b586b49234`。

通过 MCP 标准输入输出分别核对 default 和 full 模式的 167 项工具。compact 模式有 3 个入口、4 页目录和 334 份描述。只有 `set_view` 的说明发生变化。compact 模式中，按名称和操作标识符查询均得到新说明，目录中该项的摘要也同步改变。所有参数定义、必填字段、其他工具的说明和迁移关系保持原样。

[采集摘要](evidence.json)和[核对测试](../../../../tests/test_migration_discovery_evidence.py)只覆盖接口发现。本次未执行取景操作，未启动 LS-PrePost 或求解器。
