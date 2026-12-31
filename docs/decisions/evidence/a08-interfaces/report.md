# A08 · 部件连接、距离和壳边长

在 full 或 compact 的 `find_recipe` 中按下表检索。每条配方接收整数用户 ID，由 `run_recipe` 在独立批处理进程生成 CSV。[测量客户端](../../../../examples/workflows/measure_selection.py)另外调用[独立复算](../../../../examples/workflows/mesh_reference.py)核实文件、行号、归属和值。单位沿用模型，坐标先按原生数据中心的单精度输入表示。

| 查询 | 参数顺序 | 输出口径 |
|---|---|---|
| 部件共节点 part_joint_nodes | first_id、second_id | 两部件不同 ID 的节点并集，标注每个节点是否属于两侧以及是否共享。坐标相同不代表共节点 |
| 最近部件节点 node_part_nearest | node_id、part_id | 从源节点指向部件最近节点的增量及欧氏距离。允许自身，等距取较小用户 ID。不能用于判断到面的距离或接触穿透 |
| 壳网格边长 shell_edge_metrics | part_id | 线性壳单元各自的最短边、最长边和周长。三角形重复末节点只取三个角点。不计对角线 |
| 节点关联单元数 part_node_valence | part_id | 每个节点在该部件中关联的不同单元数量，同一单元内重复的节点只计一次。限定壳或实体 |

```text
python -m examples.workflows.measure_selection --model examples/native/part_sets/panels.k --recipe part_joint_nodes --ids 7 9 --profile compact --native-executable "<exe>" --output "<fresh>"
python -m examples.workflows.measure_selection --model examples/native/part_sets/panels.k --recipe node_part_nearest --ids 11 9 --profile full --native-executable "<exe>" --output "<new>"
python -m pytest tests/test_part_set_recipes.py -k interface_native --run-native --native-strict --native-executable "<exe>" --native-output "<dir>"
```

[原生小板记录](native.json)覆盖 4.10、4.11、4.12、4.13 的 c 加 -nographics 和 runc。32 份有效报告、32 次无效 ID 拒绝。面板 7 和 9 共用 23、37，节点 11 到部件 9 的最近节点为 23，距离为 1。

[公开模型记录](models.json)在 13 个[已登记网格](../a08-part-sets/models.json)上用相同 SCL 模板按参数生成原生作业，通过 run_script 的 c 加 -nographics 直接实跑。4.13 共 45 次，其他三版各 16 次。93 份 CSV 的 409,516 行全部按用户 ID 逐列对齐，其中蜂窝算例的一份报告有 141,600 个壳。小板经过配方入口，公开模型经脚本入口，两种证据分别记录。没有验证曲面距离、高阶单元、复合装配或超过一百万的节点或单元集合。
