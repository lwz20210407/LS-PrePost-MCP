# A08 命令路径绑定更新后的 4.13 回归

冻结提交 `e5aca87b5f30f8562d28b7f3325c7941bed38cda`，在两个新建的非交互桌面上先后实跑 25 份基础配方和 5 份运动量配方。LS-PrePost 4.13.0.1 上 30 份配方均满足各自的原生断言。运动量组使用同一套 23 卷 d3plot。

与[上次调度回归](../a08-413-contact-discovery/report.md)相比，98 个受检文件中，`knowledge_index.py`、`native/commands.py`、`script_tools.py` 和 `service.py` 发生变化。两组分别核对 1,326 份输入文件、Git 提交和空差异。两组文件快照均为 `0fa8c9ce5807e8bc80268cfb03feeb1fa90c4ab595feb389c667077fee8f440d`。保留前几轮的预检拒绝记录和[更早的源码核查](../a08-413-source-review/report.md)。

[作业索引](observations.json)记录每项配方的模式、参数、输入、计数和产物摘要。下表用默认入口成功作业号的前八位定位原始回执，CSV 行数不含表头。

| 配方 | 文件版本 | 本轮作业 | 节点 / 单元 / 状态 | 预期产物与实测行数 | 核对内容 | L2 断言 |
| --- | --- | --- | --- | --- | --- | --- |
| `box_mesh` | 4.13.0.1 | [80f3c0c0](observations.json) | 8 / 1 / 1 | `box.k` | 边长 2、3、4，八角点和一个实体，重开一致 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `translate_nodes` | 4.13.0.1 | [d89e8e50](observations.json) | 8 / 3 / 1 | `translated.k` | 节点 11、79 分别移到 (1,2,3)、(4,3,3)，重开一致 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `snapshot` | 4.13.0.1 | [19b167e2](observations.json) | 8 / 3 / 1 | `image.png` | 3300 × 2550，RGB 非单色 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `model_inventory` | 4.13.0.1 | [649deb74](observations.json) | 8 / 3 / 1 | `inventory.json` | 8 节点、3 单元、1 态、2 部件 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `node_coordinates` | 4.13.0.1 | [308133e0](observations.json) | 8 / 3 / 1 | `nodes.csv`（8） | 8 个用户 ID 的 XYZ 与逐行坐标和 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `mesh_bounds` | 4.13.0.1 | [5a3d753e](observations.json) | 4 / 1 / 1 | `bounds.csv`（1） | 4 节点，范围 (0,2,3) 至 (1,3,3) | [test_measurement_recipe](../../../../tests/test_measure_recipes_native.py) |
| `node_distance` | 4.13.0.1 | [e26a2bcc](observations.json) | 4 / 1 / 1 | `distance.csv`（1） | 137 到 11 的差为 (−1,−1,0)，距离 √2 | [test_measurement_recipe](../../../../tests/test_measure_recipes_native.py) |
| `node_angle` | 4.13.0.1 | [0a3662c1](observations.json) | 7 / 5 / 1 | `node_angle.csv`（1） | 11、23、37 三点在 23 处夹角 45° | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `point_plane_distance` | 4.13.0.1 | [011571ee](observations.json) | 7 / 5 / 1 | `point_plane_distance.csv`（1） | 节点 41 有向距离 5，垂足 (10,−2,5) | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `tetra_signed_volume` | 4.13.0.1 | [1030567f](observations.json) | 7 / 5 / 1 | `tetra_signed_volume.csv`（1） | 11、23、37、41 的有向体积 125/6 | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `triangle_normal` | 4.13.0.1 | [3ba919f9](observations.json) | 7 / 5 / 1 | `triangle_normal.csv`（1） | 法向 (0.8,−0.6,0)，面积 12.5 | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `part_bounds` | 4.13.0.1 | [37d355ad](observations.json) | 6 / 2 / 1 | `part_bounds.csv`（1） | 部件 7 有 4 个节点，跨度 (1,1,0) | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `part_set_summary` | 4.13.0.1 | [ee485e2a](observations.json) | 6 / 2 / 1 | `part_set.csv`（2） | 部件集 31 含 7 和 9，各有一个壳 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_set_stats` | 4.13.0.1 | [867e248c](observations.json) | 6 / 2 / 1 | `node_set.csv`（1）、`nodes.csv`（4） | 节点集 31 的重心 (−0.5,0.5,2)，成员 11、23、37、41 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_set_overlap` | 4.13.0.1 | [2a4813e5](observations.json) | 6 / 2 / 1 | `overlap.csv`（1） | 31 与 35 交集 2，合并后 6，各自独有 2 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `shell_set_members` | 4.13.0.1 | [b7c8130d](observations.json) | 6 / 2 / 1 | `shell_set.csv`（2） | 壳集 31 的 105、207 分属部件 7、9 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_part_nearest` | 4.13.0.1 | [b286feeb](observations.json) | 6 / 2 / 1 | `node_part_nearest.csv`（1） | 节点 11 到部件 9 的最近节点 23，距离 1 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `part_joint_nodes` | 4.13.0.1 | [0a550c43](observations.json) | 6 / 2 / 1 | `part_joint_nodes.csv`（6） | 7 与 9 共用节点 23 和 37 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `part_connectivity` | 4.13.0.1 | [6c553274](observations.json) | 6 / 2 / 1 | `connectivity.csv`（1） | 部件 9 的壳 207 按序连接 23、53、67、37 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `part_node_valence` | 4.13.0.1 | [3cb86552](observations.json) | 6 / 2 / 1 | `part_node_valence.csv`（4） | 部件 9 的四个节点各关联一个单元 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `shell_edge_metrics` | 4.13.0.1 | [7c2a9025](observations.json) | 6 / 2 / 1 | `shell_edge_metrics.csv`（1） | 壳 105 四边各长 1，周长 4 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `shell_corner_quality` | 4.13.0.1 | [3f7cb954](observations.json) | 17 / 10 / 1 | `shell_corner_quality.csv`（9） | 最小缩放雅可比 −0.8，1 个非正值 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_edge_topology` | 4.13.0.1 | [ce69d2a6](observations.json) | 17 / 10 / 1 | `shell_edge_topology.csv`（20） | 14 条自由边、4 条非流形边、1 条方向冲突边 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_face_duplicates` | 4.13.0.1 | [61164fdf](observations.json) | 17 / 10 / 1 | `shell_face_duplicates.csv`（9） | 1 组重复面，2 个多余面，1 个反向面 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_warpage` | 4.13.0.1 | [4d18be37](observations.json) | 17 / 10 / 1 | `shell_warpage.csv`（9） | 5 个四边形，最大翘曲角 180° | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `gauge_strain` | 4.13.0.1 | [65f0d78f](observations.json) | 106 / 32 / 22 | `gauge_strain.csv`（1） | 节点 1、5 的工程应变约 −0.0436481 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `joint_angle_change` | 4.13.0.1 | [c61d9296](observations.json) | 106 / 32 / 22 | `joint_angle_change.csv`（1） | 节点 1、9、5 夹角变化约 −9.66487° | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_motion` | 4.13.0.1 | [0def15e9](observations.json) | 106 / 32 / 22 | `node_motion.csv`（1） | 节点 8 两态间位移模约 15.36381 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_travel` | 4.13.0.1 | [33bec7bd](observations.json) | 106 / 32 / 22 | `node_travel.csv`（1） | 节点 8 路径长约 15.42744，最大步终态 17 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_speed_peak` | 4.13.0.1 | [a9aba064](observations.json) | 106 / 32 / 22 | `node_speed_peak.csv`（1） | 节点 5 在第 17 态速度模约 205.03280 | [test_motion_native](../../../../tests/test_motion_recipes.py) |

## 作业与结果

首次离线预检发现受检源码变化，在启动原生进程前拒绝执行。复核四个文件的变化并重新锁定来源后，第二次离线预检通过。两组原生断言各有一条 pytest 告警，原因是启动器预先导入了 `tools.native_regression`，pytest 无法重写该模块的断言。两组退出码均为零。独立读取器又从原始文件核对了进程、收据和结果。

| 入口 | 原生正例 | 预期拒绝 | 重开 |
| --- | ---: | ---: | ---: |
| `c= -nographics` | 30 | 25 | 2 |
| `runc=` | 23 | 23 | 0 |

103 次原生作业的时间段无重叠，和前四轮共 515 个作业 ID 互异。复核前后 3,360 份文件的逐文件摘要相同。逐项比对 Windows Job 归属、配置副本、命令、版本和诊断。48 次预期拒绝均未生成指定产物，原生进程返回零，但配方仍标为 `failed`。

默认入口的正例产出 27 份 CSV 共 90 行，以及 1 份 JSON、2 份关键词模型和 1 张图片。CSV 和 JSON 字节摘要与前四次复验一致。两份关键词模型核对节点、单元和重开计数，图片核对尺寸和颜色变化。[离线回归](../../../../tests/test_recipe_413_refresh.py)同时校验 30 份定义、30 份模板、6 个原生断言文件和 32 份相关源码及工具。历史记录中 15 项使用 LF 的模型仍按原始摘要核查，另从相同内容重建 CRLF 输入核对本轮原生作业。

模型来源见[基础模型](../a08-base-recheck/report.md)、[几何量](../a08-geometry/observations.csv)、[部件与集合](../a08-part-sets/native.json)及[运动量模型](../a08-motion/sources.json)。沿用模型单位，未启动求解器。

本轮只覆盖表中 4.13.0.1 及对应批处理入口。基础组 5 项和小板量测 2 项仅使用默认入口。`snapshot` 的旧 `runc=` 异常和小板量测未测的 `runc=` 仍保留。4.14 的 23 项已知失败继续按[原版本门禁](../a08-414/report.md)处理。[旧模板迁移](../a08-legacy-width/report.md)和接触检查业务本身另行验收。
