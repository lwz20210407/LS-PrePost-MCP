# I08 接触创建与引用检查的 MCP 目录复核

在提交 `426616d8770b2c9db0ccd2f9e13104891230b436` 的独立 Git 导出目录内采集默认、full、compact 三种 MCP 目录。采集前、采集后和独立核验阶段逐次比对全部 3310 份导出文件。1295 个源码与测试输入的快照摘要为 `fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7`。

默认与 full 均列出 167 个工具，二者响应逐字节相同。compact 列出 3 个入口，分页顺序和数量保持为 50、50、50、17。按短名及操作编号分别核对 334 份描述。与[上一次检查](../i08-erosion-discovery/report.md)相比，`find_recipe`、`create_entities`、`check_model`、`mesh_ops` 和 `validate_model_references` 的说明与摘要发生了变化。独立读取程序核对 5 个摘要、10 个描述入口以及所有参数表、必填字段、完整输入结构和迁移元数据，未发现其他协议变化。

[本轮证据](evidence.json)保留 18 个既有产品文件和 4 份测试的身份，增加了 `pre_tools.py` 的来源绑定。既有产品中 `server.py`、`automation/recipes.py` 与 `model_target_tools.py` 有变动。目录验证只反映公开声明，兼容别名对额外参数的运行时拒绝、接触配方的具体参数和生成结果另行验证。本轮没有执行工程操作、原生作业或求解。

在有完整 Git 历史的检出目录运行 `python -m pytest -q tests/test_migration_discovery_evidence.py` 可检查历史绑定和当前声明。
