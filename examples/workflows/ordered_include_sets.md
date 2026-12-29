# 在嵌套 INCLUDE 模型里保留节点顺序

用多个节点集定义载荷时，节点编号的大小顺序可能与操作数顺序不同。4.13 在[四节点试验](../../docs/decisions/evidence/p04-ordered-node-snapshot/report.md)中将 ADD 按节点编号升序展开。若要固定输入次序，可以在工作副本里创建一个新的 `*SET_NODE_LIST`。

## 把四个节点集合成一个有序列表

以下示例使用[公开螺栓模型的四文件装配](../../docs/decisions/evidence/p04-node-composition/report.md)。在仓库根目录使用完整依赖环境运行，输出目录需位于源模型目录之外并且尚未创建。

```powershell
python -B -m examples.workflows.ordered_include_sets --model "C:\models\Bolt_A_Explicit\mainboltaexpl.k" --set-ids 120 110 20 10 --sid 602 --profile compact --output "$env:TEMP\bolt-ordered-602"
```

脚本依次展开 120、110、20、10。重复节点只保留第一次出现的位置。它将有序编号直接交给 MCP 的 `create_entities`。新集合写入主文件副本，原有集合定义、所有子文件和输入原件保持不变。也可以指定 `--profile full`。

## 核对保存结果

打开输出目录中的 `summary.json`。其中的 `main` 是相对于输出目录的主文件路径，`members` 是重新解析新集合后核对的完整节点序列。查询接口会对实体编号排序，无法单凭查询结果判断存储顺序。

如需原生重开，另选一个新输出目录，并在命令中加上 `--native-executable "$env:LSPP_EXECUTABLE"`。这会通过 MCP 调用 `save_model`，在保存前检查装配，随后由 LS-PrePost 从实际副本路径直接重开。脚本再核对所有副本的字节摘要、集合编号和有序成员。原生步骤检查模型可读性、节点和单元计数以及部件编号。成员顺序通过重开后的关键字文件核验，原生内部集合槽位顺序未在这个流程中读取。

新列表是一次性快照。原集合发生变化后请重新生成。支持不超过 64 MiB 的普通相对路径 INCLUDE 树，单次最多 100 个源集合，累计解析最多 10 万个成员。变换装配的选区参见[实例节点集合](assembly_nodes.md)。
