# G03.4 用同一球形选区建集、移动节点和绑定原生宏

使用 DYNAmore 的 [Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip)。从 `mainboltaexpl.k` 按顺序展开 `includes.k`、`bolted_connection_a.k` 和 `control_explicit.k`，保留主文件的参数及表达式。去掉嵌入文件的 KEYWORD、END 和已展开的 INCLUDE 指令。没有重新编号或改变网格。原始四文件、展开件和各次作业的摘要见[实测记录](observations.json)。

## 复现

在 full 和 compact 中，分别用同一个展开件作为三个操作的输入。以下为原始选择参数，位于参考构型。建集和移动各写一份副本，宏使用原件。

```json
{
  "entity_type": "node",
  "configuration": "reference",
  "validity": "all",
  "state": null,
  "predicate": {"kind": "sphere", "center": [4.369087, 0, -7.277787], "radius": 0.01}
}
```

| 工具 | 请求 | 独立复核 |
|---|---|---|
| P04 `create_entities` | 将上面的选择器直接放入 `create_set`，建立节点集 90011 | 从写出的 LIST 读取成员，只有节点 200004。去除该卡后其余行逐字节相同 |
| P08 `mesh_ops` | 将同一选择器放入 `transform_nodes`，沿 X 方向移动 0.0001 | 逐行核对 1,946 个节点。仅 200004 的 X 改变，另外 1,945 个节点不动 |
| A05 `query_entities` → `prepare_native_program` → `execute_native_program` | 由[拾取工作流](../../../../examples/workflows/macro_pick.py)把查询作业号绑定到 N1 | LS-PrePost 4.13 两次原生执行均正常退出，selection.txt 各读到一个编号 200004 |

三种操作都没有把球形条件手工改写为 ID 列表。独立复核使用固定列原坐标计算欧氏距离，检查原件、两个修改副本、原生暂存输入、选择回执和配置摘要。宏导出的是整个模型，节点号由单独的拾取回执确认。建集和位移走关键词引擎，两个入口的输出文件摘要分别相同。未启动求解器。

## 保留的反例和范围

第一次直接打开 `bolted_connection_a.k` 时，查询虽找到同一节点，但缺少父文件中的 `tLoad` 定义，返回 partial。拾取工作流在准备宏之前拒绝，保留原始查询摘要和作业号。

[Q03、Q05 的实测](../g03-direct-results/report.md)单独验证变形构型的壳选区可直接用于提取场量和时程。这里的宏只绑定参考构型的一个节点，两个编辑操作重新解析同一选择器。五个工具各自的输入契约仍然适用。