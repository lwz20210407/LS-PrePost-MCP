# G04 从 d3plot 查询节点、单元与零件

为了让宏拾取和查询共用同一套几何解析，已在 [第二次实测](geometry-replay.json) 中用 full 与 compact 重跑 19 个请求和 7 个配套场量查询。52 个新作业逐项核对初始记录的用户编号、连接、坐标、标量、缺失属性和拒绝原因。两轮结果一致。每个配置中 14 条查询仍标为部分返回，5 条拒绝，几何拾取不会补全缺少的材料或截面信息。此组复验只读取磁盘文件。

`query_entities` 以磁盘结果为准。返回用户编号、坐标、连接和可核实的归属，可同时给出指定状态的标量。以下命令使用工作区相对路径，原始文件及其续卷应在同一目录。无需运行 LS-PrePost。

## 调用示例

full 配置下直接调用 `query_entities`。下面读取 [Ansys 公开梁模型](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_beam) 末状态的轴力。此模型仅存有标题序号，故 544 根梁可给出编号、端点和轴力，`part_id`、`material_id` 和 `section_id` 均为空，任务状态为 `partial`。

~~~json
{
  "path": "beam/d3plot",
  "source_kind": "d3plot",
  "selector": {"entity_type": "beam", "predicate": {"kind": "all"}, "validity": "all"},
  "state": 12,
  "quantity": "axial_force",
  "units": "as_stored"
}
~~~

compact 配置下调用 `lspp_run_operation`。下面读取 [UQPy](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles) 状态 40 的活动壳单元变形后坐标，以及存储点 1 的 Y 向正应力。

~~~json
{
  "operation": "query_entities",
  "execution": "direct",
  "arguments": {
    "path": "uqpy/d3plot",
    "source_kind": "d3plot",
    "selector": {
      "entity_type": "shell",
      "predicate": {"kind": "all"},
      "configuration": "deformed",
      "state": 40,
      "validity": "alive"
    },
    "state": 40,
    "quantity": "syy",
    "units": "as_stored",
    "stored_point": 1
  }
}
~~~

## 选择与解释

- 支持节点、实体、壳、厚壳、梁及有可靠编号的零件。按用户编号排序，最多返回 1,000 行。可按编号、零件、框、球、平面及其布尔组合选择，也可选全体或空集。仅有 d3plot 时拒绝依赖关键字的集合、外表面等选择器。零件只能按编号、归属或集合运算选择，空间位置不唯一。
- 默认使用参考坐标。变形选择须在选择器中给出从 1 开始的状态，外层状态如有指定须与之相同。位移始终取当前坐标减参考坐标。梁仅使用 N1、N2，空间筛选取中点。壳单元重复的第四角点按三角形处理。实体和厚壳取存储角点槽位均值。
- `validity` 可按存储标记筛选活动或已删除单元。缺少删除标记时拒绝筛选。返回的已删除样本只表示原始存储值，不能解释为有效承载响应。
- `stored_point` 仅用于实体、壳和厚壳的指定标量，从 1 开始。多存储点壳必须逐点指定，实体未指定时沿用共享读取器的存储点均值。该点号不表示内、外或中面。原生命名层的辨识方法见 [Q03](../q03-automatic-layer/report.md)。
- 只用 `part_ids` 确认零件用户编号。缺失时零件查询或按零件筛选会失败，节点和单元仍可返回其余已核实信息。d3plot 未确认材料、截面用户编号时保留 `partial`，不会读取同目录中的任意模型。数值和单位按原始存储与调用者声明返回。

## 公开文件复验

每种配置各运行下表 14 项，共 28 次 `partial`。两配置内的完整实体行按同一规则序列化后，逐案例散列完全相同。两次运行合计 4,238 行、4,204 个标量，与直接解码相同输入的时刻、坐标、连接、编号及标量一致。另 14 次 `extract_field` 共核对 2,854 个单元标量和有效性标记，最大绝对误差为零。统计含重复配置。两条主机读取路径均使用 LASSO 2.0.4。

| 输入 | 每个配置的选择 | 单次配置返回行数 |
| --- | --- | ---: |
| Ansys 梁 | 全部梁轴力 | 544 |
| [open-lasso 梁](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_beamip) | 变形后端点与轴力 | 1 |
| [Bolt B](../g03-selector-states/report.md) | 70 根梁、球内 2 根梁、零件 20 且 X 大于 74 的节点参考态 17 个和变形态 51 个、7 个零件动能、556 个壳点 2 应力 | 703 |
| UQPy | 75 个壳的存储点 1、2、3 | 225 |
| [50 percent rund](../q02-fringe-display/titles.json) | 16 个实体点 3、16 个壳点 5 | 32 |
| [Ansys Projectile](../q02-fringe-display/titles.json) | 状态 16 下的已删除实体与原始剪应力 | 614 |

每个配置还分别拒绝五种请求。两种将标题序号当作零件编号的请求、未指定多层壳点、点号超界以及超出 1,000 行上限，均没有返回实体数据。厚壳目前仅有构造数组测试。未在此处验证任意新算例、关键字配对、材料物性或原生窗口。

[脱敏记录](observations.json)保留实测源码树、各输入文件族摘要、两配置作业编号和相同的请求及结果摘要。[记录回归](../../../../tests/test_result_entity_receipts.py)检查与现有公开清单的对应关系。[选择器测试](../../../../tests/test_result_entities.py)和[存储点测试](../../../../tests/test_entity_stored_point.py)覆盖边界及读取失败。
