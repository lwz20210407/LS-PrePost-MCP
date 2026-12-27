# P03 材料引用与保存重开复测

在干净提交 `648be4db083f78f8b7304190093100e4593787ae` 上使用 [material_bindings.py](../../../../examples/workflows/material_bindings.py)，按示例声明的 mm、t、s 单位，完成六个材料、两个状态方程和一个部件装配配方的顺序操作。对照[上一轮回执](../p03-recipe-discovery-replay/report.md)，校验参数的 `automation/recipes.py` 文件发生变化，九个配方的引用均失效。

[主机独立复核](host-review.json)检查了 157 份原件，逐条重建配方来源和参数摘要。full 和 compact 各提交九个旧引用，18 次均明确拒绝，原件不变且未创建作业。两个入口通过 `find_recipe` 取回新引用，并通过 `run_recipe` 逐步写出模型。九步输出对应的关键词文件与历史模型逐字节相同。compact 通过 `lspp_run_operation` 直接调度。[主机回执](../p02-p03-material-routing/report.md)另核实具体编辑路径和作业清单。

## 逐版独立读取和导出

| LS-PrePost | 文件版本 | MCP 入口 | 原生进程 |
| --- | --- | --- | ---: |
| 4.13 | 4.13.0.1 | full | 3 |
| 4.14 | 4.14.0.1 | compact | 3 |
| 4.10.11 | 4.10.0.1 | full | 3 |
| 4.11 | 4.11.0.1 | compact | 3 |
| 4.12 | 4.12.0.1 | full | 3 |

[本轮清单](evidence.json)逐版记录 9 个编辑作业、1 个保存作业、保存前后各 1 次 `inspect_model` 以及 1 次 `export_keyword`。两种主机入口的 18 个作业与五版各 13 个作业共 83 个独立标识。15 个原生进程的引擎记录保持 `unverified`。独立比对节点坐标、单元连接、材料字段、部件关联和本版历史导出记录。

每版读回 77 个节点、24 个实体单元。按 PID、SECID、MID、EOSID 排列的两条关联为 `[1,1,1,0]` 与 `[2,41,31,51]`。4.13、4.14 在同一个实体截面关键字下导出两条记录，4.10.11、4.11、4.12 则分两处。4.10.11 导出的部件关键字先于节点关键字。上述差异按各版独立核实，不影响材料和部件关联。

在具备完整 Git 历史的目录，用 `python -m pytest -q tests/test_material_host_routes.py tests/test_parameter_binding_replay.py` 复查。此次未复测 Part Data 面板，未运行求解器，未验证材料的物理响应。
