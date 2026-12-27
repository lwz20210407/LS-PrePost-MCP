# 五类接触的配方调用与原生输入对照

在 `30f363f0` 的配方代码上，full 和 compact 分别通过 stdio 调用 `find_recipe(task_id="P06", channel="keyword", include_candidates=true)`。每种入口检查五个固定版本的配方引用，再用 `run_recipe` 依次生成五份独立模型。输入模型、预备集合和原有接触定义沿用[创建记录](evidence.json)。各输出均通过引用检查，原始文件和预备模型的字节保持不变。

| 配方 | 接触编号 | A 面 | B 面 |
|---|---:|---|---|
| automatic_single_surface | 712 | 部件集 91 | 无 |
| tied_surface_to_surface_offset | 729 | 面集 72 | 部件集 83 |
| automatic_surface_to_surface | 706 | 部件集 71 | 面集 84 |
| eroding_surface_to_surface | 719 | 面集 72 | 部件 21 |
| automatic_nodes_to_surface | 733 | 节点集 31 | 面集 84 |

旧配方在两种入口都拒绝侵蚀接触的合法参数 `erosop=1`。现在侵蚀接触可指定 ISYM、EROSOP 和 IADJ，三个开关只接受整数 0 或 1。普通滑动接触仍拒绝这些参数。复现命令为 `pytest tests/test_contact_recipe_reopen_inputs.py`，须安装 PyDYNA。[测试代码](../../../../tests/test_contact_recipe_reopen_inputs.py)逐项检查十个配方结果、保存文件与原生输入的 SHA-256。

十份输出与[五个版本的 25 次原生导出记录](reopen.md)中相应的输入文件逐字节一致。本轮只执行主机配方。原生版本核实限制见原记录。配方仍标为候选，原生打开和导出只验证模型可读性与卡片内容，未评价求解器行为。
