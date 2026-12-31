# G03.4 到 A05 的原生单壳拾取

2026-12-27，LS-PrePost 4.13.0.1 两次串行批处理均读回唯一且正确的壳单元用户 ID。起点为 [已审阅的状态选择](../g03-part-scope/report.md) 和 [下游编辑与编译预览](../g03-feature-angle-edit-part-scope/report.md)。见 [原生回执与来源摘要](observations.json)。

| 输入 | MCP | 选定状态 | 结果文件数 | 节点 | 单元 | 原生实际拾取 ID |
|---|---|---|---|---|---|---|
| Bolt B 窄选区 | full | 102 | 103 | 2126 | 1502 | 200000 |
| HAT | compact | 3 | 2 | 18446 | 16168 | 1000001 |

先从原始 d3plot 的指定变形状态复核单个存活壳体，再对同一族文件按参考几何和该 ID 发起 `query_entities`。使用返回的作业号绑定宏参数 E1，核对编译结果和文件摘要，然后以 `inspect_selection=true` 执行。最后逐项核对 `selection.txt`、节点和单元总数、状态数以及全部结果分片。查询保留了材料和截面属性不可用的 `partial` 警告。原生选取按用户 ID 执行，未在 GUI 中恢复该变形状态。

本轮使用干净工作树 `303c19be0410f8d78609d80cf772659cb6cea94a` 和独立配置。运行器没有在启动时产生完整源码上下文，记录中的源码快照由执行后对同一干净工作树的独立检查取得。两次实际进程的作业清单、二进制摘要、配置摘要及读回均单独核对。没有启动求解器。未验证交互宏、额外版本、会话和装配拾取。此处的上游选择沿用原先的客户端传播算法，后续新增的带种子选择器需要自己的证据。

## 复现步骤

先按上游记录生成选择文件，核实其摘要、结果族及用户 ID。用 [工作流](../../../../examples/workflows/feature_angle_macro.py) 检查并执行。`$approvedHash` 是经过审阅的状态选择 `summary.json` 的 SHA-256，不包含原始模型数据。

```powershell
python -m examples.workflows.feature_angle_macro --model $deck --d3plot $plot --selection $summary --selection-sha256 $approvedHash --profile $profile --output $out --native-executable $exe413
```

省略 `--native-executable` 时仅准备并核对宏，不会运行原生进程。
