# 梁轴力与 S 向弯矩的原生核验

[公开 Bolt B 试件](../q06-native-binout/report.md)将梁 1000000 的结果保存在 `binout0004` 的 `elout/beam` 中。取出轴力前要核对每一帧的梁编号。这个试件共 1,000 帧，每帧只记录一根梁。编号变化、状态缺失和重复曲线都会导致核验失败。

## 读取梁轴力

把原始四个分片放在同一读取目录，向 full 入口的 `extract_database` 传入以下参数。compact 入口支持相同的直接调用。

~~~json
{
  "path": "D:/work/bolt/binout0007",
  "database": "elout",
  "branch": "beam",
  "component": "axial",
  "units": "as_stored",
  "time_units": "as_stored",
  "native_check": true
}
~~~

将 `component` 改成 `moment_s` 可获得 S 向弯矩。这里保留原始单位和局部方向。4.10.11 至 4.13 的这两种请求走原生 XY 导出，`data.native_comparison` 会返回 `owner`、`beam_id` 和 `beam_id_states`。本例的值分别是 `binout0004`、`1000000` 和 `1000`。4.14 的交叉核对沿用 SCLBinout。

| 分量 | 每版非零值 | 第 38 帧的存储值 | 四版中最大绝对误差上界 |
|---|---:|---:|---:|
| axial | 999 | 5.32428074 | 4.991e-10 |
| moment_s | 999 | 7.15255737e-7 | 4.981e-11 |

四版共 8 个独立 MCP 请求，各 1,000 个状态，最大时间绝对误差小于 4.979e-11。4.11 使用 compact，其他三版使用 full。原始文件、主机表和 LS-PrePost 原生表逐行对齐，没有插值和单位换算。

## 保留的反例

4.13 的私有桌面录制出现两次失败。第一次，界面显示已选 Force/Moment，分量列表仍是三个应力分量，脚本停止。第二次，列表更新为梁的六种内力与力矩，录制命令却把分支写成 `elout/(null)`，未打开曲线窗口。两次均没有生成可比对的曲线。

实际文件只有 `elout/beam` 一个 ELOUT 子分支。沿用界面记录的梁编号和分量，以实际分支记录的原生命令，在四个版本均导出了 `axial @ 1000000` 与 `moment_s @ 1000000`。[本轮回执](elout-xy-d94.json)分列两次失败、控件读取、8 次命令诊断及 8 次正式 MCP 实测。只覆盖上述单梁布局，不推广到积分点应力、其他梁分量、多梁或编号随状态变化的文件。

## 原五版请求的逐项对照

[D56 的 75 次原始请求](binary-56.json)保留 51 次成功和 24 次拒绝。每个后续实测都按旧作业编号、安装程序和配置指纹、数据库、分量及原主机 CSV 散列与对应拒绝关联。三个后续批次的对应请求互不重复。

| 后续实测 | 原始请求内容 | 每版请求 | 对应四版请求 | 对应原始点数 |
|---|---|---:|---:|---:|
| [SPCFORC](spcforc-xy-d90.md) | 45 个节点的 x_force，2 个节点的 x_moment | 2 | 8 | 188,000 |
| [RCFORC](rcforc-xy-d93.md) | 接触 2 两侧的 y_force、x_moment | 2 | 8 | 16,000 |
| [ELOUT](elout-xy-d94.json) | 梁 1000000 的 axial、moment_s | 2 | 8 | 8,000 |

这 24 个原先被拒绝的请求都有新的原生验证记录，共 212,000 个点。D90 另测的 QD-CAE 非零力矩不属于这张表。原来的 51 次成功与这 24 次新验证分别来自不同代码版本，不能记为同一版本全矩阵重跑。

原矩阵涉及 GLSTAT、MATSUM、NODOUT、SLEOUT、SPCFORC、RCFORC、ELOUT 七类数据库的指定列。它不涵盖 SECFORC、NODFOR、RBDOUT、NCFORC、DEFORC 的同等五版矩阵，也未证明同一工况的 SMP 与 MPP 等价。其他数据库已有的文件读数和独立对照另列。
