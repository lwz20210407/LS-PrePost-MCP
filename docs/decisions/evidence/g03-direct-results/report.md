# G03.4 用同一变形选择器提取场量和时程

在干净提交 `455b0de94d1d8b710aef1577393015beb697bf86` 上，以 full 和 compact 两个 stdio MCP 入口重放[三组公开输入](../g03-feature-predicate/report.md)。[逐项回执](observations.json)保留请求中的选择器、输入摘要、作业号、输出摘要和第一次比较失败。每个请求只给出部件、特征角种子和必要的质心盒。Q03 和 Q05 没有接收从 G03 结果拆出的编号列表。

## 在 Bolt B 上复现

把 `path` 指向 Bolt B 的 d3plot，以下为 `extract_field` 的实际参数。使用第 102 个状态的变形几何，在部件 20 中按 2° 沿共边传播，再以质心盒截取壳片。

~~~json
{
  "path": "<Bolt_B_Explicit/d3plot>",
  "family": "shell",
  "quantity": "sxx",
  "units": "as_stored",
  "stored_point": 2,
  "state": 102,
  "mask": "all",
  "output_format": "both",
  "native_check": false,
  "selector": {
    "entity_type": "shell",
    "configuration": "deformed",
    "state": 102,
    "validity": "all",
    "predicate": {
      "kind": "boolean",
      "operator": "intersection",
      "operands": [
        {"kind": "feature_angle", "part_ids": [20], "seed_shell_ids": [200000], "feature_angle_degrees": 2.0},
        {"kind": "box", "minimum": [8.5, -3.1, -5.1], "maximum": [8.8, -2.8, -4.7]}
      ]
    }
  }
}
~~~

选择器在参考几何上为空，在变形几何上命中壳片 200000。把 `quantity` 改成 `stress` 可取六分量张量。调用 `extract_history` 时保留整个 `selector`，将 `family` 改名为 `domain`，去掉外层的 `state`、`mask` 和 `output_format`，增加 `"time_units": "as_stored"`。用第 102 帧确定成员，贯穿原始 102 帧跟踪同一个编号，不逐帧重选。

## 两种配置的结果

下表是每种配置各自的结果。逐一对照 G03 的壳片编号、原始 d3plot 的状态时间、存储点、删除标志和应力数组。位置编号指存储点，未推断对应的内外表面。

| 场景 | 状态 | 分量 | 存储点 | 命中壳片 | 时程样本 |
| --- | ---: | --- | ---: | ---: | ---: |
| Bolt B 共边传播 | 102 | SXX | 2 | 24 | 2,448 |
| Bolt B 窄盒 | 102 | SXX | 2 | 1 | 102 |
| Bolt B 移出盒 | 102 | SXX | 2 | 0 | 0 |
| Bolt B 三角壳 | 102 | SYY | 1 | 42 | 4,284 |
| 气囊 | 1 | SXY | 3 | 9 | 9 |
| HAT | 3 | SZZ | 10 | 1 | 3 |

两种配置合计 48 个请求、46 个作业、194 份输出。12 个 G03 查询均保留材料或截面信息缺失的 partial 状态。两次空选区各自触发两项场量拒绝和一项时程拒绝，均无导出。时程在生成作业前拒绝。其余请求共核对 154 行标量、924 个张量分量、154 条曲线与 13,692 个时程样本。

### 标量 CSV 的精度反例

窄盒的初次逐位比较失败。壳片 200000 的 SXX 在原始数据、MCP 返回值和 NPZ 中均为 0.30373892188072205，标量 CSV 为 0.303738922。按[已有导出契约](../q04-native-metrics/report.md)分别核对，154 行标量 CSV 全部符合 9 位有效数字，最大绝对舍入差约 4.8611 × 10⁻¹⁰。NPZ、张量 CSV 和时程 CSV 按完整数值逐项比较。

本次验证未启动 LS-PrePost 或求解器。仅覆盖同一 d3plot 内的直接传递。时程每次最多 100 个成员。场量不能同时传入 `part_ids`，时程不能同时传入 `entity_ids`。自动壳层匹配仍需要完整部件。

复核可执行 `python -m pytest -q tests/test_direct_result_selector_receipts.py tests/test_result_selector_handoff.py`。
