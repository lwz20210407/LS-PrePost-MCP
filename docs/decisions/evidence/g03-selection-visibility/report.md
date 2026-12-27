# G03 选区与隐藏状态的原生核对

[工作流](../../../../examples/workflows/selection_visibility.py)在独立 Windows 桌面用项目自有的 12 节点、6 壳片、2 部件单元网格，先隐藏部件 22，再单独隐藏部件 11 的壳片 102。此时可见的是 101、104 和 105。11 次选择后按相反顺序显式恢复，做第 12 次空选择，核实恢复后 6 个壳仍全部显示。

| 4.13 文件版本 4.13.0.1 | 提交 | 结果 | 选择次数 | 原生请求数 |
| --- | --- | --- | ---: | ---: |
| full 首次 | `deaef99` | 布尔操作在客户端出错 | 5 | 16 |
| full 复测 | `612b716` | 通过 | 12 | 37 |
| compact 首次 | `612b716` | 读取回执被拒 | 0 | 2 |
| compact 复测 | `28a911e` | 通过 | 12 | 37 |

两次通过的运行各自包含一次磁盘 `query_entities`、17 次会话操作和 37 个请求。在 30 个请求上按用户 ID 读取 6 个壳的显示标志，每次共核对 180 个标志。核查原始二进制 `!BqB` 记录和部件显隐、网格、状态、选择前后命令。两次结果相同。所有操作均为独立自建会话，原配置副本来源保持不变，四次进程均已关闭。原始操作、请求和选择的摘要及版本来源见[归档](observations.json)。

| 检查 | 读回的用户编号 |
| --- | --- |
| 磁盘条件与 GUI 平面 | 各为节点 4、8、12 |
| 指定部件 11、按活动部件选择 | 各为壳片 101、102、104、105 |
| 指定隐藏部件 22 | 103、106 |
| 两组壳片求交 | 102、103 |
| 暂存、清空、载入 | 101 和 105、空、101 和 105 |
| 集合 8101 | 101、102、103 |
| 邻接壳片 | 101、104、105 |

选中 102、103 或 106 并未让它们显示。各组选择前后的显示标志及部件状态逐一相同。检查覆盖单个自有关键词模型、这一构建和参考态，未覆盖其他版本的 GUI、结果变形态或全部菜单操作。

## 两个首次失败

首次 full 在调用布尔交集前将两个名为 `operation` 的参数传给客户端，引发 TypeError。命令未到会话，改用仅限位置参数后在新会话复测。

首次 compact 在隐藏部件 22 后读取 `complete.json` 时收到 PermissionError 13。该请求已提交且没有重发，引擎状态保持 `unverified`，会话关闭时仍登记该请求。随后独立读取同一份回执，其中作业编号匹配、部件 11 显示且部件 22 隐藏。无法从这些材料确定谁占用了文件。修改后的引擎在原超时内只有限重读同一回执，保留身份检查，不重发请求。是否再次遇到读冲突不能从成功复测推断。首次失败记录未改为通过。

## 复现

在 Windows 上指定 4.13 程序和已初始化的配置来源。每次用新的输出目录，按 full 和 compact 分开串行运行。以下命令使用测试创建的独立桌面。

```powershell
python -m pytest "tests/test_selection_visibility_native.py::test_selection_keeps_blank_and_hidden_part_in_private_gui[full]" --run-native --native-gui --native-strict --native-executable "$exe" --native-output "$full"
python -m pytest "tests/test_selection_visibility_native.py::test_selection_keeps_blank_and_hidden_part_in_private_gui[compact]" --run-native --native-gui --native-strict --native-executable "$exe" --native-output "$compact"
```
