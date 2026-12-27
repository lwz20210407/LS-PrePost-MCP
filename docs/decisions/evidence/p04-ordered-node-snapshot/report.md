# P04.4 节点集合的定义顺序和重开顺序

2026-12-27，干净提交 `066e31846bfa2294fa32413b4b6578201219ce8b`，LS-PrePost 4.13.0.1，full stdio MCP。结论限于已核验构建上的自有四节点独立模型。详细的映射、两次读数、逐进程与源码摘要见 [观测记录](observations.json)。保留 [早期 ADD 反例](../p04-native-membership/report.md)。

## 结论

`*SET_NODE_ADD` 在首次读入时就返回按节点 ID 排序的成员。`save_model` 前后的原生顺序一致，但它与引用集合的首次出现顺序不同。需要控制排列的用户可以明确要求将源集合成员物化成一个新的 `*SET_NODE_LIST`。快照不跟随源集合更新。

| 定义 | 期望首次出现次序 | 保存前用户 ID | 原始路径重开后用户 ID |
|---|---|---|---|
| LIST 101 | 121，37 | 121，37 | 121，37 |
| GENERATE 202 | 11，37，89 | 11，37，89 | 11，37，89 |
| ADD 303 引用 101、202 | 121，37，11，89 | 11，37，89，121 | 11，37，89，121 |
| 显式 LIST 303 | 121，37，11，89 | 121，37，11，89 | 121，37，11，89 |

两个分支分别由同一份包含 101、202 的原件生成。两次 `save_model` 都把各自的原文件逐字节另存，原生重新读入时使用实际副本路径。每条分支共四个无图形作业，依次读取原生用户 ID、检查保存前模型、检查重开后模型、再次读取原生用户 ID。八个进程均串行正常退出，没有调用求解器。

原生 `ids_inset` 的槽位只有在四个非连续节点 ID 的注册表、排序序位和 `internal_id` 与 `user_id` 双向映射均正确后才解释。ADD 的原始槽位为 `[1,2,3,4]`，LIST 快照为 `[4,2,1,3]`。不能将该构建和夹具上的映射规则推广到其他构建、INCLUDE 模型或其他类型集合。

## 工程操作

运行 [有序节点集合示例](../../../../examples/workflows/ordered_node_sets.py) 时，指定现有的源集合、一个未用过的目标 SID 和全新输出目录。示例通过 `create_entities` 创建新的节点列表并重新解析，保留原始输入和已有 ADD 定义。请在源集合改变后重新创建快照。

```powershell
python -m examples.workflows.ordered_node_sets --model $deck --sid 303 --set-ids 101 202 --output $out
```

复核上述两分支须使用经二进制摘要核实的 4.13、独立配置、全新证据目录和串行窗口。曾有一次 PowerShell 路径检查把安装目录中的方括号解释成通配符，未启动原生作业。检查包含方括号的路径时使用 `-LiteralPath`。

```powershell
Get-FileHash -LiteralPath $exe413
python -B -m pytest -q 'tests/test_ordered_node_sets.py::test_pinned_node_set_order_roundtrip' -m native --run-native --native-strict --native-executable $exe413 --native-output $out413
```

本次精确核验向用户提供了可控的显式列表路径。ADD 的首次展开次序仍是已知差异，其他版本和集合族的完整顺序保持仍需单独核验。
