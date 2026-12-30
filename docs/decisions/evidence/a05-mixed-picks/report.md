# 从同一装配的四个选择结果准备宏

[Bolt B 公开算例](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)包含 2,126 个节点、648 个壳、784 个实体和 70 根梁。这次用它检查一个具体问题。将同一模型的节点、壳、实体和部件查询分别交给宏时，预览能否保留用户编号，并识别壳与实体传反的情况。

## 复现输入

按[来源记录](../i01-result-family/evidence.json)核对四个 K 文件和 103 个结果文件。只在副本里添加四个单成员集合，在主文件的 `*END` 前插入以下行。

```text
*SET_NODE_LIST
8701
200004
*SET_SHELL_LIST
8702
200000
*SET_SOLID_LIST
8703
100000
*SET_PART_LIST
8704
20
```

| 输入 | 查询路径 | 选择方式 |
| --- | --- | --- |
| 单文件 K | `source_kind="keyword"`，`path` 指向展开后的副本 | 按上述四个集合查询 |
| 结果族 | `source_kind="d3plot"`，`path` 指向原始 d3plot | 按四个用户编号查询 |
| 结果族与配套 K | 同一结果族，另传 `keyword_model` 指向保留 INCLUDE 的主文件副本 | 按四个集合查询 |

单文件副本按原始 INCLUDE 位置递归展开。读取顺序为 `mainboltbexpl.k`、`includes.k`、`bolted_connection_b.k`、`control_explicit.k`。这份用于查询的夹具移除了整行注释、空行、展开的 INCLUDE 指令及内层文件边界，只保留一对 `*KEYWORD` 和 `*END`，用 ASCII 和 LF 写入。没有验证这份展开副本的求解等价性。

## 把查询交给宏

以壳为例，调用 `query_entities` 时将 `selector` 设为以下对象。单用 d3plot 时把 `predicate` 换为 `{"kind":"ids","ids":[200000]}`。

```json
{"entity_type":"shell","predicate":{"kind":"sets","set_type":"shell","ids":[8702]}}
```

在同一路径、同一模型版本和同一个 MCP 工作区分别做四次查询，记录每次返回的 `job_id`。调用 `prepare_native_program` 时使用 `language="macro"`、`macro_name="inspect"`，将下面的宏放入 `code`，将四个作业编号传给 `macro_pick_jobs`。完整入口直接使用工具名。精简入口通过 `lspp_run_operation` 指定相同的 `operation`，设置 `execution="direct"` 并传入 `arguments`。

| 参数 | 查询对象 | 用户编号 | 渲染后的命令 |
| --- | --- | ---: | --- |
| `N1` | node | 200004 | `genselect node add node 200004` |
| `E1` | shell | 200000 | `genselect shell add shell 200000` |
| `E2` | solid | 100000 | `genselect solid add solid 100000` |
| `P1` | part | 20 | `genselect shell add part 20` |

```text
*lsprepost macro command file
*macro begin inspect
genselect clear
genselect target node
genselect node add node &{N1}(n)
genselect clear
genselect target shell
genselect shell add shell &{E1}(e)
genselect clear
genselect target solid
genselect solid add solid &{E2}(e)
genselect clear
genselect target shell
genselect shell add part &{P1}(p)
*macro end
```

检查 `data.macro_pick_binding.picks` 中四个作业编号、对象类型与用户编号，再核对 `data.rendered_source`。每段命令都清空上一次选择，最后一段按部件选壳。这里核对的是宏预览和落盘命令，不能推断 GUI 同时保留四个选区。

## 反例与复测

| 检查 | 6cbe9745 | 5701631a |
| --- | --- | --- |
| 混合 K 的壳和实体 | 梁端点未纳入校验，两个查询均为 `partial`，两次单独绑定和组合绑定被拒绝 | 校验普通梁端点后四个查询均为 `succeeded`，四次单独预览和组合预览都通过 |
| 交换壳和实体引用 | 两种结果输入都把实体编号交给了壳命令，反向也一样。单文件 K 在检查查询状态时已被拒绝 | 三种输入均在第 5 行指出 `E1` 应为壳而实际为实体 |
| 结果族两种输入 | 四类预览都通过 | 输出字节保持一致。查询仍为 `partial`，宏绑定保留材料、截面未确认的警告，配套 K 只提供集合 |
| 其他保护 | 拒绝对象域不符、跨来源混用、多成员、重名常量、多余引用和查询后文件变化 | 两个入口均继续拒绝 |

每个版本对完整和精简入口各发送 46 次请求，其中 13 次查询、33 次准备。修复后每个入口得到 15 份有效预览，18 次预期拒绝。原始反例与新结果见[对照记录](observations.json)。`errors` 中相同的拒绝共用一条消息，数组按旧版、新版排列，`null` 表示该请求当时返回了预览。记录里的 `swapped` 程序仅用于保留旧版反例。

本轮没有执行预览文件、启动 GUI 或求解器。此前的[原生宏选取](../a05-macro-picks/report.md)、[壳选区读回](../g03-native-shell-pick/report.md)和[节点测距](../a05-measured-picks/report.md)各有独立的输入与版本边界。A05.3 仍依赖 G03 的正式验收。
