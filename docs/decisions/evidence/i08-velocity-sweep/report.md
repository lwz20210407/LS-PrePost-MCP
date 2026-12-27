# I08 批量改参、接触检查和结果清单的 MCP 发现复验

本轮从 Git 提交 `28a911eff61df31a071fc56dd2dd4b21bf409e97` 单独导出源码。逐个核对 2,593 个对象，其中 2,523 个文件仅转换了换行。按项目回归范围核对 1,122 份源码、夹具和依赖清单。采集前后和独立复核时的摘要一致，详见[观测记录](evidence.json)。

三个独立 MCP stdio 进程分别使用默认、full 和 compact 配置。默认与 full 的 `list_tools` 返回内容相同，均有 167 项工具。compact 保留 3 个入口，按 50、50、50、17 四页返回所有操作。按工具名及操作 ID 分别取回完整描述，共 334 份。另用不导入项目、MCP 客户端或第三方库的标准库解释器校验完整参数表、嵌套类型、必填顺序、来源摘要及迁移元数据。

## 与前次记录的差异

相比[录制与审阅的发现记录](../i08-recorded-fringe/report.md)，注册顺序、必填字段、兼容名、迁移目标、默认入口和额外字段拒绝策略均保持不变。142 个兼容名保留至 v0.6。只有三个操作的请求定义有变化。

| 操作 | 变化 | 原有调用 |
| --- | --- | --- |
| `run_sweep` | `recipe` 新增 `part_velocity_z`，可按模型单位指定零件的 Z 向初速度 | 省略时仍为 `node_distance` |
| `check_model` | 新增布尔参数 `native_contact` | 默认关闭 |
| `result_info` | 新增 `native_scope`，可选 `time` 或 `inventory` | 默认为 `time` |

上述三项及 `check_energy`、`extract_field`、`set_view` 的说明文字有变化。三个发现工作区均无执行作业。复验范围为 L1 接口发现，不证明后端执行等价性或安装版本的原生支持，也未启动 LS-PrePost 或求解器。

## 复核

前四份测试在完整环境通过 31 项，其中 6 项走真实 stdio。最小环境取前三份并加 `-k "not stdio"`，通过 18 项，未选 2 项。两套结果相互重叠。最后一行复核本次及历史记录的 Git 对象、来源与请求差异。

```powershell
python -m pytest -q tests/test_migration_discovery_metadata.py tests/test_operation_registry.py tests/test_compact_server.py tests/test_knowledge_diagnostics.py
python -m pytest -q tests/test_migration_discovery_evidence.py
```
