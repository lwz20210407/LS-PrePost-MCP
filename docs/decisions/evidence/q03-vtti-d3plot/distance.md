# 用公开的双节点测距表复核位移时程

[VTTI 原始档案](https://dataverse.vtti.vt.edu/citation?persistentId=doi:10.15787/VTT1/D9UA9N)采用 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。取 T2_Injury_Risk/TL5CMB2_last/THOR/results/ 中同一计算的 61 个 d3plot 成员和作者导出的 chestleft.csv。按原始文件目录核对 CRC32。只读作者的 lspost.cfile，确认测距节点 50129815 和 50108462 及对应导出文件。未执行原宏。

将这 61 个成员放在同一目录，path 指向首卷 d3plot。对同一对节点调用三次 extract_history。domain 为 node，entity_ids 按上面的顺序，units、time_units 均为 as_stored，native_check 为 false。X、Z 走 full，Y 走 compact 的 lspp_run_operation，operation 设为 extract_history，execution 保持 direct。三个 quantity 依次为 displacement_x、displacement_y 和 displacement_z。每次读同一计算的全部 60 个状态。

主机读取得到六条时程，共 360 个位移值。独立进程从原编号表查得节点位置 165643 和 144290，用原始初始坐标加位移，逐帧核对原始坐标，随后计算两点间的欧氏距离及其相对首帧的变化。原表的时间、距离和变化量按三位有效数字输出，60 行全部吻合。第 18 态距离最短，原表另列的最小变化量为 -26.30522919，与单精度复算吻合。双精度结果约为 -26.30522214。数值保留原始单位，未对齐其他数据库、重采样或平滑。

[可复核记录](external-distance.json)保留六条位移、作者表中的十进制字段以及输入与作业摘要。自动测试重建七份 CSV 并校验各自的 SHA-256，再逐时刻重算距离。此记录验证主机接口及独立对照。未测本机 LS-PrePost 版本，未调用求解器。
