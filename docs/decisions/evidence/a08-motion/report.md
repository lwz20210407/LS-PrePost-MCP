# A08 · 从 d3plot 复核运动量

[客户端](../../../../examples/workflows/measure_motion.py)接收结果入口、节点用户 ID 和两个从 1 开始的状态号。示例取 [solid-int](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) 的第 3 至 22 态。保留原始时间与长度单位。

| 问题 | 配方和用户 ID | 测量结果 |
|---|---|---|
| 节点首尾相差多远 | `node_motion`，节点 8 | 位移向量约为 (−4.59592, 0.25248, −14.65812)，模长 15.36381 |
| 实际存储的折线路程有多长 | `node_travel`，节点 8 | 累计 15.42744，最大单步 1.02133，结束于第 17 态 |
| 标距是伸长还是缩短 | `gauge_strain`，节点 1 和 5 | 距离从 49.94865 减至 47.76848，工程应变 −0.0436481 |
| 三点间的无向夹角变化多少 | `joint_angle_change`，节点 1、9、5 | 以节点 9 为顶点，从 179.70542° 减至 170.04055° |
| 哪一帧速度最大 | `node_speed_peak`，节点 5 | 最大模长 205.03280，最早在第 17 态达到，时刻约 0.07999989 |

```powershell
python -m examples.workflows.measure_motion --source "$family/d3plot" --recipe node_motion --ids 8 --start-state 3 --end-state 22 --profile compact --native-executable "$exe" --output "$fresh"
python -m pytest tests/test_motion_recipes.py --run-native --native-strict --native-fixture "$family" --native-executable "$exe" --native-output "$logs"
```

## 输入和比较范围

先用 [LASSO 独立复算](../../../../examples/workflows/motion_reference.py)，检查节点编号、结果分卷、状态范围和时间顺序。通过 MCP 检索并提交单个配方，再检查实际运行的 SCL、启动模式、每个暂存分卷和 CSV 的摘要与内容。每组原始值均取自同一次仿真的结果文件。位移按两个时刻的当前位置相减，标距以开始状态为基准，路径只累加相邻存储状态之间的线段。速度取原始速度场。重复峰值保留第一次，未做插值或删除过滤。单节点速度和虚拟标距不代表整个部件的刚体速度和单元应变。

[来源和参数](sources.json)列出 8 组公开结果、162 个文件。按文件名排序后拼接每个文件的名称、制表符、SHA-256 十六进制和 LF，再对拼接字节计算结果族摘要。只支持顺序编号的固定网格文件族，用户提供主文件和相邻续卷。要求开始状态早于结束状态，单次不超过一百万节点和一百万状态。速度、长度和时刻的相对容差为 2×10⁻⁶，角度另允许 3×10⁻⁵ 度绝对误差。编号与状态逐项相等。

## 串行无图形结果

[165 份作业摘要](jobs.csv)包含 121 次正例和 44 次按预期拒绝。相同模型、配方和参数的成功 CSV 在所测版本间字节一致。重复实跑对应 39 个不同的模型、配方与参数组合。

| 输入 | 覆盖范围 | 通过 | 预期拒绝 |
|---|---|---:|---:|
| solid-int | 五条独立 L2，4.10 至 4.13 各测 c -nographics 和 runc。错误结束状态 23 超出上限 | 40 | 40 |
| HAT | 四版尝试读取不存在的速度场 | 0 | 4 |
| 公开结果复验 | 4.13 全部 39 组，另三版各复验 UQPy、HAT 和 Bolt B 的 14 组 | 81 | 0 |

[状态探针](state-diagnostic.json)记录了 4.13 上的反例。切换至第 3 和第 22 态时，SCL 报告的 `current_state` 都为 1，但两次读到的时间、坐标、位移、速度均与各自请求状态的原始数组精确一致。因此检查切换返回值和实际数组，不单凭显示状态判定。

HAT 没有存储速度，初次探针却能取得全零数组。修正后的客户端会拒绝缺失字段，SCL 在整个区间的所有节点速度均为零时也拒绝导出，即使模型确实可能完全静止。若别的节点有可确认的运动，所选节点的零速度仍可作为有效值。四版反例都正常退出且无速度 CSV。

另有 [5 次 MCP 端到端运行](clients.json)，均在 4.13 重新启动。compact 配合 c，full 配合 runc。检查两种配置下的检索、请求、结果文件、用户 ID、实际时刻和数值，并逐项与上表 solid-int 的同模式 CSV 对照。五次运行的作业 ID 与前述 165 次均不同。
