# Q06 车辆碰撞的分片时程与无元数据状态

输入来自 VTTI 的 [Implications of Truck Platoons for Roadside and Vehicle Safety Hardware](https://dataverse.vtti.vt.edu/citation?persistentId=doi:10.15787/VTT1/D9UA9N)，发布于 2019 年 11 月 5 日，使用 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。归档路径为 \`T2_Injury_Risk/TL5CMB2_last/Hyrbid-III/results/\`，保留原文件名拼写。四个 binout 原件以 0000、0001、0003 和 0025 结尾。按分卷索引取出四个完整文件，重验各成员 CRC32 和文件 SHA-256。[数值与来源记录](observations.json)包括取样范围、成员校验和、作业及输出摘要。这里没有下载或校验整个 16.7 GB 压缩包。

原始 RWFORC 有 forces 和 transducer 两个分支。后者有 6,945 个状态，每个仅有 time 和 cycle 字段，未写入 metadata 目录。首次在提交 \`455b0de94d1d8b710aef1577393015beb697bf86\` 上清点得到 6,958 项，其中 6,945 项是错误列出的逐态目录。完整与精简 MCP 均无法按分支提取 cycle。两次对缺失的 x_force 也误报了分支不存在。

在干净提交 \`65c6664aa31bd18ea0d82a476e1b49158b7da6cd\` 上，低层 LSDA 目录与主机都确认 14 个分支。两种 MCP 配置均读到 6,945 行 cycle，从 1 至 1,388,945。请求未存储的 x_force 时两种配置均报告缺失分量，不交付 CSV。目录名相似且实际包含子分支的场景、跨分片重复时刻、无 metadata 的非零载荷和不完整的时钟另由[离线测试](../../../../tests/test_binout_state_branches.py)检查。

| 测量分支 | 分量与编号 | 每种配置的新记录行数 |
|---|---|---:|
| RWFORC/transducer | cycle | 6,945 |
| RWFORC/forces | normal_force，1 | 6,945 |
| DEFORC | resultant_force，52500010 | 695 |
| SECFORC | z_force，50500001、50100001 | 13,890 |
| SECFORC | y_moment，50800003 | 6,945 |
| SECFORC | x_centroid，50100001 | 6,945 |
| RCFORC | z_force，50 的两个接触侧 | 13,890 |
| JNTFORC/joints | resultant_moment，50100001 | 695 |
| JNTFORC/type0 | phi_degrees，50800002、50700002 | 1,390 |
| JNTFORC/type1 | joint_energy，50100002 | 695 |

每次使用 \`binout0000\` 作为入口，按实存分片取值。对比程序独立使用 Lsda 的底层符号表读取每个原始列，逐行比较时间、实体、侧和数值，避免调用生产曲线读取器。旧版两配置共比较 104,180 行，新版共比较 118,070 行。旧版已成功的九个请求在两次复验中的 CSV 均逐字节一致。最后一行仅覆盖实存零能量。

复现时按以上路径解压四个分片到同一目录。full 调用 \`extract_database\`，compact 通过 \`lspp_run_operation\` 指定同一操作和 \`execution=direct\`。例如请求时钟时将 path 指向 binout0000，传入 \`database=rwforc\`、\`branch=transducer\`、\`component=cycle\`、\`units=as_stored\`、\`time_units=as_stored\` 及 \`native_check=false\`。需要实体时以表中顺序提供 entity_ids。未推断时间单位或空间基底。以上是主机读取，未启动原生程序或求解器。数据集中没有可用于同工况核对的 SMP 输出。
