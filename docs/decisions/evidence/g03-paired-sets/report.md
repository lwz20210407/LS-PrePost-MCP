# G03 在结果文件上直接使用关键字集合

[公开的 Bolt B Explicit](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) 有一份主 K 文件、三份引用文件和 103 个 d3plot 系列成员。本次逐个比对 [I01 每个文件的摘要](../i01-result-family/evidence.json) 与 [此前公开来源核对记录](../g03-selector-states/source-check.json)，在隔离副本内运行 full 和 compact 两个实际 stdio MCP 服务。未启动原生程序或求解器。

## 用法

以下是 `query_entities` 的一组参数。使用时把两个文件名替换为各自的实际允许路径。在 compact 服务中将同一参数对象交给 `lspp_run_operation`，指定 `operation="query_entities"` 和 `execution="direct"`。

```json
{
  "path": "d3plot",
  "source_kind": "d3plot",
  "keyword_model": "mainboltbexpl.k",
  "selector": {
    "entity_type": "node",
    "configuration": "deformed",
    "state": 102,
    "predicate": {
      "kind": "boolean",
      "operator": "intersection",
      "operands": [
        {"kind": "sets", "set_type": "node", "ids": [20]},
        {"kind": "plane", "origin": [77.5, 0, 0], "normal": [1, 0, 0], "side": "positive", "tolerance": 0}
      ]
    }
  }
}
```

去掉 `configuration` 和 `state` 即查询参考几何。另可直接将 [节点集选择器](../g03-selector-states/sets.json) 作为 `selector`。关键字查询本身用 K 文件作为 `path`，省略 `source_kind` 和 `keyword_model`。

## 结果

[原始失败及修复后的摘要](observations.json) 包含两种模式各 3 次旧入口请求及各 11 次新入口请求。此前两个模式都能从 K 文件读出节点集 20，却在显式传入配对模型时拒绝了该参数。实际采集版本为 `d51793f69de4d1d9583213d4cfa2b663af6d2208`。

| 同一选择条件 | K 文件 | d3plot 参考 | d3plot 第 102 状态 |
|---|---:|---:|---:|
| 节点集 20 | 17 | 17 | 17 |
| 节点集 20 且 X 大于 77.5 | 0 | 0 | 17 |

17 个节点的 X 坐标从 75 移至 80。二进制时间为 5.00006628036499，坐标与时间沿用文件值，未推断单位。逐节点用原始参考坐标及指定状态存储的位置复核。空选区也保留了完整来源记录。

配对前按用户 ID 核对全部 2,126 个节点、7 个部件、648 个壳、784 个实体及 70 个梁的归属和有序连接。参考坐标按原始 float32 存储精度精确比较。梁还核对第三个方向节点，几何选择只取两个端点。未传模型时拒绝从邻近文件猜测集合。对四份独立副本分别改变未选中节点坐标、壳的部件归属、实体角点顺序及梁的方向节点，即使被查询的集合定义未变，两种模式也全部拒绝。

配对仅用来解析集合成员。实体属性中未确认材料及截面链接，d3plot 结果如实保留 `partial` 和 `requested_properties=missing`。不支持的单元或变换会被拒绝。其他集合类型和受限单一全局部件平移的覆盖见 [离线测试](../../../../tests/test_paired_result_sets.py)。[证据回归](../../../../tests/test_paired_set_receipts.py) 检查来源、旧失败、22 个作业和两种配置的逐项一致性。
