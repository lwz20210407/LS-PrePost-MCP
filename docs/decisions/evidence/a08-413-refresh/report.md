# A08 在统一源码上复验 30 份 4.13 配方

在干净提交 `c7e5663c553718f81328e42108cf388ac7cf07bf` 上，LS-PrePost 4.13.0.1 逐项完成了 30 份配方的原生断言。25 项使用关键词模型与基础夹具，另 5 项使用同一组 23 卷 d3plot。两组分别在新建的非交互桌面串行运行。

## 来源和运行边界

[早期九批记录](../a08-413/report.md)中有 19 份配方缺 Git 身份，7 份来自有本地改动的工作树。原档和[历史源码核查](../a08-413-source-review/report.md)均保留。下表只计本轮。[原始作业索引](observations.json)按配方名列出测试节点、实际参数、输入、预期拒绝、原生起止时间、完成标记、产物与回执摘要。作业列给出默认入口成功作业 ID 的前八位。CSV 行数不含表头。

第一次收集的 25 项和 5 项均为 `not_run`。写回整份进程环境时丢失了 Git 所需的空值，内层 Git 命令退出 128。pytest 在原生执行前退出 4，原始 Git 字段保留空值。这次没有发出原生作业。控制器改为只设置临时目录和配置路径，新建目录重新收集并执行。两次正式收集的 HEAD、空补丁、干净状态及 1,180 份文件快照均匹配。快照 SHA256 为 `82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067`。

| 配方 | 文件版本 | 本轮作业 | 节点 / 单元 / 状态 | 预期产物与实测行数 | 核对内容 | L2 断言 |
| --- | --- | --- | --- | --- | --- | --- |
| `box_mesh` | 4.13.0.1 | [b7bd8dcc](observations.json) | 8 / 1 / 1 | `box.k` | 边长 2、3、4，八角点和一个实体，重开一致 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `translate_nodes` | 4.13.0.1 | [27562222](observations.json) | 8 / 3 / 1 | `translated.k` | 节点 11、79 分别移到 (1,2,3)、(4,3,3)，重开一致 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `snapshot` | 4.13.0.1 | [8eb9a501](observations.json) | 8 / 3 / 1 | `image.png` | 3300 × 2550，RGB 非单色 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `model_inventory` | 4.13.0.1 | [7e32f3e9](observations.json) | 8 / 3 / 1 | `inventory.json` | 8 节点、3 单元、1 态、2 部件 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `node_coordinates` | 4.13.0.1 | [a4f52826](observations.json) | 8 / 3 / 1 | `nodes.csv`（8） | 8 个用户 ID 的 XYZ 与逐行坐标和 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `mesh_bounds` | 4.13.0.1 | [9e0059f9](observations.json) | 4 / 1 / 1 | `bounds.csv`（1） | 4 节点，范围 (0,2,3) 至 (1,3,3) | [test_measurement_recipe](../../../../tests/test_measure_recipes_native.py) |
| `node_distance` | 4.13.0.1 | [164df5bc](observations.json) | 4 / 1 / 1 | `distance.csv`（1） | 137 到 11 的差为 (−1,−1,0)，距离 √2 | [test_measurement_recipe](../../../../tests/test_measure_recipes_native.py) |
| `node_angle` | 4.13.0.1 | [93187d04](observations.json) | 7 / 5 / 1 | `node_angle.csv`（1） | 11、23、37 三点在 23 处夹角 45° | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `point_plane_distance` | 4.13.0.1 | [cfc544a7](observations.json) | 7 / 5 / 1 | `point_plane_distance.csv`（1） | 节点 41 有向距离 5，垂足 (10,−2,5) | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `tetra_signed_volume` | 4.13.0.1 | [c2d6ea6e](observations.json) | 7 / 5 / 1 | `tetra_signed_volume.csv`（1） | 11、23、37、41 的有向体积 125/6 | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `triangle_normal` | 4.13.0.1 | [5b3473b1](observations.json) | 7 / 5 / 1 | `triangle_normal.csv`（1） | 法向 (0.8,−0.6,0)，面积 12.5 | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `part_bounds` | 4.13.0.1 | [e387c60d](observations.json) | 6 / 2 / 1 | `part_bounds.csv`（1） | 部件 7 有 4 个节点，跨度 (1,1,0) | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `part_set_summary` | 4.13.0.1 | [b6fda9f5](observations.json) | 6 / 2 / 1 | `part_set.csv`（2） | 部件集 31 含 7 和 9，各有一个壳 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_set_stats` | 4.13.0.1 | [24b94a80](observations.json) | 6 / 2 / 1 | `node_set.csv`（1）、`nodes.csv`（4） | 节点集 31 的重心 (−0.5,0.5,2)，成员 11、23、37、41 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_set_overlap` | 4.13.0.1 | [4d761a87](observations.json) | 6 / 2 / 1 | `overlap.csv`（1） | 31 与 35 交集 2，合并后 6，各自独有 2 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `shell_set_members` | 4.13.0.1 | [a76960b6](observations.json) | 6 / 2 / 1 | `shell_set.csv`（2） | 壳集 31 的 105、207 分属部件 7、9 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_part_nearest` | 4.13.0.1 | [fad90723](observations.json) | 6 / 2 / 1 | `node_part_nearest.csv`（1） | 节点 11 到部件 9 的最近节点 23，距离 1 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `part_joint_nodes` | 4.13.0.1 | [b4f77f6c](observations.json) | 6 / 2 / 1 | `part_joint_nodes.csv`（6） | 7 与 9 共用节点 23 和 37 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `part_connectivity` | 4.13.0.1 | [0a841920](observations.json) | 6 / 2 / 1 | `connectivity.csv`（1） | 部件 9 的壳 207 按序连接 23、53、67、37 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `part_node_valence` | 4.13.0.1 | [e0bbf11c](observations.json) | 6 / 2 / 1 | `part_node_valence.csv`（4） | 部件 9 的四个节点各关联一个单元 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `shell_edge_metrics` | 4.13.0.1 | [830cda58](observations.json) | 6 / 2 / 1 | `shell_edge_metrics.csv`（1） | 壳 105 四边各长 1，周长 4 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `shell_corner_quality` | 4.13.0.1 | [e1bb0ba9](observations.json) | 17 / 10 / 1 | `shell_corner_quality.csv`（9） | 最小缩放雅可比 −0.8，1 个非正值 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_edge_topology` | 4.13.0.1 | [35216ec0](observations.json) | 17 / 10 / 1 | `shell_edge_topology.csv`（20） | 14 条自由边、4 条非流形边、1 条方向冲突边 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_face_duplicates` | 4.13.0.1 | [1e171158](observations.json) | 17 / 10 / 1 | `shell_face_duplicates.csv`（9） | 1 组重复面，2 个多余面，1 个反向面 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_warpage` | 4.13.0.1 | [785e32fe](observations.json) | 17 / 10 / 1 | `shell_warpage.csv`（9） | 5 个四边形，最大翘曲角 180° | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `gauge_strain` | 4.13.0.1 | [ad9f64e1](observations.json) | 106 / 32 / 22 | `gauge_strain.csv`（1） | 节点 1、5 的工程应变约 −0.0436481 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `joint_angle_change` | 4.13.0.1 | [e2e3172e](observations.json) | 106 / 32 / 22 | `joint_angle_change.csv`（1） | 节点 1、9、5 夹角变化约 −9.66487° | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_motion` | 4.13.0.1 | [fe6de926](observations.json) | 106 / 32 / 22 | `node_motion.csv`（1） | 节点 8 两态间位移模约 15.36381 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_travel` | 4.13.0.1 | [9abf73a6](observations.json) | 106 / 32 / 22 | `node_travel.csv`（1） | 节点 8 路径长约 15.42744，最大步终态 17 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_speed_peak` | 4.13.0.1 | [33dfe3f4](observations.json) | 106 / 32 / 22 | `node_speed_peak.csv`（1） | 节点 5 在第 17 态速度模约 205.03280 | [test_motion_native](../../../../tests/test_motion_recipes.py) |

## 判据和限制

| 入口 | 原生正例 | 预期拒绝 | 重开 |
| --- | ---: | ---: | ---: |
| `c= -nographics` | 30 | 25 | 2 |
| `runc=` | 23 | 23 | 0 |

有 15 项使用的 `points.k`、`plate.k`、`panels.k`、`shells.k` 在本轮 Windows 检出时使用 CRLF，早期对应记录使用 LF。两轮原始输入摘要均保留。复核逐个比对原生输入字节，另从四份模型按两种换行方式分别重建原始摘要。其余 15 项的输入摘要或无输入状态与早期记录一致。

103 次作业的时间段无重叠。每次核对独立 Windows Job、配置副本、命令、版本和诊断。48 次预期拒绝中进程均正常退出，但指定产物没有生成，配方状态保留 `failed`。默认正例共 27 份 CSV、90 行，另有 1 份 JSON、2 份关键词模型和 1 张图片。CSV 与 JSON 对照原档字节摘要，关键词模型核对节点和重开计数，图片核对尺寸及颜色变化。

原生工作目录中 3,360 份文件在独立复核前后摘要相同。[离线回归](../../../../tests/test_recipe_413_refresh.py)绑定 30 份定义、30 份模板、6 个原生断言文件和 32 份相关源码及工具。另可运行[历史回归](../../../../tests/test_recipe_413_evidence.py)核对调用参数与程序。输入参见[基础模型](../a08-base-recheck/report.md)、[几何量](../a08-geometry/observations.csv)、[部件与集合](../a08-part-sets/native.json)及[运动量模型](../a08-motion/sources.json)。本轮沿用源模型单位，未启动求解器。

本轮仅验证表中所列的版本和入口。基础组的 5 项和小板量测的 2 项都只使用了默认入口。`snapshot` 的旧 `runc=` 异常和两项小板量测未测试的 `runc=` 均保留，4.14 的 23 个已知失败仍按[原版本门禁](../a08-414/report.md)处理。30 份配方的实测不替代旧模板迁移的单独核对，见[原宽度对照](../a08-legacy-width/report.md)。
