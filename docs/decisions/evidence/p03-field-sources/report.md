# P03.1 材料和状态方程配方的字段来源

在 `081ffd6a` 上，`find_recipe` 用 `task_id="P03"`、`channel="keyword"` 和 `include_candidates=true` 返回下表 8 个材料或状态方程配方，另有组合配方 `model:johnson-cook-solid-part`。省略候选开关时两种接口都返回空列表。取发现结果中的完整 `reference` 调用 `run_recipe` 可锁定配方来源。9 个配方均为主机关键字编辑，登记级别为 L1 候选。

| 编号 | 对应关键字 | 配方 ID | 必填项 | 参数合计 |
|---|---|---|---:|---:|
| MAT_001 | `*MAT_ELASTIC` | `model:mat-001-elastic` | 3 | 5 |
| MAT_003 | `*MAT_PLASTIC_KINEMATIC` | `model:mat-003-plastic-kinematic` | 4 | 10 |
| MAT_015 | `*MAT_JOHNSON_COOK` | `model:mat-015-johnson-cook` | 11 | 30 |
| MAT_020 | `*MAT_RIGID` | `model:mat-020-rigid` | 3 | 16 |
| MAT_024 | `*MAT_PIECEWISE_LINEAR_PLASTICITY` | `model:mat-024-piecewise-linear-plasticity` | 3 | 28 |
| MAT_098 | `*MAT_SIMPLIFIED_JOHNSON_COOK` | `model:mat-098-simplified-johnson-cook` | 7 | 12 |
| EOS_001 | `*EOS_LINEAR_POLYNOMIAL` | `model:eos-linear-polynomial` | 0 | 9 |
| EOS_004 | `*EOS_GRUNEISEN` | `model:eos-gruneisen` | 3 | 9 |

表中只统计 `params` 内的字段。每次调用还需传入单位制、材料号 `mid` 或状态方程号 `eosid`，可选传入 `title`。字段来源为 `ansys-dyna-core 0.12.1` 的公开定义，关闭本地手册索引。按数字编号和名称分别查询，对照[配方登记表](../../../../src/ls_prepost_mcp/data/model_recipes.json)与接口返回的参数说明。[核查记录](evidence.json)中每个字段依次记录定义卡序号、列范围和类型，卡序号从 0 开始，列号从 1 开始。带 `_TITLE` 的文件先写标题行，再按卡序号写数据行。例如 `*MAT_JOHNSON_COOK` 的 `rateop` 位于第一张数据卡第 71 至 80 列。

## 写入和读回

在修复前的 `cf44648d` 和修复后的 `081ffd6a` 上，分别通过 full 与 compact 的 stdio 接口执行。每个入口发出 2 次发现请求和 25 次编辑请求。18 次成功的输出在两个版本、两个入口之间逐字节相同。

- **8 次全字段写入**以同一原始夹具为输入，各自另存输出。使用 `mm-t-s`，为曲线引用准备 8101、8102、8103 三条曲线。分别读回 119 个参数、8 个编号、8 个标题，逐个核对数值、列位、字段类型和原始文本。探针值仅用于区分字段位置，未经材料标定。
- **9 次连续编辑**沿用[材料绑定流程](../../../../examples/workflows/material_bindings.py)。Part 2 最终关联实体截面 41、材料 31 和状态方程 51，Part 1 保持不变。每一步输出的 SHA-256 均与[早先五版原生记录](../p02-p03-material-routing/native-d74.json)的对应输入相符。独立核对的 14 条卡片记录与两个部件的关联数值一致。旧记录将刚体材料 120 的 `con1`、`con2` 及两条 Grüneisen 方程中的 `c` 保存为 JSON 整数，主机读回为等值浮点数，分别保留两个摘要。
- **1 次公开模型编辑**用 [Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip) 的 4 个源文件，按[输入摘要](../../../../examples/workflows/include_card_edits.py)核对后以 `kg-mm-ms` 添加弹性材料 901，标题为 `Reference elastic`。仅主文件 `mainboltaexpl.k` 的输出副本改变，三个包含文件的字节不变。

## 反例和边界

将 MAT_003 的 `vp`、MAT_015 的 `vp`、`rateop`、`it`、MAT_020 的 `couple`、`cmo` 和 MAT_024 的 `vp` 分别改成 7.125，其余参数保持不变。修复前，7 次调用均因枚举赋值异常退出，作业停在 `created`。修复后，7 次调用均返回 `failed`，指明卡名和字段名，未应用任何编辑，也未生成模型。25 项来源中只有 `cards.py` 改变，全部 9 个引用随之更新。[独立重放](../p02-p03-material-routing/enum-fields.json)还核实了旧引用在创建作业之前被拒绝。

本轮没有启动 LS-PrePost 或求解器。4.10 至 4.14 的历史保存、重开和导出验证只适用于上述连续编辑的同字节样例，不涵盖全字段探针、公开模型新增材料或全部参数组合。原生面板逐项核查与物性校准应单独评价。

使用完整 Git 历史和固定版本的 PyDYNA，可在仓库根目录执行以下离线核查，重新读取字段定义并写入全字段样例。

```text
python -B -m pytest -q tests/test_material_field_sources.py tests/test_material_enum_receipts.py tests/test_material_edit_routes.py
```
