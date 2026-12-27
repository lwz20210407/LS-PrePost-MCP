# I08 紧凑入口和网格配方的工具发现实测

从提交 `b01da85d37537780e38dd9ed6b0ebbef50b1a003` 导出独立目录，分别启动默认、full、compact 三个 stdio 服务。采前、采后、独立复核时均逐个核对 3134 个 Git 文件及其中 1254 个源码和测试输入。三次源码摘要均为 `e8a4f69b9a48e6a93efd3c418a75587a222155c2be985eaf2e379cc3020b6938`。

默认与 full 各列出 167 项工具，包含 25 个正式名称和 142 个兼容名称。compact 列出三个入口，分四页返回 50、50、50、17 个操作。逐一按名称和操作编号查询，核对了 334 份描述。

## 与[上次采集](../i08-keyword-view-discovery/report.md)的差异

- `lspp_find_operations`、`lspp_describe_operation`、`lspp_run_operation` 三个入口的参数模式现均明确声明 `additionalProperties: false`。
- `find_recipe` 和 `run_recipe` 的工具说明有更新，compact 分页中仅 `run_recipe` 的摘要变更。
- 167 个操作自身的参数模式、必填字段、顺序和迁移元数据均保持一致。
- 原来绑定的 16 个产品文件中，`automation/recipes.py`、`model_target_tools.py` 和 `server.py` 有变化。本轮另纳入实现四个网格配方的 `automation/mesh_recipes.py`。四个已绑定测试文件保持原样。

[本轮证据](evidence.json)包含协议原件、独立读取程序及被测文件的摘要。只使用标准库的读取程序未导入产品或采集客户端。本次仅核查 MCP 工具目录与操作描述，未调用工程操作或启动原生应用，未更改验收状态。

在有完整 Git 历史的检出目录运行 `python -m pytest -q tests/test_migration_discovery_evidence.py` 可复查当前工具声明与各版来源。
