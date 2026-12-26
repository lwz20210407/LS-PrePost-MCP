# Q02 / Q03 · 按状态核对壳层、应力分量、节点和云图

从项目根目录运行下列独立示例，配置完整依赖、项目 src 与根目录，按[来源和运行记录](runs.json)在本地准备完整的 D3plot 文件族。每次渲染使用新的目录和明确指定的无图形可执行文件。源病例名与文件版本均以运行记录为准。模型、原图和本机路径留在外部。

```text
python -m examples.workflows.solid_fringe --source "<uqpy/d3plot>" --time 38 --family shell --quantity stress_y --layer inner --stored-point 2 --view isometric-fit --native-executable "<exe>" --output "<a>"
python -m examples.workflows.shell_patches --source "<uqpy/d3plot>" --summary "<a>/summary.json" --state 39
python -m examples.workflows.solid_fringe --source "<solid-int/d3plot>" --state 22 --family shell --quantity stress_x --part-id 3000 --layer outer --stored-point 5 --zoom 1.2 --native-executable "<exe>" --output "<b>"
python -m examples.workflows.node_fringe --source "<solid-int/d3plot>" --part-id 3000 --state 22 --quantity velo_z --zoom 1.2 --native-executable "<exe>" --output "<c>"
```

[单元流程](../../../../examples/workflows/solid_fringe.py)在渲染前核实结果族、后端时间轴、存储点和存活用户 ID。时间按模型单位，在严格递增的有限时间轴内选最近状态，等距取较早的一个，拒绝外推。请求 38 得到第 39 态 37.99950408935547，第 40 态是 38.0006103515625。状态与时间只选一项。结果保留实际时间和有符号偏差。无可靠部件号的 uqpy 只按全部壳复验，结果概况保持 partial。

## 实测范围

| 矩阵 | 版本和对象 | 通过内容 |
|---|---|---|
| layers | 4.10 至 4.13，各两组结果、三个壳层。另有两次 4.13 时间请求 | uqpy 全部 75 个壳，solid-int 的部件 3000 共 8 个壳。实际 ID 及数值、26 张 PNG、1,146 个单元中心逐一核对 |
| fields | 4.13，22 次，共 6,179 个有效单元值，按字段重复计数 | Ansys 第 22 态的 548 个实体核对十个量。uqpy 第 40 态的 75 个中层壳核对六个应力分量、Mises、平均应力和压力。有效塑性应变另用 solid-int 第 22 态的 8 个壳核对中、内、外三层 |
| node | 4.10 至 4.13，12 次，共 180 个节点值 | 部件 3000 的 15 个关联节点。第 22 态 Z 速度、位移模长及第 19 态 Z 位移 |

单元原生值与 reader 逐 ID 比较，相对容差 1e-6，无固定绝对容差。张量方向和单位按文件存储。Ansys 的有效塑性应变通道存在负值，原值照录，未推断其材料物理意义。实体等效应力最大绝对差约 0.00604，场最大值约 73876.9。选择真实存活单元，未以可见性代替删除掩码。[既有删除对照](../q02-solid-fringe/report.md)仍然适用。

壳层需要同时指定原生层名和 1 起算存储点。按中、内、外顺序，uqpy 在确认的请求中对应 1、2、3，solid-int 对应 1、2、5。逐单元核对后才接受该次结果。没有跨材料的通用换算。两个案例的 4.10 和 4.13 用等轴测缩放 1.0，4.11 和 4.12 在 solid-int 用 1.2 避开色标。早期 18 份空间复核记录的 zoom 为空，原始请求使用 isometric-fit，命令文件及回显中均有 `zoom 1.0`。本例固定关闭平均。视角和缩放改变需要重新出图验证。

验证器按本次调用重建实际批处理命令，并核对进程参数、命令文件、SCL 和原生执行回显。单个实体存储点和壳层数还须与输入数组的实际维度相符。该项用保留的原始作业离线复核。

[读图](../../../../examples/workflows/fringe_readback.py)要求两种已知 3300×2550 版式之一，核对原生名称、时间、极值与 ID、11 个刻度和十段颜色。[空间复核](../../../../examples/workflows/shell_patches.py)再次绑定源结果、原生程序、实际请求和同一 PNG，按当前坐标投影并用着色轮廓确定平移和单一尺度。在无遮挡凸四边形上逐个检查中心 9×9 像素对应色阶。4.10 和 4.12 仅复核外轮廓线，4.11 和 4.13 复核全部网格线。此处只能证明色阶匹配，未反解精确连续值。[几何记录](geometry.json)包含逐图的状态、用户 ID、位置和颜色摘要，以及 78 个帧、ID、空间颜色错配对照。

[节点流程](../../../../examples/workflows/node_fringe.py)核对单一部件的存活壳连接、结果向量和原生分量。节点可能属于多个部件，原生明细中的部件列须空。原生脚本将逗号分隔的结果写入文本输出 native.txt，再由专用字段解析器验证表头、行数、状态、时刻、空部件号和节点 ID，全部通过后才发布 nodes.csv。

## 保留的 19 次拒绝

* 四版均拒绝 uqpy 原生中层配存储点 3，首个差异在单元 1。HAT 部件 1 在第 3 态的中层与存储点 1 也不匹配，首个差异在 1000001。
* 4.11 和 4.12 对 solid-int 使用缩放 1.0 时，六次刻度文字受到网格干扰。改变缩放后独立记录新作业。原图继续拒绝。
* uqpy 的一个有效塑性应变请求是常量，无法给出非退化色阶。
* 第 22 态 Z 位移的最大值是零，四版首刻度却为 -2.220e-15。保留零值判定和四次拒绝。第 19 态另行验证。

示例只覆盖这些公开结果和指定请求。尚缺通用壳层对应、更多平均方式、任意遮挡、实体像素定位及统一工具入口。
