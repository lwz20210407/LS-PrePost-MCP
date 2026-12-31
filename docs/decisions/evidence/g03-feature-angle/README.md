# G03 参考几何上的壳片特征角选择

从单个壳单元用户 ID 出发，选取经共享边连续、局部转角不超过阈值的壳片，并返回相关节点。用已有项目 Python 环境在仓库根目录运行，需安装关键字读取依赖。输入须是本地单文件模型，输出目录须为新目录。

```powershell
python -B -m examples.workflows.feature_angle --model mat_transversely_anisotropic.cup-draw.k --seed-id 20001 --part-id 2 --angle 15 --profile compact --output selection-15
```

该例应返回 256 个壳、297 个节点。省略 `--part-id` 时允许跨部件传播，可多次指定该选项构成部件并集。支持 `compact` 与 `full` 两种 stdio MCP 配置。结果保存在 `selection.json`，包含源文件 SHA-256、筛选条件、排序后的 `shell_ids` 与 `node_ids`、壳的部件和连接、节点坐标、边界统计及核对作业回执。工作副本和查询记录在 `work/` 内。重用输出目录会报错。

## 计算与核对范围

- 仅参考构形，坐标按模型原值记录，长度单位未推断、未换算。只对普通 `*NODE` 与 `*ELEMENT_SHELL` 的线性 Tri3、Quad4 建图。三角形的 N4 为零、空或等于 N3 时，按 N3 重复补齐回执中的第四槽，拓扑计算只用三个角点。实体不参加传播。
- 先用项目 KeywordDeck、geometry 读取全模型并校验，再由现有 shell Selector 限定部件范围。拒绝 INCLUDE、非零 N5 至 N8、重复面、缺节点、非流形边以及退化或投影非凸的壳。全模型校验先于部件过滤。按最大边分量缩放后，每个相邻边叉积在统一法向上的投影须大于 1e-12。上限为 10 万个壳、20 万个节点，最终所选壳和节点分别不超过 2 万个。
- 调用项目 `topology_shell_ids` 的 propagate 分支，只有两个连续角点用户 ID 相同的无向边可跨越。仅共点、坐标重合但节点 ID 不同、共用一条对角线均不构成邻接。Tri3 采用边叉积，Quad4 采用对角线叉积，翘曲四边形只使用一个代表法向。
- 用相邻面单位法向点积的绝对值计算夹角。反向绕序的共面壳可连通。各次跨边独立比较，夹角不超过阈值加 1e-7 度时可传播，允许沿其他路径绕过折痕。阈值范围 0 至 180 度，90 度以上与 90 度等效。极小阈值受浮点归一化和反余弦误差影响。
- `selected_edges` 对接触选区的边统计。free 为单邻面自由边，part_cut 为部件截断边，angle_cut 为同范围但另一面未入选的边，interior 为两面均入选的边。inconsistent_interior_winding 是后者中两面沿同一方向遍历该边的数量。
- 客户端计算连通选区，再将两个 ID 列表按每批至多 1000 项传给 `query_entities` 的 ids 谓词，回查用户 ID、部件、连接、节点与各角点坐标和只读校验。服务器没有新增 surface 特征角谓词。此验证不涵盖变形构形、可见性、原生选取或求解。没有启动 LS-PrePost。

## 公开样例复验

| 模型 | 种子 | 部件 | 角度（度） | 配置 | 壳 | 节点 | 角度截断边 | 部件截断边 |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| [Shell2Solid](https://lsdyna.synopsys.com/shell2solid/) | 1 | 全部 | 0.01 | full | 1 | 4 | 2 | 0 |
| Shell2Solid | 1 | 全部 | 3 | compact | 60 | 77 | 0 | 0 |
| [Anisotropic](https://lsdyna.synopsys.com/anisotropic-d100/) | 40303 | 4 | 15 | full | 178 | 202 | 26 | 0 |
| Anisotropic | 20001 | 2 | 3 | compact | 10 | 22 | 21 | 0 |
| Anisotropic | 20001 | 2 | 15 | compact | 256 | 297 | 32 | 0 |
| Anisotropic | 20001 | 2 | 45 | compact | 768 | 825 | 0 | 0 |
| [Example 20](https://lsdyna.synopsys.com/example-20/) | 1 | 全部 | 0 | compact | 1456 | 1541 | 0 | 0 |
| Example 20 | 1 | 2 | 0 | full | 432 | 469 | 0 | 24 |
| [Preload](https://lsdyna.synopsys.com/preload/) | 253 | 全部 | 45 | full | 132 | 176 | 88 | 0 |
| Preload | 253 | 全部 | 90 | compact | 528 | 528 | 0 | 0 |

四个公开模型的十组选择，共 22 次 MCP 查询，均成功。另从同一个关键字读取器取得坐标和连接，用有向面积向量求法向、atan2 求夹角、深度优先遍历复算，两类 ID 均逐项一致。对 [Metal Forming IV](https://lsdyna.synopsys.com/metal-forming-iv/) 以 7076 为种子、部件 3、阈值 15 度请求选择时，壳 9406 未通过形状预检，未产生查询作业或成功文件。这是本例的保守适用边界，不能据此断定源模型无效。

[精简记录](observations.json) 含公开下载页、压缩包及输入文件散列、参数和每个查询的作业 ID。两个 ID 散列分别取自已排序数组。几何散列取自仅含 `nodes`、`shells` 两键的对象，均按 Python `json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)` 序列化再取 UTF-8 字节的 SHA-256。未附原模型、原始作业日志或本机路径。

```powershell
python -B -m pytest -q tests/test_feature_angle.py
```
