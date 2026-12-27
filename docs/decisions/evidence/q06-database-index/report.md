# Q06.1 十二种数据库的实际读取记录

2026-12-27 依照 [验收条件](../../../../tasks.yaml) 逐库核对。样点数按单个请求计算，表中链接指向作业记录，链接文字给出文件内的 JSON Pointer。状态数是时间点数，样点数还计入同一时刻各实体的值。

| 数据库 | 请求分量 | 状态数 | 样点数 | 核对方式 | 记录位置 |
|---|---|---:|---:|---|---|
| GLSTAT | `sliding_interface_energy` | 1,000 | 1,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/0`](../q06-native-binout-refresh/observations.json) |
| MATSUM | `x_momentum` | 1,000 | 2,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/1`](../q06-native-binout-refresh/observations.json) |
| RCFORC | `y_force` | 1,000 | 2,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/3`](../q06-native-binout-refresh/observations.json) |
| SECFORC | `z_force` | 3,200 | 3,200 | 五版原生对照 | [`/reference_cases/secforc`](../q06-profile-binout/observations.json) |
| NODOUT | `x_displacement` | 1,000 | 2,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/2`](../q06-native-binout-refresh/observations.json) |
| ELOUT | `axial` | 1,000 | 1,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/6`](../q06-native-binout-refresh/observations.json) |
| SLEOUT | `friction_energy` | 1,000 | 3,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/5`](../q06-native-binout-refresh/observations.json) |
| NODFOR | `z_force` | 501 | 316,131 | 蜂窝压溃，ASCII 两入口 | [`/profiles/full/0`](../q06-honeycomb-ascii/observations.json) |
| SPCFORC | `x_force` | 1,000 | 45,000 | Bolt B，4.14 原生对照 | [`/runs/8/observations/4`](../q06-native-binout-refresh/observations.json) |
| RBDOUT | `z_velocity` | 101 | 101 | 蜂窝压溃，ASCII 两入口 | [`/profiles/full/3`](../q06-honeycomb-ascii/observations.json) |
| NCFORC | `y_force` | 138 | 276 | 五版原生对照 | [`/reference_cases/ncforc`](../q06-profile-binout/observations.json) |
| DEFORC | `resultant_moment` | 1,501 | 22,515 | 五版原生对照 | [`/reference_cases/deforc`](../q06-profile-binout/observations.json) |

## 复核范围

- [螺栓连接 B](../q06-native-binout-refresh/report.md) 的七项记录来自提交 `8efc07c`，逐项核对读取作业、原生作业与分量。表中列出 4.14 的成功对照，其他版本的拒绝记录仍保留。
- [接触、离散单元和截面力](../q06-profile-binout/report.md) 沿用 `96193f8e` 的五版记录。本次与 `8efc07c` 核对了八个登记文件的 LF 摘要。原生作业见同文件的 `clean_replays`，索引 0–4、5–9、10–14 分别对应 NCFORC、DEFORC 和 SECFORC。各版本的截面力与未舍入原始值相比，最大值差 4.75990 × 10⁻⁷，最大时间差 9.53115 × 10⁻⁷。三库转为 float32 后均与存储列逐项一致。
- [蜂窝压溃](../q06-honeycomb-ascii/report.md) 的两项记录来自 `8efc07c`。按同一索引比对 full 和 compact，独立作业的 CSV 摘要一致。[冲孔翻边](../q06-data4collar/report.md) 另有 RBDOUT 的 binout 原件逐状态核验。以上三项读取均未调用 LS-PrePost。

这些记录说明每库都有实际输入。Q06.3 仍需同工况单机原件与 MPP 合并结果对照，Q06.4 另按实际完成的 LS-PrePost 与 LASSO 对照核验。
