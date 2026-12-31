# G03 同一网格的状态选区与位移时程

在项目根目录用完整依赖执行[示例](../../../../examples/workflows/selector_states.py)。源文件需明确成对提供，且包括所有引用和结果续卷。状态从 1 起算。以 Bolt B 的 X 方向位移为例，按以下命令生成独立的复核目录。

```text
python -m examples.workflows.selector_states --model "<Bolt_B_Explicit/mainboltbexpl.k>" --d3plot "<Bolt_B_Explicit/d3plot>" --selector-file docs/decisions/evidence/g03-selector-states/part.json --state 102 --axis x --profile compact --output "<new-dir>"
```

选择器示例包括[部件与平面](part.json)、[外表面](surface.json)、[节点集](sets.json)、[直接 ID](ids.json)、[气囊](air.json)和[帽形梁球选](hat.json)。summary.json 分列参考、变形、进入和离开的用户 ID，另列 Q05 时程 CSV 的相对位置和摘要。参考最多 1,000 个、变形最多 100 个节点。若所有节点都离开，返回 empty_selection 并跳过时程提取。

10 次真实 stdio 调用链中，三对 full 与 compact 的相同输入产出完全相同的时程 CSV。累计复核 279 条曲线和 22,482 个采样点，重复配置分别计数。所有坐标、时刻、分量均沿用文件单位，未运行求解器或 LS-PrePost。

| 来源 | 选区 | 1 起算状态 | 配置 | 参考 → 变形 | 进入 / 离开 | Q05 分量 | 采样点 |
|---|---|---:|---|---:|---:|---|---:|
| [Bolt B](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) | Part 20 且 X > 74 | 102 | 两种 | 17 → 51 | 34 / 0 | X | 10,404 |
| Bolt B | 同一选区 | 51 | compact | 17 → 17 | 0 / 0 | X | 1,734 |
| Bolt B | ID 200034、200057 | 102 | compact | 2 → 2 | 0 / 0 | X | 204 |
| Bolt B | 节点集 20 | 102 | full | 17 → 17 | 0 / 0 | X | 1,734 |
| Bolt B | Part 10 实体外表面且 Z > 24.99 | 102 | full | 87 → 81 | 0 / 6 | Z | 8,262 |
| [PILLARS](https://github.com/jascott4427/PILLARS-LSDyna/tree/d1533914f3fe10b3427059f73665adc4996a201c/pillars_v2_airbag_open/keyfiles/100/30) | Part 8 且 X > 39.5 | 1 | 两种 | 9 → 9 | 0 / 0 | X | 18 |
| [HAT](https://github.com/Renumics/mesh2vec/tree/4b4b95ea465ea33a853728947fb34d374f5181e9/data/hat) | Part 2 与球心 (250,0,0)、半径 20 的闭球交集 | 3 | 两种 | 49 → 21 | 0 / 28 | Z | 126 |

[来源核对记录](source-check.json)覆盖三份公开仓库固定提交中的 113 份文件，包括完整数值续卷。Bolt B 使用含三级文件关系的主文件 mainboltbexpl.k 和全部 103 个结果文件。PILLARS 使用 open_airbag_v136.k，唯一状态的全部节点位移为零。HAT 使用 Hatprofile.k；结果 HAT.d3plot 和 HAT.d3plot01 本地仅改名为 d3plot 和 d3plot01。原件保持在临时语料目录。

## 配对判定

用 KeywordDeck 和 LASSO 对齐每个节点用户编号、坐标、每个壳和实体的 ID、所属、连接顺序及部件 ID。梁只比对 ID、所属、两个端点和定向节点。PILLARS 的四根梁原 N3=0，结果将 N2 重复作为第三槽，只识别这种填充。Part 选区仅按壳和实体连接确定。

Bolt B 和 PILLARS 的原坐标按结果精度逐项一致。HAT 的原坐标有 3,952 个节点与结果相差约 30，全部属于 Part 9。读取单条全局 *PART_MOVE 后，先将源坐标转为 float32，再将 Z 加 30，18,446 个节点逐值相同。限定无梁、无共享节点、全局坐标、单一 PID、cid 和 ifset 均为 0，参考选区不能含移动节点。本例选 Part 2。质量附加卡不参与几何判定。交叉配对 Bolt B 输入与 PILLARS 结果、HAT 输入与 Bolt B 结果均因部件编号不一致被拒绝。

## 证据边界

主机在内存中以结果原始网格和指定状态坐标构造几何视图，复用同一 Selector。节点集成员来自已核实配对的关键词文件。对关键词调用 query_entities 使用原始选择器，对二进制结果传入显式 ID 并回查实际坐标。G04 对材料、截面、梁归属的部分成功状态保留。Q05 只接收选中的变形态用户 ID。复核所有时程的采样时刻与当前坐标减参考坐标。有效性限定 all，范围不含删除筛选、特征角、可见性操作、全量原生或物理认证。

机器结果见 [evidence.json](evidence.json)。结果族和 CSV 摘要均为按键名字符串排序的逐行清单 SHA-256，每行包含键名、制表符、文件 SHA-256 和 LF。结果文件以本地文件名为键，曲线以用户节点 ID 字符串为键。
