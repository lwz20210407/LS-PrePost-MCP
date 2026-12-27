# I08 模型检查、查询与视图参数的 MCP 实测

在提交 `565bf203fb9d52a31c2a74469a995b75749d2b52` 导出的独立目录先后连接默认、full 和 compact 三个 stdio 服务。采前、采后和独立复核时，均逐项检查 3033 个 Git 文件及其中 1226 份源码与测试输入。三次源码摘要均为 `1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4`。

默认和 full 分别列出 167 项工具。25 个正式名称保留严格参数校验，142 个兼容名称保留原有迁移声明。compact 列出 3 个入口，按 50、50、50、17 项分页。逐一使用工具名和操作编号查询，核对了 334 份描述。

## 相对[上次采集](../i08-recipe-sweep-discovery/report.md)的差异

| 工具 | 新的可选参数与默认值 | 说明变动 |
| --- | --- | --- |
| `check_model` | `native_include_snapshot` 默认为 `false` | 描述更新 |
| `query_entities` | `keyword_model` 默认为 `null` | 描述更新 |
| `set_view` | `save_native_view_name`、`restore_native_view_name` 均默认为 `null` | 描述更新 |
| `mesh_ops` | 无 | 描述与 compact 分页摘要更新 |

操作名称、顺序、迁移目标、兼容期及全部既有必填参数均保持不变。15 份已绑定产品文件中仅 `model_target_tools.py` 变化。本次另将定义视图工具的 `view_tools.py` 纳入检查。前一档的文件、历史 Git 对象与协议摘要均保留。

[本次证据](evidence.json)记录各配置原始字节、阅读程序和被测源码的摘要。隔离的标准库读取器未导入产品或采集客户端代码。只执行工具发现和描述查询，没有启动原生应用或调用工程操作。

可运行 `python -m pytest -q tests/test_migration_discovery_evidence.py` 复查当前配置和历史来源。核对旧版本源码需要完整 Git 历史。
