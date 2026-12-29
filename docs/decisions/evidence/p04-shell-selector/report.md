# 由壳单元选区建立方向相反的两个 Segment 集

[公开 Bolt A Explicit 模型](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip)含实体、壳及梁。使用主文件和三个子文件的原始副本，在 [MCP 壳选区操作](../../../../examples/workflows/shell_selector_segments.md)中选择部件 20。full 与 compact 两个入口分别执行六次调用。两个入口写出的四个文件逐一相同，只有主文件副本增加集合。

| 集合 ID | 内容 | 读回结果 |
|---|---|---|
| 801 | 壳单元列表 | 按用户单元 ID 升序排列的 556 个四边壳 |
| 802 | 指向 +Y，容差 1 度 | 556 个面，角点顺序与原始壳一致 |
| 803 | 指向 −Y，容差 1 度 | 556 个面，保留第一个角点并反转绕序 |

逐行读取源文件中的定宽节点坐标与壳单元，核对候选文件中每行的四个角点和绕序。另用种子 726 抽取 20 个面，对每面沿同一对角线剖分的两个三角形分别检查方向。按 802、803 回查都得到同一组 617 个节点。把目标方向改为与法向垂直的 +X 后，两个入口都在第二项编辑拒绝请求，没有写出此前的壳集。

原始壳查询和按壳集回查均保留 `partial`。警告指出归属和边界统计略过了梁连接。全部 556 个壳单元的编号、部件、角点和坐标已独立核对。按 Segment 集查询节点的状态均为 `succeeded`。[本轮调用记录](observations.json)只涵盖主机侧的集合生成和保存件读取，未启动原生程序或求解器。

[离线脚本](../../../../tests/test_shell_segment_receipts.py)可用原始模型复算两个方向上的全部面和成员摘要。在仓库根目录执行以下命令。

```powershell
python -B -m tests.test_shell_segment_receipts "C:\models\Bolt_A_Explicit\bolted_connection_a.k"
```
