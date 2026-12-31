# I08 复核完整部件选择的视图说明

提交 `c1ae39fcc59439969260116627242b035634da0f` 支持用覆盖完整部件的节点、壳或实体选择来确定视图中心。与[上次核对](../i08-recorder-sweep/report.md)相比，22 个产品文件中只有 `view_tools.py` 的摘要改变。

本次核对了导出的 4,249 个 Git 对象。采集前、采集后及独立复查时，1,451 个源文件和测试输入的快照摘要均为 `dbb3388d708f0d2308b6c979446442df89b390a039677d52ebe7a3e5ac4b8f56`。

分别通过 MCP 标准输入输出读取 default 和 full 模式的 167 项工具。compact 模式有 3 个入口、4 页目录，按名称及操作标识符读取 334 份描述。三种模式中，只有 `set_view` 的说明文字改变。compact 模式的 `set_view` 和 `presentation.set_view` 都返回新说明。参数、必填字段、目录摘要和迁移关系均保持原样。

[采集摘要](evidence.json)和[核对测试](../../../../tests/test_migration_discovery_evidence.py)仅覆盖接口发现。本次未执行视图操作，未启动 LS-PrePost 或求解器。
