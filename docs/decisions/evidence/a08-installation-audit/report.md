# A08 安装配方清单与关键词筛选核对

工程用途是查出当前安装目录能提供哪些配方，哪些过滤器能匹配给定输入文件中的关键字块，并获取绑定实际文件内容的 `installed:…@sha256` 引用。

```powershell
python -B -m examples.workflows.installation_audit --template-root "$install\templates" --model constrained.shell_solid.dome.k --profile compact --output inventory-run
```

从项目根目录运行，指定已授权的本机安装模板根目录和新的输出目录。省略 `--model` 只核对清单与参数。支持 `full` 和 `compact`。结果为 `inventory.json`，记录资产 ID、内容摘要、支持状态、可用引用、参数数或命中数。按命中数降序排列，模型仅在原位置读取。可用旧入口 `list_installation_assets` 根据 ID 查看本地名称与位置。

1. 通过 stdio MCP 调用 `list_installation_assets` 获取完整目录并与 `find_recipe(query="installed", task_id="A08", include_candidates=True, limit=50)` 对照。若未列全，按 filter、template 分别补查。仍不完整、重复或来源不符会拒绝出具报告。没有支持路径时记为 empty。
2. 逐项核对候选的来源、文件 SHA-256、旧模板描述与新参数约束。逐一调用旧 `apply_keyword_filter`，只保留命中的数量和序列摘要。最后重新检查目录和模型身份。过滤器按输入文件本身匹配，不展开 INCLUDE，也不改变模型。
3. 清单中的 unsupported 只计入未支持项。零个未支持项不说明所有安装功能可运行。安装项仍为离线候选，无原生验证版本或 L2 用例。本次未运行 `instantiate_installed_template` 或 `run_recipe`，未生成厂商模板副本，未启动 LS-PrePost。

## 本机复核

两种 MCP 配置返回的精简记录逐项相同。4.13 安装目录发现 7 个模板、41 个过滤器，均为 offline_adapter，50 个模板参数的名称、类型、默认值、说明和表达式与旧入口一致。4.10.11、4.11 与 4.12 所检查的 templates 目录未发现符合 kwtemplate 和 kwfilter 布局的条目，无法据此判断其他目录或其他安装包。

| 4.13 安装目录与公开输入 | 命中的过滤器 | 各过滤器命中数之和 |
| --- | ---: | ---: |
| [Shell2Solid](https://lsdyna.synopsys.com/shell2solid/) | 10 | 41 |
| [Anisotropic](https://lsdyna.synopsys.com/anisotropic-d100/) | 12 | 65 |
| [Spotweld III](https://lsdyna.synopsys.com/spotweld-iii/) | 12 | 39 |

同一个块可命中多个过滤器，其合计不能解释为不同块的数量。六组对照的输入身份和结果摘要见 [observations.json](observations.json)。文件中不含安装路径、厂商文本、筛选规则或模型正文。

```powershell
python -B -m pytest -q tests/test_installation_audit.py
```

此处验证安装资产适配。旧用户 JSON 宏是独立兼容入口，[ADR 0007](../../0007-recipes.md) 约定保留原文件与旧工具名。
