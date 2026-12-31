# I08 壳单元特征角选择与数据库说明的 MCP 发现复验

从 Git 提交 `8efc07c5290709cfabffbe11b0b29e7fccf75ac0` 导出源码。校验全部 2,680 个对象，其中 2,610 个仅转换了换行。采集前、采集后及独立复核时的 1,143 份源码、夹具和依赖清单摘要一致。见[观测记录](evidence.json)与[前次记录](../i08-velocity-sweep/report.md)。

三个独立 MCP stdio 进程分别使用默认、full 和 compact 配置。默认与 full 返回完全一致的 167 个工具。compact 保留 3 个入口，按 50、50、50、17 四页返回全部操作。按工具名和操作 ID 分别取回 334 份描述。独立标准库解释器核对完整请求结构和迁移元数据，未导入项目或客户端。142 个兼容名仍保留至 v0.6。对照上次记录，操作顺序、顶层字段、必填顺序及额外字段拒绝策略均相同。

## 两处差异

| 操作 | full 与 compact 观测 | 对调用方的影响 |
| --- | --- | --- |
| `query_entities` | 在 `Selector.predicate` 和布尔组合的 `operands.items` 增加 `feature_angle` 分支 | 需显式给出零件编号、起始壳单元编号和 0 到 180 度的夹角阈值。顶层仍要求 `path` 和 `selector` |
| `extract_database` | 说明中增加 R6.1.0 ASCII NODFOR、RBDOUT 的支持范围 | 两类文本均不支持 `native_check`，输入结构未变化 |

顶层参数摘要相同，包含嵌套定义的完整请求摘要发生变化。本次保留一个接口反例。两种配置给数组 `part_ids` 和 `seed_shell_ids` 标注了 `minLength`，后者还标注了 `maxLength`。这些关键字约束字符串。仅依据这份 JSON Schema 做预检的客户端可能接受空列表或超过 20,000 个起始壳单元，服务端校验仍会拒绝。旧记录按实际回执保留。

## 复核范围

完整环境通过 31 项，其中 6 项走真实 stdio。最小环境取前三份测试并加 `-k "not stdio"`，通过 18 项，未选 2 项。两套检查有重合。第三个命令核对已归档记录与源码。此次为 L1 发现复验，未启动 LS-PrePost 或求解器，未验证原生兼容性。

```powershell
python -m pytest -q tests/test_migration_discovery_metadata.py tests/test_operation_registry.py tests/test_compact_server.py tests/test_knowledge_diagnostics.py
python -m pytest -q tests/test_migration_discovery_metadata.py tests/test_operation_registry.py tests/test_compact_server.py -k "not stdio"
python -m pytest -q tests/test_migration_discovery_evidence.py
```
