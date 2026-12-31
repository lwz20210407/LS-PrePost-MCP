# P12 三节点圆柱副保存、重开与独立导出

在 [N3 主机检查](../p12-cylindrical-point/report.md)的两个自建模型上，分别用 LS-PrePost 4.13 和 4.10.11 做了一次保存重开和一次独立导出。4 份保存件都保持了原文件的全部字节。两版均在导出时将空白 N3 写为 0。另两份输入已明确写 0，导出值保持。原始差异按卡片字段记录，未对其做通用格式归一化。

| 构建的文件版本 | MCP 入口 | 输入 N3 | 原始路径重开所用文件 | 导出 N3 | 导出后检查 |
|---|---|---|---|---|---|
| 4.13.0.1 | full | 0 | 0 | 0 | 1 个三节点圆柱副 |
| 4.13.0.1 | compact | 空白 | 空白 | 0 | 1 个三节点圆柱副 |
| 4.10.0.1 | full | 0 | 0 | 0 | 1 个三节点圆柱副 |
| 4.10.0.1 | compact | 空白 | 空白 | 0 | 1 个三节点圆柱副 |

模型由三个 Hex8 组成。201 仍是弹性体角点，209 和 210 经附加节点卡归属刚体 2。201 与 209 都在 (30, −5, −10)，210 在 (30, −5, 10)。独立导出后逐项读回了 26 个节点的三维坐标、三个单元的有序连接及部件编号。JID 7 的 N1、N2、N4 仍为 201、209、210。导出补写的 N5、N6、RPS、DAMP 分别是 0、0、1.0、0.0。两种输入下，现有主机检查均判为两项横向约束，轴向可以移动。未发现悬空引用、重复定义或检查警告。

## 证据范围

每组通过 stdio MCP 调用一次 `save_model`，预期为 26 个节点、3 个单元和部件 1、2、3。该操作先检查输入，再从保存目录按原文件名实际重开。以返回的 `data.main` 调用 `export_keyword`，另一个进程从等字节暂存件导出。全部 12 个原生进程均为串行无图形作业，退出码均为 0，无调用警告或原生诊断。进程层的 `unverified` 保留。重开检查验证网格计数、部件及文件身份，运动副字段来自重开之后的独立导出。未直接读取原生 Joint 对象，未运行求解器，未验证动力学误差。

[脱敏记录](observations.json)按组保留保存件、原始导出件和逐作业摘要。每版的两份导出在移除注释和空行、去掉行尾空格、统一为 LF 后相同，保留两种导出排列供复读。4.10 版本资源与固定字段的冲突保持原值。源码来自干净提交 `fa95be45cdcd25868549bc2e7f4ec1ce3fc82162`，`sources` 是捕获时原始字节摘要，`sources_lf` 是对应的 LF 摘要。两个示例辅助程序以该提交的 Git 对象单列，不计入 1,513 个捕获文件。

## 复查

使用[既有自建输入](../p12-cylindrical-point/observations.json)的 `fixture.prefix` 分别追加 `fixture.variants.valid`、`fixture.variants.blank`，按 CRLF 逐行拼接并保留末尾换行。两条路径使用同名 `joints.k` 和全新作业目录。使用上述参数分别调用两项操作。离线[回归测试](../../../../tests/test_point_reopen.py)同时核对历史原始字段和当前解析结果，并拒绝改动任一节点位置的反例。

```powershell
python -B -m pytest -q tests/test_point_reopen.py tests/test_cylindrical_point_receipts.py tests/test_joint_cylindrical_point.py tests/test_joint_native_format.py tests/test_keyword_engine_joints.py -m "not native"
```
