# A08 · 从节点用户 ID 到模型尺寸

`find_recipe` 用“包围盒”或“节点距离”及 `task_id="A08", channel="scl"` 可直接发现两条配方。用 `run_recipe("mesh_bounds", {}, model)` 得到 `bounds.csv`。用 `run_recipe("node_distance", {"start_id": 5, "end_id": 111}, model)` 得到 `distance.csv`。ID 来自第一个模型。坐标和距离保留模型原单位，负分量表示从起点到终点的负向位移。输入为可信 keyword，最多一百万个节点。原生坐标数组为有限精度，绝对坐标很大、间距很小时应以源文件复算。

## 怎样复查

用[量测客户端](../../../../examples/workflows/measure_mesh.py)通过真实 MCP stdio 先发现配方再运行。示例只接受平坦的普通 *NODE 输入，逐项对比源文件复算与两份独立作业的结果。这里采用更严格的 1e-6 相对容差，零值必须一致。可换用 full 和独立新目录再跑一次。

```text
python -m examples.workflows.measure_mesh --model "<contact-friction-i.k>" --start-id 5 --end-id 111 --profile compact --native-executable "<exe>" --output "<new-directory>"
```

[模型清单](models.json)记有六个 LS-DYNA Examples 页面、压缩包 URL、成员名、双重 SHA-256、节点原文行号和参考答案。下载后按成员名解压并校验，保留原坐标。仅核查这些扁平模型。对所有 *NODE 卡取 XYZ 各列极值。用两个用户 ID 各自查找坐标，第二行减第一行，三个分量的平方和开方。不能把节点行号当 ID。第一个模型的 ID 5 在第 3 个节点位置，5 到 111 的距离为 0.4272001876。example-01 的 Z 跨度应为零。example-26 有三个部件卡，两个含单元。

[观测记录](observations.json)保存了 Windows 四个文件版本的 48 个原生报告摘要和 8 个拒绝作业。每个版本每个模型各运行两条配方，均为 `c= -nographics`，串行且独立作业。逐件核对引擎、返回码、原文件不变、CSV 哈希、节点数或起止 ID。数组顺序为 XYZ 最小值再 XYZ 最大值，或 dx、dy、dz、距离。用相对容差 2e-6、绝对容差 1e-7 比较，最大绝对差 6.25e-7。重复节点 5、5 与不存在的 5、19999999 都没有生成距离文件，作业因缺少约定产物失败。4.10 和 4.11 的固定资源字段均为 4.9.0.1，保留两个字段以便复核。模板摘要按 LF 计算。未认证 runc、会话、装配变换或自动单位换算。

[可重复 L2](../../../../tests/test_measure_recipes_native.py)使用仓库小板，无需外部模型。在绑定项目 src 和根目录的环境中，分别传入可执行文件和新输出目录。

```text
python -m pytest tests/test_measure_recipes_native.py -m native --run-native --native-strict --native-executable "<exe>" --native-output "<new-directory>"
```
