# G03 特征角选择与跨帧对照

在提交 `8efc07c5290709cfabffbe11b0b29e7fccf75ac0` 的干净源码上，通过 full 和 compact 两个 stdio MCP 入口测试。两轮重放与[前次部件范围检查](../g03-part-scope/report.md)使用相同的三组公开输入。输入来源、哈希和各帧作业号见[壳片记录](states.json)及[节点记录](surface.json)。本轮记录绑定 1,143 份执行源码的快照，新增的类型化查询另绑定契约、壳片传播及请求入口共 9 个文件。

## 直接按特征角查询

以 Bolt B 的 d3plot 为例。调用 `query_entities`，把 `path` 设为结果文件，其余参数如下。先限定部件 20，在第 102 帧从壳片 200000 沿共边相邻壳片传播，用 2° 为阈值，再读取第 2 个存储点的 SXX。

~~~json
{
  "source_kind": "d3plot",
  "selector": {
    "entity_type": "shell",
    "predicate": {
      "kind": "feature_angle",
      "part_ids": [20],
      "seed_shell_ids": [200000],
      "feature_angle_degrees": 2.0
    },
    "configuration": "deformed",
    "state": 102,
    "validity": "all"
  },
  "state": 102,
  "quantity": "sxx",
  "units": "as_stored",
  "stored_point": 2
}
~~~

[36 份直接查询](direct.json)分别覆盖关键字、d3plot 参考态和指定变形态。每份输入都用带种子、部件和角度的谓词替换预先算好的实体 ID 列表，两个窄选区再与形心包围盒取交集。按原始作业逐项比较输入、实体明细、警告和检查项，独立规划器在前次版本与本次版本算出的 ID 集合均与直接查询一致。三组作业的 108 个编号互不重复。

| 场景 | 部件 | 种子 | 角度 | 帧 | 关键字和参考态各自的壳片数 | 变形态壳片数 |
| --- | --- | --- | --- | --- | --- | --- |
| Bolt B | 20 | 200000 | 2° | 102 | 556 | 24 |
| Bolt B 窄盒进入 | 20 | 200000 | 2° | 102 | 0 | 1 |
| Bolt B 窄盒移出 | 20 | 200000 | 2° | 102 | 1 | 0 |
| Bolt B 三角壳 | 120 | 1200000 | 0.5° | 102 | 46 | 42 |
| PILLARS | 1 | 2 | 8° | 1 | 9 | 9 |
| HAT | 1 | 1000001 | 0.05° | 3 | 700 | 1 |

36 次均如实返回 `partial`。关键字的归属与边界计算省略不支持的单元连接。d3plot 未提供关键字材料或截面用户编号，未在邻近文件中查找补值。此处只验证已返回的实体与选择结果。特征角传播针对明确指定部件中的线性三角壳和四边壳，按共边及无向法向判断，每次范围上限为 100,000 片。缺少种子、退化面与非流形边仍会被拒绝。

## 原有选区与下游操作

- [8 组节点](surface.json)重做 48 次识别和 14 次时程，共 396 条曲线、34,416 个采样点。
- [6 组壳片](states.json)重做 36 次识别，另有 10 次场量和 10 次时程。两种配置共对照部件内 15,046 行和选中的 154 行，另核对 256 条曲线、21,482 个采样点。空选区跳过场量与时程。
- 上述 118 个新作业编号均与以往三轮的 354 个编号区分。保留错误配对与空选区的拒绝结果。下游建集、平移与预览另见[编辑复验](../g03-feature-predicate-edit/report.md)。
- [G04 的独立重放](../g04-feature-predicate/geometry-replay.json)沿用六组公开结果，38 次查询包含 28 份部分返回和 10 次预期拒绝，另有 14 次 Q03 场量。对照 4,238 行、4,204 个标量及 2,854 次同点比较，52 个作业与历史 312 个编号互不重复。

本轮只在主机运行，没有启动 LS-PrePost 或求解器。可用 `python -m pytest -q tests/test_direct_feature_angle_receipts.py tests/test_feature_angle_states_receipts.py tests/test_result_surface_receipts.py tests/test_result_entity_receipts.py tests/test_feature_angle_edit_receipts.py` 核查来源、选择、场量与编辑结果。
