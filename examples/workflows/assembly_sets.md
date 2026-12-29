# 在变换装配中创建部件集、单元集和壳面集

[示例装配](../native/include_transform/main.k)将同一个 [plate.k](../native/include_transform/plate.k) 平移和旋转后加载两次。两个实例使用同一张局部 1 号壳单元。装配后，301 号部件中的单元为 201，601 号部件中的单元为 401。要选择旋转后的壳面，需要使用装配编号及其实际的节点连接。

## 用 MCP 选择实例

在仓库根目录用已安装项目完整依赖的 Python 执行。传入支持内嵌 Python 的 LS-PrePost 可执行文件。每次使用一个新目录，每次调用会依次执行五个无图形界面的原生作业。节点集请使用[实例节点工作流](assembly_nodes.md)。

以下命令通过 full 入口选择 301 号部件的全部壳单元，在装配副本中写出壳集 902。

```powershell
python -B -m examples.workflows.assembly_sets --run-native --executable "$env:LSPP_EXECUTABLE" --work "$env:TEMP\set-shell"
```

用 compact 入口选择旋转后的 401 号壳单元，生成 Segment 集 903。该面按原始壳绕序使用节点 201、202、203、204。

```powershell
python -B -m examples.workflows.assembly_sets --run-native --executable "$env:LSPP_EXECUTABLE" --work "$env:TEMP\set-face" --profile compact --kind segment --sid 903 --selector '{"entity_type":"shell","predicate":{"kind":"ids","ids":[401]}}'
```

可以同时更换 `--kind` 和 `--selector`。

| 集合 | `--kind` | `--selector` |
| --- | --- | --- |
| 部件 | `part` | `{"entity_type":"part","predicate":{"kind":"ids","ids":[601]}}` |
| 壳单元 | `shell` | `{"entity_type":"shell","predicate":{"kind":"parts","ids":[301]}}` |
| 实体单元 | `solid` | `{"entity_type":"solid","predicate":{"kind":"box","minimum":[10,-2,3],"maximum":[11,-1,4]}}` |

实体单元示例需要另传 `--model` 指向只有 Hex8 的装配。空间盒按参考构型的单元中心筛选。

## 输出和核对范围

成功后打开工作目录中的 `selection.json`。使用 `main` 给出的完整装配副本，保留同目录下的模板和 `assembly-sets.k`。后者只含新建的集合卡。`selected` 保存所选实例 ID，`members` 保存有序成员或逐面的节点顺序。

1. `save_model` 保存并重开输入副本。`list_nodes` 提供参考构型的实际用户 ID 和坐标。偏置仅用于提出候选连接和部件归属，全部节点、坐标、单元连接及部件成员的摘要均须与原生记录相同，包含未选择的实例。
2. 在独立几何投影中用同一个 Selector 调用 `query_entities` 和 `create_entities`。投影不包含材料和截面数据，查询的 `partial` 与材料缺失提示保留在 `calls` 中。其他缺失或不一致会中止流程。投影不能用于求解。
3. 只将逐项核对过的集合卡放进普通 INCLUDE。在主文件副本的末尾引用它，原主文件和共享模板保持不变。再次保存、原生重开并核对完整装配摘要。从重开件读取新集合卡，按 SID 回查投影中的成员。Segment 另外核对每行和行内节点的顺序。

当前支持短格式、同目录、直接引用的 `*INCLUDE_TRANSFORM`，模板仅含一种线性网格族，限 Quad4 或 Hex8。要求每个单元一条数据行，原始装配没有集合定义，节点页最多 10,000 行，每次选择 1 至 1,000 项。重叠编号、无法复原的原生排列、混合网格、二次单元和不完整连接会被拒绝。集合顺序取自重开的关键字文件，未读取 LS-PrePost 的内部槽位。
