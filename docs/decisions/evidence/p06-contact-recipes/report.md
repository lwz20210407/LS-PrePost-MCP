# P06 两类单接触的原生初始穿透检查

用 `find_recipe(task_id="P06")` 查询两个已测配方，再把选中的引用传给 `run_recipe`。下列参数对应复现所用的模型。接触卡及目标必须已存在，编号必须与卡片方向相符。

~~~json
{"recipe":"contact_check_parts","model":"<model.k>","parameters":{"slave_part":42,"master_part":21},"launch_mode":"c"}
~~~

~~~json
{"recipe":"contact_check_nodes","model":"<model.k>","parameters":{"node_set":31,"master_part":21},"launch_mode":"c"}
~~~

服务先验证单文件实体模型、卡片、接触对象、节点及主机几何覆盖，再在独立目录执行 LS-PrePost 的 Contact Check。只有日志明确报告正数时才另起作业导出节点向量，并核对两次计数和峰值。读取 `data.contact_check` 的 `native_count`、`max_depth`、`nodes`、`host` 和 `comparison_a_to_b`。超过 100 个节点时内联只显示前 100 个，完整向量保存在已核验的 `nodal-penetrations.txt`。初始穿透意味着 `check_status=failed`，成功执行检查仍保留完整结果。未确认原生日志或向量时拒绝出具有效报告。所有长度沿用模型单位。

## 原生对照

[复现用例](../../../../tests/test_contact_check_recipe.py)从[自建小模型](../../../../examples/workflows/fixture_roundtrip.py)开始，77 节点、24 实体。通过实际 stdio 的 `mesh_ops` 重编号，`create_entities` 添加接触和必要节点集，保留初始间隙为 1 的副本，再通过 `mesh_ops` 将部件 42 沿 Z 移动 −1.4。检查前后模型字节不变。

| 接触 | MCP 配置 | 原间隙节点数 | 重叠 A 侧 | 重叠 B 侧 | 峰值 |
| --- | --- | ---: | --- | --- | ---: |
| AUTOMATIC_SURFACE_TO_SURFACE | full | 0 | 101–109 | 38 | 0.399997 |
| AUTOMATIC_NODES_TO_SURFACE | compact | 0 | 101–109 | 无 | 0.399997 |

五个文件版本 4.10.0.1、4.11.0.1、4.12.0.1、4.13.0.1、4.14.0.1 的上述结果一致，每种接触的五份向量报告逐字节相同。A 侧向量朝 −Z，反向节点 38 朝 +Z。与构造值 0.4 的绝对误差均在 1.1e−5 内。主机几何候选仅计算 A 到 B，9 个节点逐项一致。反向节点独立保留。

通过 `python -m pytest tests/test_contact_check_recipe.py -m native --run-native --native-strict --native-executable "<LS-PrePost.exe>" --native-output "<new-dir>"` 每版独立串行复现。每版 2 个建模流程、4 次检查、6 个原生作业。合计 30 个原生作业均通过独立 Windows Job 隔离，以 `c -nographics` 启动。归档见 [recipes.json](recipes.json)。实际集成源树为 `d154ddb3187377f4a8ab5763c1ff3b9d3c3dd41a`，基线 HEAD 为 `82a17e5e5614b0d562a32cee0574d9772ae04c2a`，存在未提交改动。归档记录了当次源快照、补丁和关键文件散列。通过复核后才更新配方的版本清单。

4.10 和 4.11 的字符串文件版本与固定字段 4.9.0.1 有冲突，保留原值和 `runtime_verified=false`。未确认运行时版本，未验证 RUNC。仅覆盖上述两种单接触、显式节点集与独立实体部件、已登记的默认几何选项。结论不延伸至任意多接触、壳厚、侵蚀、绑定、分段集、自动修复或求解器验证。
