# A08 历史模板的三个调用入口

在干净提交 `9eb73cf856ccc0a8441763a24fc0b84b3db5443e` 上，先取回三份实测过的原始 JSON，按[迁移说明](../a08-legacy-yaml/report.md)生成 YAML，再经 full 和 compact 两种 MCP stdio 配置分别调用 `run_native_macro(JSON)`、`run_recipe(JSON)` 和 `run_recipe(YAML)`。两种配置都查到 `create_native_macro` 与 `run_native_macro` 的兼容标记。两项接口的保留期见 [ADR 0007](../../0007-recipes.md)。

| 来源 | 迁移后 ID | 省略参数时 | 显式参数 | 对应的旧原生结果 |
| --- | --- | --- | --- | --- |
| [验收工具的宽度模板](../a08-legacy-width/report.md) | `legacy_cf389b42137808c95d31` | `width=2` | `width=5` | 4.13.0.1 写出两个 `mesh.k`，尺寸分别为 2 × 3 × 4 和 5 × 3 × 4 |
| [手册宽度模板](../a08-legacy-yaml/report.md) | `legacy_65348a5d3178454dcac4` | `width=5` | `width=7` | 4.13.0.1 写出两个 `mesh.k`，尺寸分别为 5 × 3 × 4 和 7 × 3 × 4 |
| [Python 冻结依赖包](../a08-bundle-live/report.md) | `legacy_0768781fcedf165b7e91` | `factor=2` | `factor=4` | 旧 JSON 与[迁入的 YAML](../a08-legacy-yaml/report.md)分别得到 10 和 20 |

## 本次实际检查

1. 将表中三份 JSON 原件逐字节复制到独立工作区。迁移得到的 YAML、模板和迁移摘要均与旧实测档案一致。默认搜索隐藏候选。开启 `include_candidates` 后，以原 ID、任务和通道查询，使用命中行的 `reference` 进行下一步调用。
2. 每份模板分别使用默认值和表中的覆盖值。每项请求都在批处理执行入口停止，读取已落盘的程序、输出与计数合同、依赖和参数。共 36 个独立准备作业。两条 JSON 路径生成相同程序。宽度模板的 YAML 路径也逐字节相同。Python 迁移把数值替换改成 `PARAMETERS`，按每个入口自己的原生记录核对程序和包含参数的执行摘要。
3. 额外传入未声明参数共 18 次，全部被拒绝。把两个工作副本内的冻结配置中数值 5 改为同长度的 6，共 6 次请求均被拒绝，未产生新准备作业。先前准备的 12 份 Python 程序包仍保留原值 5。

[作业摘要](observations.json)对应 87 次工具调用，包含 24 次检索、3 次 compact 操作说明和上述 60 次准备请求。另用独立的标准库程序逐项核对 186 份本地文件，重算每个作业的程序摘要和执行摘要。干净源码快照覆盖 1,197 份文件，[回归测试](../../../../tests/test_legacy_route_evidence.py)另核对两个客户端示例的 Git 对象。

## 范围

本轮只验证 MCP 主机的迁移、发现和准备，原生执行次数为零。表中尺寸和数值来自所链接的既有实测。迁移的候选仍为 `unverified`，没有增加已通过 L2 的配方数量。外部用户自编模板需按各自的输入和合同核验。原始文件内容、换行或依赖路径不同会改变来源摘要与迁移 ID，请使用自己迁移时生成的 `migration.json` 中的 ID。

可在项目目录运行 `python -B -m pytest -q tests/test_legacy_route_evidence.py tests/test_legacy_width_evidence.py tests/test_legacy_migration_evidence.py tests/test_legacy_recipe_history.py`，离线复核两种 JSON 格式、历史入口和当前准备行为。
