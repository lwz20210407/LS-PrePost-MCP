# P04 和 G03　026 刚体网格的顶面选择与集合复核

[操作脚本](../../../../examples/workflows/surface_sets.py) 取 [LSTC 2bagstrim 归档](https://web.archive.org/web/20240110133159id_/https://ftp.lstc.com/anonymous/outgoing/hao/sale/models/meshtrim/2bagstrim.tar) 中原始的 `mesh_dummy.k`。模型有 180 个节点、102 个实体单元和一个局部部件 1。这里按**装配前的局部编号和参考坐标**操作。主模型经过偏移后的部件号 1001、节点号 2001 等另见[装配验证](../p11-assembly-026/report.md)。

## 从选择到建集

先通过 `query_entities` 分别选择节点、实体、部件和角部。客户端依据该网格的 6 × 6 × 5 排列独立生成预期 ID。一次 `create_entities` 事务写出六个集合。每组都在编辑副本及原生重导出的文件上用 `sets` 谓词回查全部 ID。

| SID | 生成方式 | 读回 |
|---|---|---|
| 901 | 部件 1 外表面与 z=0.16 平面的交集，容差 10⁻⁷ | 顶面节点 145 至 180 |
| 902 | 部件 1 与空间盒相交，按单元质心选取 | 30 个实体 |
| 903 | 指定部件 ID | 1 |
| 904 | 顶面与以角点为球心、半径 0.0095 的球相交 | 145、146、147、151、152、157 |
| 905 | 把 901 的节点选区按已知矩形网格组织为有向四边形，再传给 `ids` | 25 个 Segment |
| 906 | 令服务端 `select` 按外表面朝向生成，方向 +Z，角度上限 0.001° | 同一批 25 个面 |

两条 Segment 路径独立核对所有 25 个面。每个面都恰好属于一个实体，单元中心低于面。每个四边形沿对角线分成两组三角形计算法向，均指向 +Z。另用投影多边形的有符号面积检查绕序。两路在最后两个面上选的第一个角点不同，循环归一后绕序相同。保存后分别按原始四角顺序比对，未用循环归一来掩盖顺序变化。该转换依赖这张网格的规则排布，未增加通用 Segment 类型 Selector。

## 两版实测

| 文件版本 | MCP 入口 | 原生进程 | 主机选区和集合查询 | 结果 |
|---|---|---|---|---|
| 4.13.0.1 | full | 3 | 4 + 6 + 6 | 6 个集合的成员及顺序全部一致 |
| 4.14.0.1 | compact | 3 | 4 + 6 + 6 | 6 个集合的成员及顺序全部一致 |

各版先检查编辑副本，再从保存目录直接重开，最后从保存品原生导出新 keyword。导出后单独按定宽列复查节点坐标、部件号、单元节点连接和集合成员。两版的最大坐标差为 0。原生导出把六个标题从 901、902、903、904、905、906 调整为 901、904、903、905、906、902。比较按 SID 对齐，**集合内部顺序保持，文件中的集合标题顺序改变**。数值清单只剔除末尾补零。Segment 比较保留行序和每个角点。

[脱敏记录](observations.json) 保留输入修订、查询与原生作业身份、逐组有序摘要和窗口外的实际观测。底层通用进程均为 `unverified`，上层按读入和产物验收。此处只核对列表和 Segment。ADD 的原生排列、其他单元族、变形构形、任意网格的特征角传播和整个装配不在本次范围。未运行求解器。

## 随机抽取 20 个面复核法向

对同一份原始网格再次检查输入摘要。从每个集合的 25 个面中，用 Python 3.11 的 `random.Random(20261227).sample(range(25), 20)` 生成同一组不重复的行号，便于对照两条建集路径。[抽样记录](sample20.json)保留行号、两份有序成员摘要和法向摘要。两个集合均对应同一批几何面，本次只涉及 20 个不同的面。

根据原网格编号重建 905、906 的有序四角，先对照两版读回的有序摘要，再从原始节点表定宽列独立读取坐标。将四对相邻顶点的位置向量叉积求和，结果的 X 和 Y 分量都为零，Z 分量严格为正。每组抽出的 20 个面全部朝向 +Z。此复核使用主机十进制运算，未新增原生作业。原生保存重开仍以本页两版实测为准。

使用 `python -B tests/test_surface_set_sample.py "$source"` 对原始 `mesh_dummy.k` 重算记录。离线测试只在规则方格上检查行号、编号、绕序和摘要。

## 复现

在项目根目录使用带 pydyna 扩展的环境。将 `$source` 指向原文件，分别设置已初始化的配置源，每次用新目录。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
python -B -m examples.workflows.surface_sets "$source" --output "$out/host"
python -B -m examples.workflows.surface_sets "$source" --profile full --output "$out/full413" --native-executable "$exe413"
python -B -m examples.workflows.surface_sets "$source" --profile compact --output "$out/compact414" --native-executable "$exe414"
python -B -m pytest -q tests/test_surface_sets.py tests/test_surface_set_evidence.py
```
