# Q06.1 十二种数据库的实际读取记录

2026-12-28 依照 [验收条件](../../../../tasks.yaml) 逐库核对。样点数按单个请求计算，表中链接指向作业记录，链接文字给出文件内的 JSON Pointer。状态数是时间点数，样点数还计入同一时刻各实体的值。

| 数据库 | 请求分量 | 状态数 | 样点数 | 核对方式 | 记录位置 |
|---|---|---:|---:|---|---|
| GLSTAT | `sliding_interface_energy` | 1,000 | 1,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/0`](../q06-native-binout-refresh/binary-34b.json) |
| MATSUM | `x_momentum` | 1,000 | 2,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/1`](../q06-native-binout-refresh/binary-34b.json) |
| RCFORC | `y_force` | 1,000 | 2,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/3`](../q06-native-binout-refresh/binary-34b.json) |
| SECFORC | `z_force` | 3,200 | 3,200 | 五版原生对照 | [`/replays/14`](../q06-registered-replay/observations.json) |
| NODOUT | `x_displacement` | 1,000 | 2,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/2`](../q06-native-binout-refresh/binary-34b.json) |
| ELOUT | `axial` | 1,000 | 1,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/6`](../q06-native-binout-refresh/binary-34b.json) |
| SLEOUT | `friction_energy` | 1,000 | 3,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/5`](../q06-native-binout-refresh/binary-34b.json) |
| NODFOR | `z_force` | 501 | 316,131 | 蜂窝压溃，ASCII 两入口 | [`/profiles/full/0`](../q06-honeycomb-ascii/routing.json) |
| SPCFORC | `x_force` | 1,000 | 45,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/4`](../q06-native-binout-refresh/binary-34b.json) |
| RBDOUT | `z_velocity` | 101 | 101 | 蜂窝压溃，ASCII 两入口 | [`/profiles/full/3`](../q06-honeycomb-ascii/routing.json) |
| NCFORC | `y_force` | 138 | 276 | 五版原生对照 | [`/replays/4`](../q06-registered-replay/observations.json) |
| DEFORC | `resultant_moment` | 1,501 | 22,515 | 五版原生对照 | [`/replays/9`](../q06-registered-replay/observations.json) |

## 本轮复核

[螺栓连接 B](../q06-native-binout-refresh/recheck-34b.md) 的七种数据库和[蜂窝压溃](../q06-honeycomb-ascii/routing.md)的两种 ASCII 文件均在 `b946e7b5` 上复测。[接触节点、离散单元与截面](../q06-registered-replay/report.md)的三种数据库在 `c7e5663c` 上复测。表中原生作业均指向 4.14。其余四版的结果及拒绝原因见各报告。两项 ASCII 读取用独立脚本逐行比对，未调用原生程序。

## 刚体位移的原生对照

[冲孔翻边的全局 Y 位移](../q06-native-binout-refresh/rbdout-xy-d100.md)采用公开 binout 中的刚体 3。D99 先核对四版，D100 加入 4.14 后重新核对五版。每次核验全部 10,001 个时刻，保留两次原生 CSV 首行不符的反例。表中蜂窝压溃的 RBDOUT、NODFOR 仍按 ASCII 记录，节点组力的 binout 原生一致性尚缺对应实测。

## 先前记录

- [螺栓连接 B](../q06-native-binout-refresh/report.md) 的七项记录来自提交 `8efc07c`，逐项核对读取作业、原生作业与分量。上轮列出 4.14 的成功对照，其他版本的拒绝记录仍保留。
- [接触、离散单元和截面力](../q06-profile-binout/report.md) 沿用 `96193f8e` 的五版记录。本次与 `8efc07c` 核对了八个登记文件的 LF 摘要。原生作业见同文件的 `clean_replays`，索引 0–4、5–9、10–14 分别对应 NCFORC、DEFORC 和 SECFORC。各版本的截面力与未舍入原始值相比，最大值差 4.75990 × 10⁻⁷，最大时间差 9.53115 × 10⁻⁷。三库转为 float32 后均与存储列逐项一致。
- [蜂窝压溃](../q06-honeycomb-ascii/report.md) 的两项记录来自 `8efc07c`。按当时的索引比对 full 和 compact，独立作业的 CSV 摘要一致。[冲孔翻边](../q06-data4collar/report.md) 另有 RBDOUT 的 binout 原件逐状态核验。以上三项读取均未调用 LS-PrePost。

这些记录说明每库都有实际输入。Q06.3 仍需同工况单机原件与 MPP 合并结果对照，Q06.4 另按实际完成的 LS-PrePost 与 LASSO 对照核验。
