# Q02 · 模型标题和壳单元云图的显示平均

## 结论

LS-PrePost 4.10、4.11、4.12 和 4.13 在同一组 75 个壳、104 个节点上，三种显示方式均获得可区分的实测结果。用户选项 `nodal` 对应原生命令 `range avgfrng node`。此前发送 `range avgfrng nodal` 也会进入原生日志，实际颜色却符合不平均。这里保留两种命令的实图对照。

| SCL 缓冲参数 | 脚本返回后的显示命令 | 验证版本 | 实际色阶匹配 |
| --- | --- | --- | --- |
| 0 | `range avgfrng none` | 四版 | None |
| 0 | `range avgfrng node` | 四版 | Nodal |
| 0 | `range avgfrng minmax` | 四版 | MinMax |
| 0 | `range avgfrng nodal` | 四版 | None，拒绝四次 |
| 1 | 无显式覆盖 | 四版 | Nodal，记录观察结果 |
| 1 | `range avgfrng none`、`range avgfrng minmax` | 4.13 | 分别为 None、MinMax |
| 1 | `range avgfrng nodal` | 4.13 | None，拒绝一次 |

共 23 次探针，包括 14 次显式请求通过、4 次无覆盖观察、5 次旧拼写拒绝。`avg_opt=1` 在实机脚本内回显 `range avgfrng node`，参数 0 回显 `range avgfrng none`。之后的显示命令仍能改变呈现。此处的无覆盖观察只代表 SCL 导入后的表现，未验证统一工具的默认值。

[原始记录](averaging.json)保留各版本请求、实际判别结果、三种预测各自错位数、原始量表和 PNG 的 SHA-256。核验的是选定区域的离散色阶，未从图像反推出精确的连续值。

## 谁参与平均

[Ansys 的节点平均说明](https://innovationspace.ansys.com/knowledge/forums/topic/what-are-the-nodal-averaging-options-for-fringing-results-in-ls-prepost/)给出了三种定义。这里每个壳只取一个已核对的中层标量。None 沿用壳单元值。Nodal 在每个共享节点上对相邻壳的标量求算术平均。MinMax 在每个共享节点上取这些标量的最小值和最大值的半和。既没有跨厚度积分点平均，也没有对每一层应力张量再求不变量。

使用[公开 UQPy 结果](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles)。读取完整三卷 D3plot，第 40 态，时间 38.0006103515625，y 向应力，原生 MID 对应本次存储点 1。所有 75 个壳均存活，范围是全部壳，不依赖未确认的用户 Part 编号。原始单位保持不变。

例如，节点 59 与壳 63、65、66、68 相连。四个原值依次为 −0.00009829160990、−0.00021056455444、−0.00043916897266、−0.00110294332262。Nodal 得 −0.00046274211491，MinMax 得 −0.00060061746626。对称的邻接值或只有两个相邻壳时可能无法区分两者。

SCL 先将 75 个原始单元值按用户 ID 写入 `native.csv`，关闭文件后才调用 `SCLFringeDCToModel`。脚本返回后才设置指定的显示平均。23 份原始 CSV 的 SHA-256 完全相同。所有版本使用相同的未平均范围 −0.0012079294538125396 至 0.00008845840056892484。原始 CSV、图左上角的单元极值和 11 个刻度均与单元值核对。保持原色标可把发生在显示环节的变化与导出值区分开。

## 从实际图像判别显示方式

使用等轴测、自动居中、缩放 1.0 和 3300 × 2550 原图。按变形后坐标投影，先复核可见轮廓、网格与无遮挡凸四边形条件。对每个壳从角点向中心取候选位置。每个候选需离边至少 4 像素，检查 3 × 3 像素，并留出 1.5 像素的配准裕量。枚举四边形两种三角剖分，将所有可能相交的三角形线性插值界限覆盖到整个方框。只保留每种算法各自的预测色阶在整个方框内均确定的位置。先按几何与数值选点，再读取颜色。任何一个已选色斑混色、颜色不可识别或无法唯一匹配模式都拒绝。相邻色斑可以部分重叠。

| 版本 | 每图色斑 | 可区分三种模式 | None 误差点数 | MinMax 误差点数 | 正确 Nodal 命令误差点数 | 旧 Nodal 拼写误差点数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4.10、4.11、4.13 | 1298 | 34 | 0 | 0 | 0 | 108 |
| 4.12 | 1294 | 33 | 0 | 0 | 0 | 107 |

表中“可区分三种模式”只统计三种预测色阶互不相同的位置。每幅 MinMax 图与 None 预测相差 115 个位置，与 Nodal 预测相差 41 个位置。多版复测仅覆盖同一个公开结果族和同一状态。此方法不能直接用于遮挡、切面、删除、混合材料边界和任意相机。

## 模型名和结果名

[标题核对记录](titles.json)收录 85 个渲染作业。按文件族 SHA-256 对照源模型的 D3plot 主标题和扩展标题，检查两个标题是否一致。原图左上标题区从像素 (40, 6) 开始，每格 21 × 40 像素，共 72 格。读取器按已验证的三个背景与前景组合核对完整 RGB 字格的 SHA-256 前缀，已核对含空格在内的 23 种字格。未知字格、标题截断、边界污染和未验证版本均拒绝。模型名未附加自定义单位或层名。另核对同一图的结果名、SCL 中实际使用的名称、实体类别和状态。`mean_stress` 使用派生量名称。

| 公开结果 | 作业数 | 模型标题核对 |
| --- | ---: | --- |
| [Bolt_B_Explicit](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) | 14 | Bolted Connection Type b |
| [Projectile](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile) | 5 | Projectile Penetrating Plate |
| [solid-int](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) | 29 | 50 percent rund |
| [Ansys 实体](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot) | 14 | 空源标题，原生占位 |
| UQPy | 23 | 空源标题，原生占位 |

48 次匹配有内容的标题。其余 37 次只确认空源标题和已见的整块占位，返回 `empty_source_placeholder`。不能依靠空白占位区分两个模型。每份读回都用其他三种模型标题作对照，255 项错配均拒绝。这 85 次包括 15 组[实体](../q02-solid-fringe/report.md)、60 组[壳层、场量和节点](../q02-shell-fringe/report.md)、7 组[壳厚度](../q02-shell-thickness/report.md)和 3 次 4.13 复验。计数包括重复来源和状态。

## 复现

项目环境需包含结果读取与图像依赖，PYTHONPATH 含 src 和项目根。每次显式调用原生探针须指定独立的新目录与可执行文件。将 `--averaging` 分别设为 `none`、`minmax` 和 `nodal`。只有复现历史反例时，才对 `nodal` 追加 `--legacy-spelling`，预期离线核验退出码为 1。`--avg-opt 1 --averaging default` 只观察缓冲导入后的模式，不另发显示命令。原始表通过时先写 `probe.json`。图像校验另行返回实际判别，不能把 `raw_verified` 当作显示验证成功。

```text
python -m examples.workflows.fringe_averaging_probe --source "<uqpy/d3plot>" --native-executable "<exe>" --output "<new>" --averaging nodal --avg-opt 0
python -m examples.workflows.fringe_averaging --source "<uqpy/d3plot>" --capture "<new>/probe.json"
python -m examples.workflows.fringe_titles --source "<solid-int/d3plot>" --summary "<completed shell run>/summary.json"
```

[标题读取](../../../../examples/workflows/fringe_titles.py)与[色斑核验](../../../../examples/workflows/fringe_averaging.py)只读已有结果。[固定模型探针](../../../../examples/workflows/fringe_averaging_probe.py)是唯一会启动 LS-PrePost 的入口。离线回归见[标题测试](../../../../tests/test_fringe_titles.py)、[平均测试](../../../../tests/test_fringe_averaging.py)及[记录测试](../../../../tests/test_fringe_display_evidence.py)。
