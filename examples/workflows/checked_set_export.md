# 按有序集合检查原生导出

当后续操作依赖成员排列时，可用 [checked_set_export.py](checked_set_export.py) 调用 MCP 的 `export_keyword`。例如，给 [混合网格](../../docs/decisions/evidence/p04-mixed-exports/report.md) 的 114 号部件集指定 71、21、39、95、15、85 后，4.13 首次导出就把第一个成员改成了 15。文件格式正确，集合成员的排列已改变。

## 操作

在项目根目录运行。指定可信的自建单文件 K 模型、已安装的 LS-PrePost 可执行文件和一个尚不存在的输出目录。两个例子任选其一。

```powershell
python -B -m examples.workflows.checked_set_export --run-native --profile full --model "$env:OWNED_MODEL" --executable "$env:LSPP_EXECUTABLE" --output "$env:TEMP\ordered-full"
python -B -m examples.workflows.checked_set_export --run-native --profile compact --model "$env:OWNED_MODEL" --executable "$env:LSPP_EXECUTABLE" --output "$env:TEMP\ordered-compact"
```

1. 先检查输入卡片和文件摘要。工作流只使用工作目录里的新副本。
2. 原生导出一次，按集合类型和 SID 逐一比对全部成员。通过后，以导出件为输入，重新打开并再次导出。比较时保留每行 Segment 的节点次序和三角形重复的末节点。
3. 两次均通过才写 `summary.json`。其中的 `main` 是相对于输出目录的文件名。若导出重排、遗漏或增加了集合成员，命令以非零状态结束，保留原生导出文件并写 `rejected.json`。报告列出至多 20 个变动集合，每个集合给出以 1 起算的首个差异位置、前后成员、数量和有序摘要。单纯改变集合卡片在文件中的次序会单列记录。
4. 若只需保留原件的卡片和顺序，可以用 `save_model` 另存并核对重开的文件。若要检查节点集在 LS-PrePost 内部的展开次序，请参阅[原生槽位核对](native_node_order.md)。

## 4.13 上的长格式模型

[本机 4.13.4 的对照试验](../../docs/decisions/evidence/p04-width-replay/report.md)中，读取同一份 20 列模型时，首行写成 `*KEYWORD_LONG` 会读出零节点号和零部件号。改用 `*KEYWORD LONG=Y` 后，full 和 compact 两个入口都能连续两次导出并保留 7 个集合的成员顺序。原样导出仍是默认行为。

若你的模型用 `*KEYWORD_LONG` 声明长格式，可以显式指定 `--normalize-long-header`，让程序在工作副本里改写这个关键字。下面的命令可将 `compact` 换成 `full`。

```powershell
python -B -m examples.workflows.checked_set_export --run-native --profile compact --normalize-long-header --model "$env:OWNED_MODEL" --executable "$env:LSPP_EXECUTABLE" --output "$env:TEMP\ordered-long"
```

该选项要求第一个关键字是 `*KEYWORD_LONG`。它保留原件和副本中除关键字本身以外的所有字节，包括前置注释、空格和换行。程序在启动原生程序前重新核对副本中的每个集合，将原件与副本各自的 SHA-256 写入 `header.json`。后续仍需核对两次实际导出，单凭 `header.json` 无法确认导出成功。

## 可核对的范围

输入和输出分别按各自的文件头确定列宽，支持两种宽度之间的双向比较。`*KEYWORD` 使用 10 列，`*KEYWORD_LONG` 和 `*KEYWORD LONG=Y` 使用右对齐的 20 列。ID 均限 1 至 10 位正整数。可核对的集合包括 `*SET_NODE_LIST`、`*SET_PART_LIST`、`*SET_SHELL_LIST`、`*SET_SOLID` 和 `*SET_SEGMENT`。允许单行非空、非纯数字的 `_TITLE` 标题和已核对的默认表头。Segment 须为四个不同角点或重复第三点的三角形。只核对集合类型、编号和成员，标题、物性、几何、原生内部槽位和求解行为均不在本检查内。

含 INCLUDE、参数、其他集合表示、未支持的列宽声明、逗号数据行、重复集合、空集合或重复成员时，工作流不会出具通过结果。上限为单文件 32 MiB、50 万行、每行 4096 字节、1024 个集合、共 20 万个成员或 Segment 行。输入不支持时在启动原生程序前终止。输出无法完整核验时，保留作业目录并拒绝交付。
