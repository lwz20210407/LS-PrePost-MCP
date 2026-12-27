# A08 · LS-PrePost 4.13 的 30 个独立配方

按 LS-PrePost 文件版本 `4.13.0.1` 复核九批历史原生作业。**30 个配方分别有一个通过的 L2 用例**。30 个用例的默认批处理正例全部成功，另有 23 个用例同时检查 `runc=`。本轮读取旧作业并重建程序，未再次启动原生进程。

[逐项回执](observations.json)中，`recipes` 以配方 ID 为键，`case` 是完整的 pytest NodeID。`runs` 逐次保存启动方式、作业 ID、实参、进程与程序摘要、输出摘要或拒绝原因。`sources` 给出原始报告、执行上下文和源码快照的摘要。表中每个实测标识是该配方 `c= -nographics` 正例作业 ID 的前八位。点击标识可查看对应来源，点击断言可查看测试文件。节点、单元、状态数取自原生完成标记。CSV 行数均不含表头。

## 逐项结果

| 配方 | 文件版本 | 原始记录 | 节点 / 单元 / 状态 | 预期产物与实测行数 | 核对内容 | L2 断言 |
| --- | --- | --- | --- | --- | --- | --- |
| `box_mesh` | 4.13.0.1 | [d061229f](../a08-base-recheck/observations.json) | 8 / 1 / 1 | `box.k` | 边长 2、3、4，八角点和一个实体，重开一致 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `translate_nodes` | 4.13.0.1 | [c928b5d4](../a08-base-recheck/observations.json) | 8 / 3 / 1 | `translated.k` | 节点 11、79 分别移到 (1,2,3)、(4,3,3)，重开一致 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `snapshot` | 4.13.0.1 | [ba53c4bf](../a08-base-recheck/observations.json) | 8 / 3 / 1 | `image.png` | 3300 × 2550，RGB 非单色 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `model_inventory` | 4.13.0.1 | [ded50e08](../a08-base-recheck/observations.json) | 8 / 3 / 1 | `inventory.json` | 8 节点、3 单元、1 态、2 部件 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `node_coordinates` | 4.13.0.1 | [35f16007](../a08-base-recheck/observations.json) | 8 / 3 / 1 | `nodes.csv`（8） | 8 个用户 ID 的 XYZ 与逐行坐标和 | [test_builtin_recipe](../../../../tests/test_recipes_native.py) |
| `mesh_bounds` | 4.13.0.1 | [59d88649](observations.json) | 4 / 1 / 1 | `bounds.csv`（1） | 4 节点，范围 (0,2,3) 至 (1,3,3) | [test_measurement_recipe](../../../../tests/test_measure_recipes_native.py) |
| `node_distance` | 4.13.0.1 | [de1cb379](observations.json) | 4 / 1 / 1 | `distance.csv`（1） | 137 到 11 的差为 (−1,−1,0)，距离 √2 | [test_measurement_recipe](../../../../tests/test_measure_recipes_native.py) |
| `node_angle` | 4.13.0.1 | [b21e4198](../a08-geometry/observations.csv) | 7 / 5 / 1 | `node_angle.csv`（1） | 11、23、37 三点在 23 处夹角 45° | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `point_plane_distance` | 4.13.0.1 | [5eb9db25](../a08-geometry/observations.csv) | 7 / 5 / 1 | `point_plane_distance.csv`（1） | 节点 41 有向距离 5，垂足 (10,−2,5) | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `tetra_signed_volume` | 4.13.0.1 | [9af39b48](../a08-geometry/observations.csv) | 7 / 5 / 1 | `tetra_signed_volume.csv`（1） | 11、23、37、41 的有向体积 125/6 | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `triangle_normal` | 4.13.0.1 | [e604dd07](../a08-geometry/observations.csv) | 7 / 5 / 1 | `triangle_normal.csv`（1） | 法向 (0.8,−0.6,0)，面积 12.5 | [test_geometry_native](../../../../tests/test_geometry_recipes.py) |
| `part_bounds` | 4.13.0.1 | [3962fc4b](../a08-part-sets/native.json) | 6 / 2 / 1 | `part_bounds.csv`（1） | 部件 7 有 4 个节点，跨度 (1,1,0) | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `part_set_summary` | 4.13.0.1 | [5a8bb3be](../a08-part-sets/native.json) | 6 / 2 / 1 | `part_set.csv`（2） | 部件集 31 含 7 和 9，各有一个壳 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_set_stats` | 4.13.0.1 | [b894c0b1](../a08-part-sets/native.json) | 6 / 2 / 1 | `node_set.csv`（1）、`nodes.csv`（4） | 节点集 31 的重心 (−0.5,0.5,2)，成员 11、23、37、41 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_set_overlap` | 4.13.0.1 | [0bb7010e](../a08-part-sets/native.json) | 6 / 2 / 1 | `overlap.csv`（1） | 31 与 35 交集 2，合并后 6，各自独有 2 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `shell_set_members` | 4.13.0.1 | [3dfcb8f9](../a08-part-sets/native.json) | 6 / 2 / 1 | `shell_set.csv`（2） | 壳集 31 的 105、207 分属部件 7、9 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `node_part_nearest` | 4.13.0.1 | [d4cb41d0](../a08-interfaces/native.json) | 6 / 2 / 1 | `node_part_nearest.csv`（1） | 节点 11 到部件 9 的最近节点 23，距离 1 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `part_joint_nodes` | 4.13.0.1 | [35d97739](../a08-interfaces/native.json) | 6 / 2 / 1 | `part_joint_nodes.csv`（6） | 7 与 9 共用节点 23 和 37 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `part_connectivity` | 4.13.0.1 | [f8a23478](../a08-part-guards/native.json) | 6 / 2 / 1 | `connectivity.csv`（1） | 部件 9 的壳 207 按序连接 23、53、67、37 | [test_part_set_native](../../../../tests/test_part_set_recipes.py) |
| `part_node_valence` | 4.13.0.1 | [abaea712](../a08-part-guards/native.json) | 6 / 2 / 1 | `part_node_valence.csv`（4） | 部件 9 的四个节点各关联一个单元 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `shell_edge_metrics` | 4.13.0.1 | [a86aaeb0](../a08-part-guards/native.json) | 6 / 2 / 1 | `shell_edge_metrics.csv`（1） | 壳 105 四边各长 1，周长 4 | [test_interface_native](../../../../tests/test_part_set_recipes.py) |
| `shell_corner_quality` | 4.13.0.1 | [616e2359](../a08-shell-quality/observations.json) | 17 / 10 / 1 | `shell_corner_quality.csv`（9） | 最小缩放雅可比 −0.8，1 个非正值 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_edge_topology` | 4.13.0.1 | [bdddfc45](../a08-shell-quality/observations.json) | 17 / 10 / 1 | `shell_edge_topology.csv`（20） | 14 条自由边、4 条非流形边、1 条方向冲突边 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_face_duplicates` | 4.13.0.1 | [bea44b67](../a08-shell-quality/observations.json) | 17 / 10 / 1 | `shell_face_duplicates.csv`（9） | 1 组重复面，2 个多余面，1 个反向面 | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `shell_warpage` | 4.13.0.1 | [8dc32b19](../a08-shell-quality/observations.json) | 17 / 10 / 1 | `shell_warpage.csv`（9） | 5 个四边形，最大翘曲角 180° | [test_shell_quality_native](../../../../tests/test_shell_quality.py) |
| `gauge_strain` | 4.13.0.1 | [a9c2025b](../a08-motion/jobs.csv) | 106 / 32 / 22 | `gauge_strain.csv`（1） | 节点 1、5 的工程应变约 −0.0436481 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `joint_angle_change` | 4.13.0.1 | [a107c268](../a08-motion/jobs.csv) | 106 / 32 / 22 | `joint_angle_change.csv`（1） | 节点 1、9、5 夹角变化约 −9.66487° | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_motion` | 4.13.0.1 | [9523b869](../a08-motion/jobs.csv) | 106 / 32 / 22 | `node_motion.csv`（1） | 节点 8 两态间位移模约 15.36381 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_travel` | 4.13.0.1 | [43acf0c1](../a08-motion/jobs.csv) | 106 / 32 / 22 | `node_travel.csv`（1） | 节点 8 路径长约 15.42744，最大步终态 17 | [test_motion_native](../../../../tests/test_motion_recipes.py) |
| `node_speed_peak` | 4.13.0.1 | [799217fd](../a08-motion/jobs.csv) | 106 / 32 / 22 | `node_speed_peak.csv`（1） | 节点 5 在第 17 态速度模约 205.03280 | [test_motion_native](../../../../tests/test_motion_recipes.py) |

## 作业计数与适用边界

| 原始组 | 配方数 | c 正例 | c 预期拒绝 | runc 正例 | runc 预期拒绝 | 产物重开 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 基础和修订后的坐标模板 | 5 | 5 | 0 | 0 | 0 | 2 |
| 小板量测 | 2 | 2 | 2 | 0 | 0 | 0 |
| 几何量 | 4 | 4 | 4 | 4 | 4 | 0 |
| 部件、集合、接口及修订后的部件检查 | 10 | 10 | 10 | 10 | 10 | 0 |
| 壳质量 | 4 | 4 | 4 | 4 | 4 | 0 |
| d3plot 运动量 | 5 | 5 | 5 | 5 | 5 | 0 |
| 合计 | 30 | 30 | 25 | 23 | 23 | 2 |

- 103 个进程对应上表的 L2。每个进程均按文件版本资源核对，正常退出、无超时和引擎诊断。预期拒绝保留 `failed`，要求指定产物缺失，禁止将进程异常视为参数检查通过。在切换到第 23 态、传入不存在的 ID、指定重合点或退化几何等情况下，48 次预期拒绝均未生成约定文件。
- 五个基础配方的 L2 只走默认入口。独立的启动方式专项单列于[基础配方复测](../a08-base-recheck/report.md)。其中 `snapshot` 的 `runc=` 进程返回 3221225725，继续标记为失败。两个小板量测配方的 `runc=` 保持未验证。
- 其余 22 个进程列在 `excluded`，包括尺寸变体、独立启动方式专项及其重开、旧坐标模板和修订前的三条部件脚本。除截图异常，五次旧部件脚本的异常退出也按[历史反例](../a08-part-guards/historical-negative.csv)保留。部件连接、节点关联与壳边长只采用修订模板的[复测记录](../a08-part-guards/native.json)。
- 26 个配方的默认正例共输出 27 份 CSV、90 行数据。另有 2 份关键词模型、1 份 JSON 和 1 张 PNG。27 个配方的 CSV 或 JSON 与[同参数的 4.14 默认入口](../a08-414/report.md)逐字节一致。两份模型按节点和重开检查，图片按尺寸及颜色变化检查。4.14 的 23 次 `runc=` 失败仍由原门禁处理。

## 来源与复查

小板量测来自 [plate.k](../../../../examples/native/macro_pick/plate.k) 的原始两项测试，历史报告摘要见 `sources.measures`。这四次进程与[六个公开模型的独立量测](../a08-measurements/report.md)分开记录。几何量来自 [points.k](../../../../examples/native/geometry/points.k)，部件与集合来自 [panels.k](../../../../examples/native/part_sets/panels.k)，壳质量来自 [shells.k](../../../../examples/native/quality/shells.k)。运动量采用 [solid-int 的 23 卷输入](../a08-motion/sources.json)，检查第 3 到第 22 态。数值沿用源模型单位。

此次在 `28a911eff61df31a071fc56dd2dd4b21bf409e97` 的源码下核对原始目录，前后 3,972 份文件摘要一致。原生运行发生在更早的不同源码快照。基础组的原始 Git 状态干净，量测组与部件集合组为含改动的工作树，其余六组没有 Git 身份。空值保持原状。原始定义、测试和模板保留当时的摘要，复核时单独记录当前源码的 LF 摘要。当前 30 份模板与当时的文件内容在归一化换行后完全一致。

在项目根目录运行 `python -m pytest -q tests/test_recipe_413_evidence.py` 可离线核对[登记、程序及历史回执](../../../../tests/test_recipe_413_evidence.py)。测试逐一从 `find_recipe` 检索并检查未知参数拒绝，在 `run_script` 入口前停止实际执行，核对渲染出的程序和选定的启动方式。原生 L2 的复验须使用相应夹具与独立输出目录。历史通过范围限于上述版本、输入、参数和用例。
