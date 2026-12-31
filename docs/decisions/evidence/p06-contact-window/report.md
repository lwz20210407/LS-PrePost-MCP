# P06　局部接触面在平移前后的几何核对

[示例](../../../../examples/workflows/contact_window.py)用于回答一个局部问题。指定弹体或球的部件号、靶板部件号、初始位置的外表面质心框和若干平移，比较同一批从节点的几何穿透候选。所有长度均用模型坐标，不推断单位。

先调用 `check_model(contact_geometry={...})` 保留原接触的覆盖状况。再用 `create_entities` 在独立副本中增加一个诊断接触，A 侧为按质心选出的实体外表 Segment 集，B 侧为目标部件。原接触仍在。每一次 `mesh_ops` 从这个参考副本重新平移整个 A 部件，保留平移前副本。逐份复核 MCP 作业、输入与产物摘要、原有非节点卡、单元连接、全部节点坐标及新增接触的两侧和摩擦系数。几何检查只读取模型，脚本不自动修复穿透。

**新增诊断接触可能和原接触重叠。副本仅供几何诊断，请勿提交求解。** 这是主机 L1 验证，未启动求解器或 LS-PrePost。原生 Contact Check 对照仍待完成。

## 怎样解读计数

- `source_contacts` 报告原件，`whole_copy` 报告含追加接触的整份副本。覆盖不全时总数 `candidate_count` 为空。此时 `candidates_observed` 只统计已观察到的候选，不能据此排除其他穿透。
- `local` 仅报告追加接触。它必须同时匹配文件、关键字、行号、A 侧 Segment 集、B 侧 Part 和面数。所有从节点都要完成近邻检查。缺失、候选截断、编号错位、目标面不属该 Part 或深度与容差不符时，停止发布最终 `contact.json`。本机保留已完成的作业与诊断副本。
- 只支持普通单文件关键字，最大 32 MiB，最多 100,000 个节点，标准实体和壳。A 侧为独立实体部件，选区为 1 至 5,000 个外表面。与其他部件共享节点时拒绝平移。B 侧为实体或采用均匀正厚度的壳。一次显式指定 1 至 10 组非零位移。现有 `check_model` 的几何预算继续生效，未上调上限。
- 每个位置独立检查。壳以截面 T1 近似厚度，Segment 集按零厚度处理。这里只估算 A 至 B 的初始几何，不考虑接触缩放、激活、侵蚀和连续运动路径。

## 两个公开模型

[脱敏记录](observations.json)包含输入来源与摘要、客户端摘要、调用参数、八个成功生成的副本、候选用户编号、主面节点和远场拒绝样例。Windows 主机通过 stdio MCP 运行，服务端从干净的 `c2c26ff3e1dbb299c0ad536a7e4790727daa1249` 启动，客户端和测试位于独立目录。模型、派生副本、日志和机器路径未入库。

### [Contact Eroding II](https://lsdyna.synopsys.com/contact-eroding-ii/)

原件有 7,668 个节点、5,664 个实体。原侵蚀面面接触在整模展开前估算需要 135,936 个从节点位置，超过 100,000 的上限，返回 `missing`。局部新增同类接触，保留整模单元，选出 16 个面、27 个不同的从节点，平移 PID 1 的全部 2,586 个节点。PID 2 的靶板有 2,380 个外表面。

| 平移量 (x, y, z) | 局部候选节点和深度 |
|---|---|
| (0, 0, 0) | 无 |
| (0, 0, −0.03) | 13 为 0.00056723 |
| (0, 0.1, −0.03) | 10 为 0.026719092，19 为 0.01693255，13 为 0.00056723 |
| (0, 0.1, 0.03) | 无 |

按源文件固定列独立复算。靶板最高点为 z = 0，最小 y = 0，弹体最低点初始 z = 0.003280908。只沿 z 下移时，10 和 19 虽低于板顶，y 均小于零，位于板边界外。增加 y 位移后，两点进入板面范围。每个命中点的投影均落在记录的顶面四边形内，顶面距离小于对应侧面距离，深度等于移动后 z 坐标的相反数。

另一反例沿 z 正方向移 100。客户端退出码 1，未发布最终报告。对该作业副本单独复读，27 个从节点全部未进入近场搜索，不能计为零穿透。

### [Ball Impact on Plate](https://github.com/jesuscastellano95-max/LS-DYNA-FEM-Portfolio/blob/5a801b05d653b88829b6921683c5ce296ddc3138/01_Ball_Impact_on_Plate/model/ball_impact_plate.k)

原件有 17,552 个节点、7,000 个实体、10,000 个壳。原接触带 `_ID` 后缀，当前几何估算器未覆盖。追加自动面面接触后，球底 4 个面、9 个节点进入局部检查。每次平移 PID 2 的全部 7,351 个节点。板的 PID 为 1，中面 z = 0，厚度 0.1。各投影都在板内，手算候选深度取 0.05 减去 z 坐标绝对值，结果须大于容差。

| z 方向位移 | 局部候选 |
|---|---|
| 0 | 无 |
| −4.98 | 14281，深度 0.03 |
| −5.03 | 14281，深度 0.02，已到中面另一侧 |
| −5.29129 | 14268、14280、14282、16889，深度均约 0.05 |

两个样例都另按固定列重读节点和单元，按实体面共享次数独立提取外表与质心框，复核完整 Segment 集、候选所属主面和所有节点坐标。八份副本的坐标最大绝对误差小于 4×10⁻¹⁵。两例原接触各有一项未评估，每份副本都只评估了新增的一项。不能从局部零候选推出整模无穿透。

## 复现

将 `$projectile` 和 `$ball` 设为上述公开原件的本地路径，按记录核验输入 SHA-256。设置 `$work` 作为临时目录，各次输出使用尚未创建的子目录。若设置了 `LSPP_ALLOWED_ROOTS`，应包含输入目录。需要 MCP 和 PyDyna 主机依赖。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
python -B -m examples.workflows.contact_window --model $projectile --slave 1 --master 2 --box 8.5 -1 -1 10 1 .13 --move 0 0 -.03 --move 0 .1 -.03 --move 0 .1 .03 --recipe eroding_surface_to_surface --friction 0 --profile full --output "$work/projectile"
python -B -m examples.workflows.contact_window --model $ball --slave 2 --master 1 --box -5 -5 4 5 5 5.5 --move 0 0 -4.98 --move 0 0 -5.03 --move 0 0 -5.29129 --recipe automatic_surface_to_surface --friction .2 --profile compact --output "$work/ball"
python -B -m examples.workflows.contact_window --model $projectile --slave 1 --master 2 --box 8.5 -1 -1 10 1 .13 --move 0 0 100 --recipe eroding_surface_to_surface --friction 0 --profile compact --output "$work/far"
python -B -m pytest -q tests/test_contact_window.py tests/test_contact_window_evidence.py
```

[工作流测试](../../../../tests/test_contact_window.py)覆盖独立移动、共享节点、完整零结果、截断、错面、错号及产物篡改。另有[记录一致性核对](../../../../tests/test_contact_window_evidence.py)。报告含作业号，复现时请核对原件摘要、覆盖状态、局部候选、坐标误差和主面身份。
