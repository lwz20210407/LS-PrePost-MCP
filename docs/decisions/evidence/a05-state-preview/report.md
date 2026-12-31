# G03 选择结果用于 A05 节点宏预览

同一个关键字节点必须在参考态和指定变形态都被唯一选中。若节点离开选区，流程会停止。即使选区里又出现了另一个唯一节点，也不能替换最初的节点。A05 始终接收关键字参考节点。状态绑定记录只供主机核对，不能将普通的宏预览包当作包含结果时刻的执行许可。

| 核对项 | compact 与 full 实际结果 |
|---|---|
| 节点与网格 | 节点 1001466，18,446 个节点、9,768 个实体、6,400 个壳、5 个部件 |
| 结果状态与存储时刻 | 第 3 个，1.500611424446106 |
| 参考坐标 | (250, −19.471139907836914, 32) |
| 变形坐标 | (249.99868774414062, −19.46836280822754, 0.9151351451873779) |
| Q05 Z 向位移 | −31.084864854812622，与当前 Z 减参考 Z 相同 |
| A05 预览 | 两种配置的绑定宏文件和预览包 SHA-256 分别相同，各生成 1 个节点查询、2 个程序预备作业 |

## 数据边界

使用 [Renumics HAT 固定提交](https://github.com/Renumics/mesh2vec/tree/4b4b95ea465ea33a853728947fb34d374f5181e9/data/hat) 的结果文件。将 `HAT.d3plot` 和 `HAT.d3plot01` 仅改名为 `d3plot` 和 `d3plot01`。原始 `Hatprofile.k` 的关键字查询有材料和所有权范围警告，A05 按原契约拒绝部分成功。

正例使用独立的几何测试副本 `hat-geometry.k`，禁止用于求解。逐字节保留原文件其他行及换行符，去掉部件 9 的单条 `*ELEMENT_MASS_PART` 及其数据行，将两张 `*PART_CONTACT` 改为 `*PART`，保留标题和主行，去掉各自最后一行接触参数。G03 重新对齐所有节点与存储精度下的参考坐标、部件编号、壳和实体连接。部件 9 的原有全局平移按 G03 规则核对。测试节点位于部件 1，未使用移动部件。模型哈希变化会阻止混用原件与副本的记录，未自动转换用户模型。

## 复现

先按上述说明准备测试副本和结果。选择文件取 [evidence.json](evidence.json) 的 `binding.selector` 对象。以下 PowerShell 命令从项目根目录调用两个工作流，`$model`、`$plot`、`$selector` 分别指向单文件关键字、d3plot 入口和选择 JSON。指定新的输出目录。切换配置时更换两处配置和输出路径。

```powershell
python -m examples.workflows.selector_states --model "$model" --d3plot "$plot" --selector-file "$selector" --state 3 --axis z --profile compact --output g03-c
python -m examples.workflows.selection_macro_preview --model "$model" --d3plot "$plot" --report g03-c/summary.json --source examples/native/macro_pick/pick.mac --macro pick_node --state 3 --expected-time "1.500611424446106" --profile compact --output a05-c
```

保留完整 G03 作业目录、输入路径和 CSV。时刻按原始存储值精确比较，命令行用引号防止数字被缩短。新工作流用原始文件重算选区，核对 G03 三个实体查询和一个历史作业，再按同一选择器重新发起 A05 预览。输出 `summary.json` 记录状态、坐标、单节点时程值与预览包 SHA-256，`preview/summary.json` 提供绑定宏文本。未暴露原生执行参数，未启动 LS-PrePost。

## 拒绝验证

- 7 次工作流调用在创建 A05 输出前拒绝。分别为错状态、时刻被舍入、球选区变形后由 1 变 0、替换关键字、替换结果族、原始 HAT 部分成功、原始球选区多节点。
- 在真实作业记录上另测 4 处直接校验，分别替换变形查询为参考查询、替换曲线摘要、传入错误坐标、传入不匹配的输入清单。均失败。
- 17 个离线回归通过，覆盖空选、多选、ID 替换、错误类型、状态、单位、源文件变化和回执编号。上述 11 项拒绝检查与 17 个回归分别计数。

## 从已核对的预览发起无图形回放

[执行客户端](../../../../examples/workflows/selection_macro_replay.py)要求显式传入预览摘要与 LS-PrePost 可执行文件。保留刚才的预览目录和完整 G03 记录，核对 `a05-c/preview/summary.json` 中单个宏块、目标用户 ID 与 `a05-c/summary.json` 内的状态绑定。将已确认的后一个文件的 SHA-256 记作 `$approved`，以 64 位小写十六进制给出。切换配置时使用对应的预览、G03 记录和摘要。

```powershell
python -m examples.workflows.selection_macro_replay --model "$model" --d3plot "$plot" --report g03-c/summary.json --source examples/native/macro_pick/pick.mac --reviewed a05-c/summary.json --preview-sha256 "$approved" --profile compact --launch-mode c --native-executable "$exe" --output new-batch
```

客户端重新计算同一参考节点在两个坐标空间的选择和位移时程，复核原有查询、结果文件族、状态、时刻和宏。原生执行前再次核对程序包、节点、输入和已审阅的预览。执行后读回选择列表和模型节点坐标。摘要用于确认本地文件身份，未签名，也不能替代用户对宏内容的审查。

[四版作业](verified.json)在相同的 HAT 几何副本上均读回单个节点 1001466、18,446 个模型节点和相同的宏回放程序包。4.10 使用 full 与 runc，4.11 使用 compact 与 runc，4.12 使用 full 与 c，4.13 使用 compact 与 c。输出是参考模型的副本，变形状态仅参与主机选区核对。宏块由主机按名选出，单块命令文件交给 LS-PrePost 读入。未调用原生 Macro 面板或会话。
