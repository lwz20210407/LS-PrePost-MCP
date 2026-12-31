# THOR 碰撞模型的梁载荷与时钟

[VTTI 的重型车辆安全项目](https://safed.vtti.vt.edu/projects/implications-of-truck-platoons-for-roadside-and-vehicle-safety-hardware/)发布了[本组公开结果](https://dataverse.vtti.vt.edu/citation?persistentId=doi:10.15787/VTT1/D9UA9N)。数据集标注 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。使用路径 T2_Injury_Risk/TL5CMB2_last/THOR/results/ 下五个 binout 分片 0000、0001、0002、0003、0009。对照原始分卷目录、压缩数据各区间 SHA-256 和每个解压成员的 CRC32，原件摘要见[复核数据](thor.json)。

## 复现方法

把五个原文件放在同一目录。full 直接调用 extract_database。compact 通过 lspp_run_operation 选择同一操作，execution 设为 direct。path 均指向 binout0000，units 和 time_units 均设为 as_stored，native_check 为 false。各行按表中顺序填写 entity_ids。梁分量的数据库是 elout，分支是 beam。时钟的数据库是 rwforc，分支是 transducer。

| 分量 | 请求的 ID | 每个入口的行数 | 非零行数 |
| --- | --- | ---: | ---: |
| axial | 50000008, 50000002, 50000000 | 22,809 | 22,806 |
| shear_s | 50000008, 50000002 | 15,206 | 15,204 |
| shear_t | 50000008, 50000002 | 15,206 | 15,204 |
| moment_s | 50000008, 50000002 | 15,206 | 0 |
| cycle | 不传 | 7,603 | 7,603 |

## 核对边界

两个入口各检查 76,030 行。独立进程在未加载 MCP 的条件下直接读 LSDA 状态目录，检查梁的 7,603 张编号表，每张包含 9 个 ID，再按请求顺序提取所选列。原始编号表与图例和材料编号逐态一致。该分支没有 metadata/ids，保留状态内的实际编号。时钟分支没有 metadata，仅存时间与循环数。所有返回的时间、编号及数值与直接读取的结果一致，两入口对应 CSV 也逐字节相同。

两个入口另用 ID 50000009 请求轴力，都返回明确的编号不存在错误，未交付 CSV。这组只验证已存数据的主机读取。沿 s 轴的弯矩全为零，仍缺非零弯矩的对照。没有运行求解器、原生读数或同工况 SMP 对比。
