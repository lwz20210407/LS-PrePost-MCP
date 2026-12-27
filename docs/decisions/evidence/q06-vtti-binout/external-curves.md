# 与原作者导出的三条力和力矩曲线逐项核对

[VTTI 公开档案](https://dataverse.vtti.vt.edu/citation?persistentId=doi:10.15787/VTT1/D9UA9N)采用 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。本次对照的数据均位于 T2_Injury_Risk/TL5CMB2_last/THOR/results/。同一目录提供了五个 binout 分片、作者保存的 lspost.cfile 和三份 LS-PrePost 导出表。按原始压缩包目录核对每个成员的 CRC32 和 SHA-256。只读命令文本，未执行原宏。两张 joints 曲线表头相同，借助对应 plot 和 savefile 两行确认分量。[逐项记录](external-curves.json)只保留归一化后的输入文件名和行号。

| 文件 | 数据库及分支 | 分量 | 实体 ID | 非零行 | 以原表十进制值为准的最大绝对差 |
| --- | --- | --- | ---: | ---: | ---: |
| necktensile.csv | jntforc/joints | z_force | 50000000 | 760 | 4.84375e-8 |
| neckmoment.csv | jntforc/joints | y_moment | 50000000 | 760 | 3.75e-7 |
| fright.csv | deforc | z_force | 50524359 | 761 | 5e-9 |

复测时单独放置原始 binout0000、0001、0002、0003、0009。full 直接调用 extract_database。compact 调用 lspp_run_operation，operation 设为 extract_database，execution 设为 direct。path 指向 binout0000。按表设置 database、component 及单个 entity_ids。前两项指定 branch 为 joints，最后一项省略 branch。units 与 time_units 均为 as_stored，native_check 为 false。

独立进程通过 LSDA 的 metadata/ids 定位列并逐态读取。三条曲线各 761 行。两个 MCP 入口的 CSV 逐字节相同，时间、编号及数值逐项与原始二进制存储一致。对照作者的 XY 表时，把原始单精度值按每个十进制字段的末位四舍五入，2,283 对时间和值完全匹配。反向还原成单精度也逐位一致。零值和正负值均参与核对，未做重采样、单位换算或平滑。

本证据只覆盖原作者保存的 XY 文件与这次主机读取。作者使用的 LS-PrePost 具体版本未核实，不能据此确认本机五版原生兼容性。
