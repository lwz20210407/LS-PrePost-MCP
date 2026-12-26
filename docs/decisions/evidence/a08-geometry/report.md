# A08 节点顺序与几何量复核

四个配方只使用单文件 K 模型的节点用户 ID，按名称请求节点，不使用文件行号、内部下标或结果状态。批处理只读取网格，输出一个 CSV 数据行。所有长度都沿用原模型长度单位。面积、体积分别沿用其平方与立方，法向量无量纲。

| 配方 | 节点顺序与判定 | 基准值 |
|---|---|---|
| `node_angle` | ∠ABC 的顶点是 B。BA、BC 为非零射线，夹角范围 0°–180° | 两边 5 和 √50，夹角 45° |
| `triangle_normal` | 右手方向 AB × AC，除以模长得到单位法向，模长的一半为面积 | (0.8, −0.6, 0)，面积 12.5 |
| `point_plane_distance` | 平面沿 AB × AC 为正，点 P 可落在面外，垂足为 P 减去法向乘有符号距离 | 5，垂足 (10, −2, 5) |
| `tetra_signed_volume` | AB、AC、AD 的有向混合积除以 6，D 在正侧时结果为正 | 125/6 |

示例 `examples/native/geometry/points.k` 按 A=11、B=23、C=37、D 或 P=41。D 或 P 改为 53，垂足不变，距离与体积变成负值。交换 B 和 C 也会反转法向、带符号高度与体积。将 P 改为 67，P 在所定义的无限平面上，距离为零。四面体取 D=67 则退化，不能作为有效体积。重复用户 ID、缺失节点、零长度边、三角基面两边夹角正弦不大于 1e-6、三单位边向量混合积绝对值不大于 1e-6 的四面体均在相应配方写文件前被拒绝。不同 ID 的重合点也可构成零边，夹具用 11 和 79 覆盖。

## 数值复核

在 SCL 中对 BA 和 BC 单位化为 u、v。用 ‖u−v‖/(2+‖u+v‖) 得到 tan(θ/4)，四次半角递推后有 t = tan(θ/64)。采用 t − t³/3 + t⁵/5 − t⁷/7 计算 atan(t) 并恢复角度。截断误差不超过 64 × (180/π) × tan(π/64)⁹ / 9，约 6.791e−10 度。双精度模拟按 0.001° 间距核验 180,001 个角度，最大偏差约 6.778e−10 度。这个上界仅描述多项式截断，单精度坐标量化和原生舍入另行核对。

`examples/workflows/geometry_reference.py` 对完整普通节点卡计数、去重、检查缺失节点和输入范围。模型坐标先按 DataCenter 单精度表示，再用双精度的 atan2、叉乘与矩阵行列式独立复算，逐项读取 CSV 列名、节点顺序和数值。三角面法向分量绝对容差 1e−6，角度绝对容差 3e−5 度，平面投影绝对容差为 1e−6 × ‖P−A‖，通用相对容差 2e−6。临界退化、解析不完整或变化的输入不能据此宣称物理模型合格。

从已登记公开算例中挑选 19 个空间模型，每个确定一组四个不同节点。候选抽样使用固定种子 4812，优先三个方向分量均非零且混合积远离零的组合。复核全部 76 项参考值，并以相对容差 1e−12 验证每组独立体积与面积乘有符号高度除以 3 一致。19 个模型的节点组是几何量测基准，不能据此断言这些点就是一个真实有限单元的连接。原始出处和 SHA-256 采用已有 a08-part-sets 模型清单。原件未引入 Git。

独立稿件的初始原生证据仅包括主控运行的 4.13 基准脚本四份 CSV。不将本次离线参考值或模拟混作各版本的实际原生通过证据。

## 复现与公开输入

在仓库根目录启动[量测客户端](../../../../examples/workflows/measure_selection.py)。`--ids` 对应表中的 A、B、C 及可选的第四点。运行前先用 [KeywordDeck 复算](../../../../examples/workflows/geometry_reference.py)排除重复用户 ID、缺点和不支持的几何，再检查配方与脚本摘要、模型副本、原生作业和 CSV。

```powershell
python -m examples.workflows.measure_selection --model examples/native/geometry/points.k --recipe point_plane_distance --ids 11 23 37 41 --profile compact --launch-mode c --native-executable "$exe" --output "$fresh"
python -m pytest tests/test_geometry_recipes.py --run-native --native-strict --native-executable "$exe" --native-output "$evidence"
```

[原生记录](observations.csv)按 Windows 文件版本与启动方式列出 200 个独立作业。作业数包含预期拒绝。每次核对实际运行的 SCL、输入哈希、进程和输出。正例核对数值与有序用户 ID。反例必须没有 CSV，进程正常退出且独立计算也拒绝。

| 输入 | 覆盖范围 | 通过 | 预期拒绝 |
|---|---|---:|---:|
| [手算网格](../../../../examples/native/geometry/points.k) | 四个配方分别通过 4.10、4.11、4.12、4.13 的 c -nographics 和 runc | 32 | 32 |
| [公开模型](sources.json)中的前 19 例 | 4.13 全部，其他三版各复查点焊、冲击、Example 12 和 shell2solid | 124 | 0 |
| [拉深](https://lsdyna.synopsys.com/anisotropic-d100/)、[薄壳板](https://lsdyna.synopsys.com/example-01/)和[积分壳](https://lsdyna.synopsys.com/shell-2-d44/) | 4.13，各四项。后两例全体共面，点到平面距离应为零，体积配方应拒绝 | 10 | 2 |

对同一组输入，重复的原生 CSV 跨版本逐字节相同。前 19 例压缩包和成员摘要见[原始登记](../a08-part-sets/models.json)。新增三例附有下载地址、成员名、ZIP 和模型 SHA-256。使用 `params` 中的节点可复测相同位置。未运行求解器。

[四次 MCP 运行](clients.json)另外记录 4.13 上的 full 和 compact 调用。每项都通过 stdio 检索和执行，未将重复测量计作新的配方。
