# I08 核对 RBDOUT 刚体位移的工具说明

在 `9e8f162e` 和 `0921b3a6` 的干净检出上导出 Git 归档，通过 MCP 标准输入输出逐版采集三个入口。前一版取得的三份原始响应与[上次登记的 ELOUT 版本](../i08-elout-description/report.md)逐字节一致。后一版的 22 个接口发现产品文件中，只有 `results_target_tools.py` 改变。

| 采集版本 | Git 文件数 | 快照文件数 | 采集前、采集后及独立复核时的 SHA-256 |
|---|---:|---:|---|
| `9e8f162e` | 4,377 | 1,488 | `5ca6b90fbbedac91621beb7ab5f05dc3d7b1b44883fc6e3e2263a44760c899fd` |
| `0921b3a6` | 4,395 | 1,492 | `673c358f5bab536d77d9bc98e55e755ca965cb5bebff408233aeaa47d2c00547` |

每版 default 和 full 各返回 167 个工具，compact 返回 3 个入口。按 compact 的 4 页目录分别用工具名和操作标识查询，共取得 334 份详细说明。对照两版全部描述、参数表和迁移信息，唯一变化是 `extract_database` 的帮助新增一段文字，说明按刚体读取 RBDOUT 的 `global_dy` 时，状态间标识应保持固定，XY 输出没有标题，标题由 LSDA 元数据提供。compact 从 `extract_database` 与 `results.extract_database` 得到的说明相同。未发现参数或命令注册变化。

[采集摘要](evidence.json)及[核对测试](../../../../tests/test_migration_discovery_evidence.py)仅用于接口发现。本轮未读取实际数据库，未启动 LS-PrePost 或求解器。
