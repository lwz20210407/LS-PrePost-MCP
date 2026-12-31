# 从实体集合或部件选择实体单元

先用集合定位一个实体，再检查这个实体所在部件的所有实体。示例装配包括芯体、顶盖和外壳。选择芯体时，顶盖与外壳都应留在选区之外。

在装有 PyDYNA 的完整环境下，从仓库根目录运行以下命令。输入为[装配模型](../native/macro_pick/core.k)、[两段宏](../native/macro_pick/solid.mac)和各自的选择条件。输出目录须为新目录，下面的 `<new-dir>` 替换为本机可写目录。

```powershell
$sample = 'examples/native/macro_pick'
python -m examples.workflows.mcp_macro_replay --model "$sample/core.k" --source "$sample/solid.mac" --macro check_solid --selector "$sample/solid.json" --profile full --output "<new-dir>/single"
python -m examples.workflows.mcp_macro_replay --model "$sample/core.k" --source "$sample/solid.mac" --macro check_core --selector "$sample/core.json" --profile compact --output "<new-dir>/core"
```

| 宏 | 选择条件 | 传给宏的用户编号 | 应选中的实体单元 |
| --- | --- | --- | --- |
| `check_solid` | [实体集合 8703](../native/macro_pick/solid.json) | `Cell=106` | 106 |
| `check_core` | [部件 10](../native/macro_pick/core.json) | `Core=10` | 101、106 |

两个命令默认仅预览。检查各自的 `summary.json` 中的 `selector_jobs`、`bound_source` 与 `expected_selection`。选择条件须返回一个经核对的实体或一个部件。一个部件可以包含多个实体。宏先清空选择，再以实体为目标，按照单元编号或部件编号选择，最后保存整份模型。选择目标与传入的参数类型分别核对。

需要执行时，在已审阅的命令上追加 `--native-executable "<LS-PrePost 可执行文件的绝对路径>"`，改用新的输出目录，逐条运行。程序通过 MCP 准备单块宏和依赖，再由 LS-PrePost 以命令文件方式回放。主机按名称提取宏块，未触发原生面板的按名执行。

实测时应核对 `selection.user_ids`、`export` 和 `solid_topology_sha256`。程序要求初始选区为空，回读的用户编号和模型预期一致，保存前后的节点坐标符合容差。实体摘要按单元编号升序计算，逐行包含单元编号、部件编号和有序的八个节点编号。单元顺序变化不影响摘要，修改部件归属或局部节点顺序会被拒绝。

输入限制沿用[单块宏工作流](../../docs/decisions/evidence/a05-user-macro/report.md)。只允许无 INCLUDE 的单一 keyword 模型，选中 1 至 10,000 个实体，实体单元须读取到八个有效正节点编号，至少四个不同的节点。检查范围限于选区、节点和所选单元的连接关系，未验证全部关键字的求解等价性。