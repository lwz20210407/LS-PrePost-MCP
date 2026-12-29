# A08 参数校验改动后的 4.13 原生复测

在 LS-PrePost 4.13.0.1 的两个独立桌面先后测试 25 个基础配方和 5 个运动量配方。两组均使用干净提交 `a6dde2a55e0040b92b77af25596cbc47468134ff`，1,381 份文件的快照摘要为 `29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734`。与[上次采集](../a08-413-script-route/report.md)相比，98 份源文件中只有 `automation/recipes.py` 和 `knowledge_index.py` 变动。全部模板、输入和测试驱动保持一致。

[作业记录](observations.json)包含 103 个新作业。默认入口 `c` 成功 30 次，25 次反例均按预期失败。`runc` 成功 23 次，23 次反例均按预期失败。另有两次重开检查。逐项对照先前参数、数值、文件与失败状态，30 个测试通过，其中 27 份 CSV 共 90 行数据。原始材料共 3,360 份，清单摘要与各作业回执摘要均保留在记录中。

本次验证现有配方在 4.13 的批处理执行，未覆盖其余版本或 GUI 会话。历史失败记录和未纳入的作业仍保留，不改变正式验收状态。

下表列出默认入口的成功作业号前八位，CSV 行数不含表头。

| 配方 | 文件版本 | 本轮作业 | 节点 / 单元 / 状态 | 预期产物与实测行数 | 核对内容 | L2 断言 |
| --- | --- | --- | --- | --- | --- | --- |
| `box_mesh` | 4.13.0.1 | [cdca3a54](observations.json) | 8 / 1 / 1 | `box.k` | 边长 2、3、4，八角点和一个实体，重开一致 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `translate_nodes` | 4.13.0.1 | [f2cbe2db](observations.json) | 8 / 3 / 1 | `translated.k` | 节点 11、79 分别移到 (1,2,3)、(4,3,3)，重开一致 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `snapshot` | 4.13.0.1 | [f3b2784b](observations.json) | 8 / 3 / 1 | `image.png` | 3300 × 2550，RGB 非单色 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `model_inventory` | 4.13.0.1 | [556b290e](observations.json) | 8 / 3 / 1 | `inventory.json` | 8 节点、3 单元、1 态、2 部件 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `node_coordinates` | 4.13.0.1 | [d838d59d](observations.json) | 8 / 3 / 1 | `nodes.csv`（8） | 8 个用户 ID 的 XYZ 与逐行坐标和 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `mesh_bounds` | 4.13.0.1 | [8407eb31](observations.json) | 4 / 1 / 1 | `bounds.csv`（1） | 4 节点，范围 (0,2,3) 至 (1,3,3) | [test_measurement_recipe](../../../../tests/test_measure_recipes_native.py) |
| `node_distance` | 4.13.0.1 | [075c62bc](observations.json) | 4 / 1 / 1 | `distance.csv`（1） | 137 到 11 的差为 (−1,−1,0)，距离 √2 | [test_measurement_recipe](../../../../tests/test_measure_recipes_native.py) |
| `node_angle` | 4.13.0.1 | [39665162](observations.json) | 7 / 5 / 1 | `node_angle.csv`（1） | 11、23、37 三点在 23 处夹角 45° | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `point_plane_distance` | 4.13.0.1 | [e2dce277](observations.json) | 7 / 5 / 1 | `point_plane_distance.csv`（1） | 节点 41 有向距离 5，垂足 (10,−2,5) | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `tetra_signed_volume` | 4.13.0.1 | [7a3fb461](observations.json) | 7 / 5 / 1 | `tetra_signed_volume.csv`（1） | 11、23、37、41 的有向体积 125/6 | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `triangle_normal` | 4.13.0.1 | [df5f3d50](observations.json) | 7 / 5 / 1 | `triangle_normal.csv`（1） | 法向 (0.8,−0.6,0)，面积 12.5 | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `part_bounds` | 4.13.0.1 | [f76bca84](observations.json) | 6 / 2 / 1 | `part_bounds.csv`（1） | 部件 7 有 4 个节点，跨度 (1,1,0) | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `part_set_summary` | 4.13.0.1 | [2a4b5144](observations.json) | 6 / 2 / 1 | `part_set.csv`（2） | 部件集 31 含 7 和 9，各有一个壳 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_set_stats` | 4.13.0.1 | [4413ba47](observations.json) | 6 / 2 / 1 | `node_set.csv`（1）、`nodes.csv`（4） | 节点集 31 的重心 (−0.5,0.5,2)，成员 11、23、37、41 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_set_overlap` | 4.13.0.1 | [f72c7bd5](observations.json) | 6 / 2 / 1 | `overlap.csv`（1） | 31 与 35 交集 2，合并后 6，各自独有 2 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `shell_set_members` | 4.13.0.1 | [44cf8bfe](observations.json) | 6 / 2 / 1 | `shell_set.csv`（2） | 壳集 31 的 105、207 分属部件 7、9 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_part_nearest` | 4.13.0.1 | [111afff6](observations.json) | 6 / 2 / 1 | `node_part_nearest.csv`（1） | 节点 11 到部件 9 的最近节点 23，距离 1 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `part_joint_nodes` | 4.13.0.1 | [df2ba831](observations.json) | 6 / 2 / 1 | `part_joint_nodes.csv`（6） | 7 与 9 共用节点 23 和 37 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `part_connectivity` | 4.13.0.1 | [16ef3f8b](observations.json) | 6 / 2 / 1 | `connectivity.csv`（1） | 部件 9 的壳 207 按序连接 23、53、67、37 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `part_node_valence` | 4.13.0.1 | [e1e6b767](observations.json) | 6 / 2 / 1 | `part_node_valence.csv`（4） | 部件 9 的四个节点各关联一个单元 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `shell_edge_metrics` | 4.13.0.1 | [78179d94](observations.json) | 6 / 2 / 1 | `shell_edge_metrics.csv`（1） | 壳 105 四边各长 1，周长 4 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `shell_corner_quality` | 4.13.0.1 | [e97781a7](observations.json) | 17 / 10 / 1 | `shell_corner_quality.csv`（9） | 最小缩放雅可比 −0.8，1 个非正值 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_edge_topology` | 4.13.0.1 | [8ad85248](observations.json) | 17 / 10 / 1 | `shell_edge_topology.csv`（20） | 14 条自由边、4 条非流形边、1 条方向冲突边 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_face_duplicates` | 4.13.0.1 | [c55823ee](observations.json) | 17 / 10 / 1 | `shell_face_duplicates.csv`（9） | 1 组重复面，2 个多余面，1 个反向面 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_warpage` | 4.13.0.1 | [ffe676a8](observations.json) | 17 / 10 / 1 | `shell_warpage.csv`（9） | 5 个四边形，最大翘曲角 180° | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `gauge_strain` | 4.13.0.1 | [ba8b767c](observations.json) | 106 / 32 / 22 | `gauge_strain.csv`（1） | 节点 1、5 的工程应变约 −0.0436481 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `joint_angle_change` | 4.13.0.1 | [d198467a](observations.json) | 106 / 32 / 22 | `joint_angle_change.csv`（1） | 节点 1、9、5 夹角变化约 −9.66487° | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_motion` | 4.13.0.1 | [deae7e9b](observations.json) | 106 / 32 / 22 | `node_motion.csv`（1） | 节点 8 两态间位移模约 15.36381 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_travel` | 4.13.0.1 | [c19fa1bf](observations.json) | 106 / 32 / 22 | `node_travel.csv`（1） | 节点 8 路径长约 15.42744，最大步终态 17 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_speed_peak` | 4.13.0.1 | [3d3e6681](observations.json) | 106 / 32 / 22 | `node_speed_peak.csv`（1） | 节点 5 在第 17 态速度模约 205.03280 | [test_motion_native](../../../../tests/test_motion_recipes.py) |

[回归检查](../../../../tests/test_recipe_413_refresh.py)保留了 `snapshot` 的历史异常、尚未测试的入口和[4.14 失败记录](../a08-414/report.md)。
