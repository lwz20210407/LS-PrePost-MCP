# A05 同一份双块宏换序后按名回放

用[换序客户端](../../../../examples/workflows/macro_order.py)检查一类常见问题。两个块都定义名为 `probe` 的用户 ID 和名为 `target` 的导出文件，默认值不同。把两个块的先后次序交换，主机仍应按指定名称准备同一段脚本。LS-PrePost 应只选中该块的目标，工作目录中也应只有该块声明的模型导出。

## 复现

从[公开输入表](../a08-part-sets/models.json)的 `spotweld-iii` 记录取得 [Spotweld III](https://lsdyna.synopsys.com/spotweld-iii/) 的 `plates.spot.k`，校验其中的 ZIP 和模型 SHA-256。原文件名可保留。使用含 PyDYNA 的项目环境，壳部件查询需要 `ansys-dyna-core` 的具名字段。以下命令在源码根目录运行，输出目录必须尚未存在。

```text
python -m examples.workflows.macro_order --model "<plates.spot.k>" --node 101 --part 2 --alternate-node 102 --profile compact --output "<preview>"
python -m examples.workflows.macro_order --model "<plates.spot.k>" --node 101 --part 2 --alternate-node 102 --profile full --native-executable "<exe>" --output "<new-folder>"
```

第一行通过真实 MCP stdio 完成 12 次准备。第二行再串行执行 6 个原生批处理，均为 `c=` 和 `-nographics`。也可以换用仓库[小板](../../../../examples/native/macro_pick/plate.k)，同时改成 `--node 79 --part 7 --alternate-node 137`。自有模型限可信、单文件、无 INCLUDE 的 keyword 模型。为区分两个块的选择结果，两个节点号和部件号须互异，三次选择所得 ID 序列也要各不相同。

## 观察值

两个 `probe.mac` 保留同一文件头和相同块内容。AB 先写 joint，再写 panel。BA 只调换块位置。每个排列按表中三行各调用一次，覆盖名称在首位、末位以及显式覆写。

| 请求 | 读回的用户 ID | 唯一模型导出 |
|---|---|---|
| joint 使用默认值 | 节点 101 | joint.k |
| panel 使用默认值 | 部件 2 的 24 个壳单元，201 至 224 | panel.k |
| joint 同时覆写数字和字符串 | 节点 102 | alternate.k |

[核验记录](runs.json)对应源码 `b017fa74d917a125c60bd52605eeee14b0807165` 加独立冻结客户端。4.10.0.1、4.11.0.1 使用 full，4.12.0.1、4.13.0.1 使用 compact。24 个原生作业均通过，两阶段准备和执行合计 72 个不同作业号。每个请求的绑定块、依赖包和原生展开命令摘要在换序及跨版本后均相同。所有原始输入、程序、输出及日志保留在本机。

每次准备只交给原生一个仍含参数引用的块。执行前 SCL 读到 70 个节点和空选择。执行后核对 `lspost.cfile` 中的命令、`selection.txt` 以及每个执行目录唯一的 `.k`。导出包含完整模型。独立复读 24 份导出，70 个节点的坐标、48 个壳的部件归属和连接次序均与输入相同。未检查所有关键字的物理等价性或目录外的影响。

记录中按文件名合并各版本相同的参数、选择和命令摘要。命令摘要使用原生记录去掉 `$#` 注释、空行和首尾空白后，以单个 LF 拼接的 ASCII 字节，无结尾换行。各次原始日志和导出独立按文件字节计算 SHA-256。绑定脚本和 SCL 回执采用实测的 Windows 换行，客户端摘要按 LF 计算。

这是手写双块对照。主机负责按名称选择，LS-PrePost 负责命令文件回放及参数解释。原生 Macro/Exec 按名调用、交互拾取和教程宏验收仍需分别验证。
