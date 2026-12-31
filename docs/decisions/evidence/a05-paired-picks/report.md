# 从结果文件中的壳选区准备原生宏

工程师可以在 Bolt B 的结果模型中拾取 200000 号壳，用关键词模型中的壳集合限定选择范围。结果坐标、节点顺序和部件编号仍取自 d3plot。关键词文件只提供集合成员，查询仍保留材料与截面未确认的警告。

1. 从 [Bolt B 公开算例](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) 取四个关键词文件和 103 个结果文件，按[来源清单](../g03-feature-angle-states/observations.json)核对摘要。在 `mainboltbexpl.k` 副本的 `*END` 前添加以下普通壳集合，保留三个 INCLUDE 文件的原始内容。

```text
*SET_SHELL_LIST
702
200000,200002
```

2. 调用 `query_entities`，将 `path` 设为 d3plot 主文件，`source_kind` 设为 `d3plot`，`keyword_model` 指向这份关键词副本。将下列对象作为 `selector`。

```json
{
  "entity_type": "shell",
  "predicate": {
    "kind": "boolean",
    "operator": "intersection",
    "operands": [
      {"kind": "sets", "set_type": "shell", "ids": [702]},
      {"kind": "ids", "ids": [200000]}
    ]
  }
}
```

3. 检查唯一命中壳 200000，查询状态为 `partial`，`paired_reference_mesh` 已通过。将该作业的 `job_id` 传给 `prepare_native_program` 的 `macro_pick_jobs.E1`。语言选择 `macro`，下面是 `code` 的内容。

```text
*macro begin select
genselect clear
genselect target shell
genselect shell add shell &E1(e)
*macro end
```

4. 审核 `rendered_source` 中的 `genselect shell add shell 200000`，核对 `macro_pick_binding` 内的结果文件族和四个关键词输入摘要。若更改集合或任一输入文件，应重新查询并重新准备。

## 实测范围

[本次记录](observations.json)复用了[既有五组壳选择](../g03-feature-angle-edit-endpoints/observations.json)，覆盖 Bolt B、[PILLARS](https://github.com/jascott4427/PILLARS-LSDyna/tree/d1533914f3fe10b3427059f73665adc4996a201c/pillars_v2_airbag_open/keyfiles/100/30) 与 [HAT](https://github.com/Renumics/mesh2vec/tree/4b4b95ea465ea33a853728947fb34d374f5181e9/data/hat) 三套公开结果。HAT 的两个结果文件在本地按清单改名为 `d3plot` 和 `d3plot01`，文件内容不变。三者的 107 个结果文件逐一核验后，在 full、compact 两种 MCP 接口分别重放这五个参考态拾取，并增加一次上述伴随关键词选区。两端在六组拾取中得到相同的用户编号、节点、参考坐标和编译命令。Bolt B 的集合选取与直接按编号选取均得到部件 20 的壳 200000，四个节点依次为 200004、200002、200003 和 200006。

修订前，两种接口在解析集合后都拒绝了已通过网格核验的查询作业。[定向测试](../../../../tests/test_paired_macro_pick_jobs.py)保留了相同接口调用及篡改集合摘要、移除 INCLUDE、改写坐标等反例。本轮到 `prepared` 状态为止。未执行宏、未运行求解器，也未重做变形选区和模型编辑。已有原生结果仍按各自版本和原始来源引用。
