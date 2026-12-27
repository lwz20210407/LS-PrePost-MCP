# THOR 公开碰撞模型的应力、删除单元与时程

[VTTI 车辆安全研究](https://safed.vtti.vt.edu/projects/implications-of-truck-platoons-for-roadside-and-vehicle-safety-hardware/)的[公开档案](https://dataverse.vtti.vt.edu/citation?persistentId=doi:10.15787/VTT1/D9UA9N)标为 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。选用 T2_Injury_Risk/TL5CMB2_last/THOR/results/ 内的 d3plot 和 d3plot01 至 d3plot60。原始 61 件合计 4,674,043,904 字节。独立解压三个压缩区段，核对卷目录中所有成员的 CRC32 和原件 SHA-256，不改数据。存储时间从 0 到 0.5899994373321533。保留文件的原始单位，不从标题推断单位制。

## 复测

把这 61 件单独放在同一目录。读取 [measurements.json](measurements.json) 的 jobs，各行按 arguments 原样补入 path 指向 d3plot。overview 用 result_info。末尾 H 及 beam、nodes、velocity 用 extract_history。末尾 S 用 extract_field。full 直接调工具，compact 经 lspp_run_operation 设 execution 为 direct。各请求都关闭原生对照。

| 核对项 | 观测 |
| --- | --- |
| 第 31 态第一存储点 | 实体 453,094 行、壳 105,862 行。分别核对 ID、存活标志及 3,353,736 个应力标量。两个域均含 ID 50071260，此处 sxx 分别为 0.0014295578002929688 和 0 |
| 第 60 态实体 | 存活 453,090 行，已删 4 行。两个掩码互补，2,718,564 个标量及对应标志均符合原记录 |
| 60 态时程 | 3 条梁轴力、3 条节点 X 向坐标变化、3 条节点 Z 向速度、6 条实体 sxx、2 条壳 sxx 共 1,020 行。逐项核对原始时间、数值及适用的存活标志 |
| 删除过程 | 实体 50090966 与 50107366 第 43 态首次删除，50097753 与 50097754 第 59 态首次删除。时程保留全部采样，删除后记录仅用于核对文件内容 |

独立进程只用定宽小端字读取几何、编号、状态和删除标记。节点坐标变化按当前坐标减初始坐标计算。第一存储点不推定为某个壳层。压缩包、状态、MCP 作业、导出物及原始对照的摘要分开保存。

## 同目录二进制库交叉核对

在单独保留的五个 binout 分片上直接读取 LSDA。MATSUM 的 ids 和 legend_ids 分别与 d3plot 的两张原始表前 499 项一致，参考列为完整置换。在 21 个时间戳完全相同的公共态，逐个核对 499 个编号的动能、内能，合计 20,958 值完全一致。同样核对 GLSTAT 的动能和内能共 42 值。四个共有时刻的三条 ELOUT 梁轴力共 12 值也一致。没有插值或近邻匹配。

保留两处不一致。GLSTAT 总能量与 d3plot 第四个状态字仅 1/21 个时刻数值相同，不能互换。NODOUT 的时钟只有起始时刻与 d3plot 完全相同，三条 X 坐标和 Z 速度都相符，但一条 X 位移与坐标差不符。另三对时间只有降到单精度才相同，单列诊断，未算入同刻比较。

## 编号冲突与失败记录

原编号区共 617 项，常规部件 499 项之后另有 118 项。27 至 30 在前后两段均出现，其余 22 个重复值只出现在尾段。原始 D35c 的清点请求失败。按 PID 29 筛选壳应力及读取部件动能也明确失败，未交付任何 CSV 或 NPZ。保留这些失败记录，不把表格对得上的现象当作一般部件筛选依据。

第一次梁时程采集在导入时遇到未预期的系统进程，由采集器中断，状态为 created，未计入上述观测。单独复现 CPython 的 Windows 版本查询后，仅为系统目录内的精确版本查询命令追加判定，再单独采集。这组证据限主机读取，不代表原生版本覆盖、同工况 SMP 对比或任务验收。
