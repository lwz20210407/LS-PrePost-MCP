# I08 录制回放与配方审阅的 MCP 发现验证

[本次记录](evidence.json)对应提交 `96193f8e751803798e18cda395880a4608af084b`。逐项核对 Git 导出的 2,217 个文件，其中 2,208 个文件仅发生换行转换。另按回归工具的范围核对 1,049 份源码、夹具与依赖清单。采集前后及独立复核时的摘要一致。

三个 stdio 进程分别使用默认设置、显式 full 和 compact。两个 full 的完整响应相同，均列出 167 项工具。compact 保留三个入口，分四页列出 50、50、50、17 项。按名称和操作 ID 各读回 167 份描述。在独立标准库解释器中复核每一项的请求参数、嵌套类型、必填顺序与迁移元数据。

与[上一批 167 项操作](../i08-automation-movie/report.md)相比，注册顺序、工作流别名、操作 ID 和必填字段不变。142 个兼容名的保留期仍到 v0.6。四个请求的参数定义有变化。

| 操作 | 读回的变化 |
| --- | --- |
| `record_to_recipe` | 可选 `file_type` 接受 keyword 和 d3plot。省略时仍使用 keyword |
| `run_recipe` | 可选 `review_sha256` 接受 64 位小写十六进制摘要。full 也明确拒绝额外字段 |
| `run_script` | 每项脚本依赖可声明 `sha256`，保留原有的必填路径和名称 |
| `render_fringe` | 新增 `disp_x`、`disp_y`、`velo_x` 和 `velo_y`，保留原有场量的相对顺序 |

三个发现工作区均未产生作业。本记录只覆盖接口实际声明和发现行为，保留 L1。未启动 LS-PrePost、GUI 或求解器。操作登记不能证明调用结果等价或原生支持。

以下第一行对应同源测试，31 项通过，其中 6 项使用 stdio。最小环境取前三份套件并加 `-k "not stdio"`，18 项通过，2 项未选。两组有重叠。第二行复核新旧证据的来源及绑定。

```powershell
python -m pytest -q tests/test_migration_discovery_metadata.py tests/test_operation_registry.py tests/test_compact_server.py tests/test_knowledge_diagnostics.py
python -m pytest -q tests/test_migration_discovery_evidence.py
```
