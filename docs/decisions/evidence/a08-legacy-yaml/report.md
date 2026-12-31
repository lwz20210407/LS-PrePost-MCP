# A08 历史 JSON 模板迁移到 YAML

[离线迁移工具](../../../../tools/migrate_legacy_recipe.py) 接受 `create_native_macro` 生成的第一版 `macro.json`。保留旧文件及同目录的 `assets/`，将输出写到一个新目录。迁移不会启动 LS-PrePost 或执行模板。

```powershell
python -m tools.migrate_legacy_recipe ./old/macro.json --output ./workspace/jobs/converted
python -m pytest -q tests/test_migrate_legacy_recipe.py tests/test_legacy_migration_evidence.py
```

在当前工作区的 `jobs/<新目录>/` 下生成时，使用 `find_recipe` 并传入 `task_id="A08"`、`include_candidates=true` 和 `query` 为迁移报告中的 `recipe_id`。检查返回的 `reference` 是否指向目标文件。在其他目录中可直接使用 `recipe.yaml` 的完整路径。运行前审阅模板、依赖、输出和模型要求，确认输入路径在本机允许范围内，再向 `run_recipe` 提供路径和参数。原 JSON 入口仍然可用。

| 检查项 | 处理方式 |
| --- | --- |
| 参数 | 默认数值与占位符逐一对应。command、cfile、SCL 保留数值替换。Python 改用 `PARAMETERS` 传值，并对默认值、负数和小数做语法树核对。 |
| 边界 | 拒绝重复键、越界路径、残缺的冻结文件、Python 字符串或注释中的占位符、可能改变运算顺序的替换。只处理可信的历史模板，不提供任意代码沙箱。 |
| 依赖 | 不访问记录中的旧机器绝对路径。按文件名、长度和 SHA-256 验证相邻快照。新 YAML 记录相对路径和摘要，在准备实际作业时再次核对暂存字节。旧请求可继续省略依赖摘要。 |
| 发布 | 新目录含模板、必要依赖及 `migration.json`，最后写入 `recipe.yaml`。保留来源摘要、参数、输出和数量合同。候选的版本列表为空，启动方式保留 `unverified`。 |

## 4.13 实机对照

[逐次观测](observations.json) 记录原生文件版本 4.13.0.1、执行树、脚本摘要和六个作业的回读值。[离线断言](../../../../tests/test_legacy_migration_evidence.py) 按原始示例重建模板、参数、程序包摘要、节点和单元连接。证据移除了本机路径、进程号、会话凭据和原始日志。

| 来源 | 方式 | 默认参数及回读 | 覆盖参数及回读 |
| --- | --- | --- | --- |
| [旧 Python 依赖包](../../../../examples/workflows/bundle_scale.py) | 批处理 `c= -nographics` | factor 2 得 10 | factor 4 得 20 |
| 同一生成器 | 4.13 独立桌面的单个受管会话 | factor 2 得 10 | factor 4 得 20 |
| [历史宽度宏](../../../../examples/workflows/legacy_box.py) | 批处理 `c= -nographics` | width 5 得 5 × 3 × 4 | width 7 得 7 × 3 × 4 |

两轮均从历史生成器重新生成两个 JSON，离线迁移并准备默认参数。Python 用例在冻结后、迁移前把来源配置由 5 改为 99。运行时使用八节点单实体的独立输入模型和冻结的三个依赖。按相同参数比较，批处理与会话的程序包摘要和返回文件逐字节一致。原 JSON 记录的来源目录不同，因此两个 Python 候选 ID 不同。两次会话调用前后的模型计数等观测值一致，结束后关闭了自建会话及私有桌面，原配置摘要保持不变。

宽度用例按 [历史文档](../../../archive/2026-10/NATIVE_PROGRAMS.md) 的生成请求恢复，在空模型上执行。逐一核对导出的八个角点和实体连接 `1, 2, 4, 3, 5, 6, 8, 7`。原生导出含创建时间，复验时应按几何和连接判定。六次均核对了准备及执行目录的程序、依赖字节、原生日志片段、产物及数量。Windows 运行时 Python 文件使用 CRLF，迁移模板和本例 cfile 为 LF，摘要计算保留实际字节。

本轮没有执行宽度案例的会话模式、`runc`、其他版本或其他用户脚本。迁移不会自动证明脚本语义、模型可求解性或候选在任意版本上的适用性。
