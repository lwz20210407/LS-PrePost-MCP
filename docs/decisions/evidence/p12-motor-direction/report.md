# 平移电机的方向节点和刚体归属

用同一份三刚体自建模型，在 full、compact 两个 MCP 入口调用 `check_model`。模型由 3 个实体单元、27 个节点和一个带编号的平移电机组成。N1、N2、N3 分别为 209、210、211。两次测试各自固定源码，对下列 11 个变体逐一核验。

| 变体 | 修复前 | 修复后 |
|---|---|---|
| N3 单独归属 A 或 B | 通过 | 通过 |
| 同一刚体重复关联 N3 | 通过 | 通过 |
| 第三个刚体与 A 合并后共同关联 N3 | 通过 | 通过 |
| N3 游离 | 漏报 | `joint_node_not_on_rigid_body` |
| N3 仅归第三个独立刚体 | 漏报 | `joint_side_split` |
| N1、N2、N3 中任一节点同时归属原刚体和第三个独立刚体 | 漏报 | `joint_node_multiple_bodies`，返回具体节点及刚体列表 |
| N3 同时归属两个未合并的电机刚体 | 漏报 | `joint_node_multiple_bodies` |
| 把 N2 移到 N3 的位置 | 报 N1 与 N2 不重合 | 报 N2 到 N3 的轴长为零 |

[LS-DYNA R17 卷一图 10-23](https://lsdyna.synopsys.com/wp-content/uploads/2026/06/LS-DYNA_Manual_Vol_I_R17.pdf#page=961)给出了平移电机的方向和 N3 归属要求。[同卷第 10-170 页注 2](https://lsdyna.synopsys.com/wp-content/uploads/2026/06/LS-DYNA_Manual_Vol_I_R17.pdf#page=1058)说明了独立刚体共用节点的限制。检查时先解析刚体合并关系，再逐点判断有效归属。

[观测记录](observations.json)保留原始模型的逐行内容，以及 44 次只读调用的请求、模型和回执摘要。测试可还原 11 份输入，独立展开集合与附加节点，并核对旧版反例。安装 PyDYNA 时还会逐份运行当前关键字检查器。

调用成功表示已取得检查结果。工程判断须读取 `data.errors`、`data.joints.checked` 和 `data.joints.not_checked`。这里记录的是主机端静态检查，未执行求解，也未将这些反例作为原生程序通过项。
