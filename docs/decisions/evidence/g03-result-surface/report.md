# G03 在 d3plot 上直接按外表面和几何条件选择

对有已确认部件用户 ID 的 d3plot 调用 `query_entities`。下面的请求从第 102 个存储状态中选取部件 10 的实体外表面且 Z 大于 24.99 的节点。坐标和阈值使用文件单位。

~~~json
{
  "path": "<Bolt_B_Explicit/d3plot>",
  "source_kind": "d3plot",
  "selector": {
    "entity_type": "node",
    "configuration": "deformed",
    "state": 102,
    "predicate": {
      "kind": "boolean",
      "operator": "intersection",
      "operands": [
        {"kind": "surface", "part_ids": [10]},
        {"kind": "plane", "origin": [0, 0, 24.99], "normal": [0, 0, 1], "tolerance": 0, "side": "positive"}
      ]
    }
  }
}
~~~

省略 `configuration` 与 `state` 可按参考坐标选择。同一外表面谓词按所列部件的并集重新计面，共享面不计入该并集外表面。选择单个部件时，与其他部件的界面可重新成为外表面。每个三角面按三个真实角点配对。实体拓扑采用全部存储连接，未因变形改变连接，未根据删除状态推断新暴露的面。该节点谓词拒绝未知部件、未经确认的部件编号和无种子特征角。

## 配对和时程

运行[配对示例](../../../../examples/workflows/selector_states.py)复核相同网格。输入必须含匹配的关键词树和完整结果续卷。每次运行生成新的工作目录。

~~~text
python -m examples.workflows.selector_states --model "<Bolt_B_Explicit/mainboltbexpl.k>" --d3plot "<Bolt_B_Explicit/d3plot>" --selector-file docs/decisions/evidence/g03-selector-states/surface.json --state 102 --profile compact --axis z --output "<new-dir>"
~~~

参考与变形查询均将原始几何谓词传给 MCP，在二进制网格上直接求值。唯一例外是节点集。d3plot 缺少关键词集合注册表，完成网格匹配后，示例把集合替换为该模型给出的成员 ID。独立的关键词几何视图再次复算两种构形，并按用户编号比对每个坐标。变形态为空时仍发起查询校验空选区，跳过时程提取。

| [公开来源和输入散列](../g03-selector-states/report.md) | 谓词 | 状态 | 参考 → 变形 | 每个配置的时程采样点 |
| --- | --- | ---: | --- | ---: |
| Bolt B | 实体外表面与 Z 半空间 | 102 | 87 → 81 | 8262 |
| Bolt B | 实体外表面与[窄盒](box.json) | 102 | 1 → 0 | 0 |
| Bolt B | 节点集 20 | 102 | 17 → 17 | 1734 |
| Bolt B | 部件 20 与 X 半空间 | 102 | 17 → 51 | 5202 |
| Bolt B | 同一谓词的中间状态 | 51 | 17 → 17 | 1734 |
| Bolt B | 两个显式 ID | 102 | 2 → 2 | 204 |
| PILLARS | 部件 8 与 X 半空间 | 1 | 9 → 9 | 9 |
| HAT | 部件 2 与球 | 3 | 49 → 21 | 63 |

[实测记录](observations.json)对应源树 `5423e1bcb0a65f936ce89e823dd099b25649ede7`。8 组均经过 full 和 compact 的真实 stdio 调用，合计 48 次识别和 14 次时程提取。识别作业保留不完整材料与连接信息的 partial 状态。Q05 共 396 条曲线、34,416 个采样点，逐点对照存储坐标与参考坐标的差，双配置输出 CSV 一致。历史 10 次配对的结果族、选区计数、采样点和 CSV 摘要均匹配。窄盒中的 100284 离开选区，两次均未发起时程作业。两对不相符的模型均被拒绝。

## 共享查询回归

[G04 复测](geometry-replay.json)对应源树 `b19d6a174a5bcec960a3558cdf66d4428c2e85cd`。对[历史六组结果族](../g04-result-selectors/report.md)的 19 个场景逐项比对。两种配置共 38 个识别作业和 14 个 Q03 作业，4,238 行、4,204 个标量及 2,854 个场值对照与原始记录一致。每个配置中 14 个查询保留 partial，5 个不安全请求按预期拒绝。前两轮原始证明和本轮作业 ID 均保留。

本组验证均为主机只读调用，未启动原生软件或求解器，未操作 GUI 显隐。没有据此确认特征角传播、删除面、任意模型配对、材料信息或完整功能验收。
