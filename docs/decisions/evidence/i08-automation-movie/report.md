# I08 录制、扫描和动画的 MCP 发现验证

[原始统计与摘要](evidence.json)对应提交 `82a17e5e5614b0d562a32cee0574d9772ae04c2a`。从 Git 导出独立目录，按 blob 核对全部 2,000 个文件，其中 1,993 个文件仅有检出时的换行转换。按回归工具的范围另为 970 份源码、夹具和依赖清单记录实际字节摘要。采集前、采集后和独立复核时的身份一致。

| 检查 | 读回 |
| --- | --- |
| 默认和显式 full | 各 167 项，完整响应相同 |
| compact | 三个入口，分四页读到 50、50、50、17 项。按名称和操作 ID 分别取到 167 份描述 |
| 旧接口 | [前一批 164 项](../i08-render-fringe/report.md)的注册行和工作流别名原样保留。142 个兼容名的保留期仍到 v0.6 |
| 新接口 | `record_to_recipe`、`run_sweep`、`export_movie` 各有独立操作 ID。11 个兼容名的原迁移目标现已注册 |
| 参数 | 全部 167 项的参数定义和必填顺序相同。compact 直接调用均拒绝额外字段。此提交的 full 仅三个新入口及 `render_fringe` 声明拒绝额外字段 |

采集客户端启动三个独立 stdio 服务，只发出目录、查找及描述请求，三个发现工作区都未生成作业。用独立的标准库解释器 `-I -B -S` 读取响应，逐项核对操作 ID、迁移目标、保留期、兼容名及目标注册状态。未调用 LS-PrePost、GUI 或求解器。迁移登记只用于发现接口，具体调用仍需按各自合同及原生证据验证。

可用以下命令复核注册和历史记录。采集时前四份套件共 31 项通过，含 6 项 stdio。最小环境只取前 3 份套件并加 `-k 'not stdio'`，18 项通过，2 项未选。两组结果有重叠。

```powershell
python -m pytest -q tests/test_migration_discovery_metadata.py tests/test_operation_registry.py tests/test_compact_server.py tests/test_knowledge_diagnostics.py
python -m pytest -q tests/test_migration_discovery_evidence.py
```
