# A08 · 旧生成器默认宽度 2 的原生迁移对照

[538a076 的验收工具](https://github.com/lwz20210407/LS-PrePost-MCP/blob/538a0761870f678ca7866c43b780921e8d1875c5/tools/run_program_acceptance.py)给 `box width` 模板指定默认宽度 2，显式调用时改为 5。依据同一提交的 cfile、创建函数和 Windows JSON 写入方式重建 `macro.json`，保留 `schema_version=1`、`kind=native_macro`、文件末尾无换行以及没有 `dependencies` 的原始格式。这个生成器与[旧手册的默认宽度 5](../a08-legacy-box/report.md)有不同的参数合同。

## 4.13.0.1 的四个原生作业

在干净提交 `28a911eff61df31a071fc56dd2dd4b21bf409e97` 上使用 MCP stdio。通过旧名 `run_native_macro` 选择 JSON，通过 `run_recipe` 选择迁移后的 YAML。每组先旧后新，使用独立桌面、临时配置及各自的 `c= -nographics` 进程。原生程序文件版本为 4.13.0.1。四个作业均在空模型上创建一个实体，各输出一份 `mesh.k`。

| 工具配置 | 宽度参数 | 旧 JSON 作业 | 迁移 YAML 作业 | 实测尺寸 |
| --- | --- | --- | --- | --- |
| full | 省略，取默认值 2 | `3d521e2b9046408fabe97dc137b230d0` | `5323dd84b5244d6198becb8a843668e6` | 2 × 3 × 4 |
| compact | 显式指定 5 | `c8dfeef46bc742739d4f95ed4582c6e9` | `bb70881f1c1b45089aa4c24eed4e8fd9` | 5 × 3 × 4 |

[观测摘要](observations.json)记录生成器的四个 Git 对象、执行树、迁移报告、原生回显与作业清单的摘要，以及全部节点坐标和单元连接。独立核对时逐项检查返回码、完成标记、程序、原生回显、产物和输入源。每项有 8 个节点、1 个单元、1 个状态。实体 1 属于部件 1，连接顺序为 `1, 2, 4, 3, 5, 6, 8, 7`。同一宽度的两份程序字节一致，导出文件只有第 2 行的创建时间不同。用户配置和原始模板保持不变。

## 现有模板的入口

保留旧文件。按[离线转换说明](../a08-legacy-yaml/report.md)使用 `python -m tools.migrate_legacy_recipe <旧目录>/macro.json --output <工作区>/jobs/converted`，查看新目录中的 `migration.json`、`recipe.yaml` 及 `template.cfile`。此次原始字节对应的候选 ID 是 `legacy_cf389b42137808c95d31`，换行或内容不同会改变 ID。

用 `find_recipe` 传入返回的 ID、`task_id="A08"` 和 `include_candidates=true`。核对 `reference` 后，将 YAML 路径传给 `run_recipe` 的 `recipe` 参数。默认尺寸不传 `parameters`。要生成第二组，传入 `{"width": 5}`。输出仍为 `mesh.k`，不得把旧模板直接替换为输出 `box.k` 的内置配方。旧 JSON 也可继续按授权路径执行。

## 验收边界

- [历史检索](../a08-legacy-generators/report.md)定位到两种项目生成器。本页核对无依赖的 cfile。另一种带冻结依赖的 Python 模板有[旧入口与 JSON 路径的四版对照](../a08-bundle-live/report.md)，迁移后的 YAML 有 [4.13 批处理和受管会话对照](../a08-legacy-yaml/report.md)。
- 按 [ADR 0007](../../0007-recipes.md)，`create_native_macro` 和 `run_native_macro` 保留兼容入口至 v0.6，旧调用仍返回原清单。迁移工具不执行原生程序，`migration.native_status` 保持 `unverified`。本次验证仅适用于实测输入和启动方式。候选不会自动成为内置已验收配方，也不计入[30 个 L2 用例](../a08-413/report.md)。
- 这次未验证宽度模板的会话、`runc=`、其他版本或外部任意用户脚本。安装目录中的 `kwtemplate` 和 `kwfilter` 属于[单独的安装资产接口](../a08-installed/report.md)。未启动求解器。

运行 `python -m pytest -q tests/test_legacy_width_evidence.py tests/test_legacy_recipe_history.py tests/test_legacy_migration_evidence.py` 可离线核对[旧 JSON 字节、转换及原生几何回执](../../../../tests/test_legacy_width_evidence.py)、两种工具配置的兼容别名和此前的 YAML 模板记录。
