# G04 通过用户单元编号核对模型、几何质量与状态应力

在两套公开模型的 3 个目标单元上分别完成 full 与 compact 的真实 MCP stdio 对照。每种配置都逐行核对了目标零件同类活动单元的 4,630 行六分量应力。两种配置的相同任务产生相同的 CSV 哈希、单元连接、变形坐标、几何指标与标量结果。按两种配置分别计数，共 9,260 行、55,560 个分量。所有数值沿用存储单位。

| 模型与目标单元 | 状态 | PID / MID / SECID | 取值 | 同类活动行 | von Mises | 参考 → 当前 |
|---|---:|---|---|---:|---:|---|
| [Bolt B](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) 实体 100049 | 102 | 10 / 10 / 10 | 1 点均值 | 784 | 0.19058365 | 最小缩放雅可比 0.978988 → 0.970946 |
| Bolt B 壳 1200009 | 102 | 120 / 110 / 110 | 第 2 点，共 3 点 | 46 | 1.03263018 | 翘曲角 0° → 8.889530° |
| [HAT](https://github.com/Renumics/mesh2vec/tree/4b4b95ea465ea33a853728947fb34d374f5181e9/data/hat) 壳 4700014 | 3 | 1 / 81 / 1 | 第 10 点，共 20 点 | 3,800 | 0.89840714 | 面积 18.772871 → 18.030944 |

## 复现

在项目根目录，令 `MODEL` 和 `PLOT` 分别指向 Bolt B 的 `mainboltbexpl.k` 与 `d3plot`。保留原有全部 Include 和 103 个结果文件。使用新的输出目录，已有 `LSPP_ALLOWED_ROOTS` 时需包含两处输入。将配置切换为 `full`，另选新输出目录以复验。

```powershell
python -m examples.workflows.paired_identify --model $MODEL --d3plot $PLOT --family solid --element-id 100049 --state 102 --profile compact --output bolt-solid
python -m examples.workflows.paired_identify --model $MODEL --d3plot $PLOT --family shell --element-id 1200009 --state 102 --stored-point 2 --profile compact --output bolt-shell
```

HAT 使用同一提交中的 `Hatprofile.k`、`HAT.d3plot` 和 `HAT.d3plot01`。本次结果文件仅在临时目录分别改名为 `d3plot` 与 `d3plot01`。将 `MODEL` 和 `PLOT` 指向 HAT 的入口。

```powershell
python -m examples.workflows.paired_identify --model $MODEL --d3plot $PLOT --family shell --element-id 4700014 --state 3 --stored-point 10 --profile compact --output hat-shell
```

## 核对方式和边界

- 复用 G03 的完整网格配对检查。HAT 仅部件 9 受单条全局 `*PART_MOVE` 平移，目标壳属于部件 1。支持 Hex8、指定重复槽的 Tet4、Quad4 和规范化 Tri3。位移用结果当前坐标减去结果参考坐标，单元指标采用项目 P09 几何定义。未执行 LS-PrePost 或求解器。
- 两次 `query_entities` 分别核对原始 K 文件和指定结果状态的连接顺序、坐标与零件归属。仅从显式配对的 K 文件读取唯一的零件、材料与截面声明，记录文件与行号，含 `*PART_CONTACT`。结果端的缺失声明和部分成功状态如实保留。同一网格无法证明计算采用的材料或截面。
- Q03 以活动标志和用户零件编号筛选。对完整 CSV 行集、列顺序、六分量、状态、时间与采样位置执行回读核对。用六分量独立复算目标单元的 von Mises，应与标量相对误差不超过 1e-12。默认实体标量直接来自 `query_entities`。指定存储点时该接口仅负责几何，标量由 Q05 `extract_history` 同状态行给出，核实时间和活动标志。多点壳必须显式选点，不能推断内外层、坐标系或原生层等价性。对照均沿用 LASSO 读取器。
- 真实反例包括 Bolt B 模型与 HAT 结果错配、Bolt B 多点壳省略存储点和 HAT 刚性实体请求。三者均在创建输出目录前失败。G04 仍为部分完成，范围未覆盖所有材料、梁、厚壳或未存活动状态的文件。

[机器证据](evidence.json)记录每个目标、两配置共用的核验值、作业状态与 CSV SHA-256。结果族摘要对本地文件名按字符串升序排列，逐行拼接文件名、制表符、文件 SHA-256、LF，再计算 SHA-256。
