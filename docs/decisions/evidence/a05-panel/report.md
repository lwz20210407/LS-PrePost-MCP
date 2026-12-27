# A05 在独立桌面选择原生多块宏并执行

实测程序为 LS-PrePost 4.13.4，文件版本 4.13.0.1。源码提交为 07e1cc39759244079ce434c89bea0019f9c13cb5。输入是仓库自有的[双壳模型](../../../../examples/native/part_sets/panels.k)和[两块宏](../../../../examples/native/part_sets/panel.mac)。[观察记录](observations.json)保留执行文件摘要、源文件摘要、面板读回值、测量原文、随机回执与导出文件摘要，省略本地目录、用户设置和完整日志。

| 场景 | 面板所选项 | 用户节点号 | 原生距离 | 导出与读回 |
| --- | --- | --- | ---: | --- |
| 绝对路径探针 | 首项 M0Export | 11 → 37 | 1.41421 | 失败，输出临时文件无法打开 |
| 相对路径探针 | 首项 M0Export | 11 → 37 | 1.41421 | selected.k，网格一致 |
| 工作流默认参数 | 第 2 项 Inspect | 11 → 37 | 1.41421 | selected.k，网格一致 |
| 工作流覆盖 3 个参数 | 第 2 项 Inspect | 53 → 41 | 2.23607 | diagonal.k，网格一致 |

四轮均有唯一回执。第一轮虽然有测量结果和回执，消息文件仍报告 `Output file templsppfile_<absolute destination> not open`，也没有导出文件。保留此反例。后三轮原生导出的关键字文件剔除前两行版本与生成时间、统一换行后，正文摘要完全相同。使用关键字引擎分别读回六个节点的全部坐标，以及 105、207 两个壳的部件号和有序连接。两个独立算法得到一致结果，分别是 PyDYNA 的壳字段布局和仅依赖核心字段读写器的四节点壳列检查。后者用于本次补充的最小环境回归。没有据此验证材料、载荷、集合或求解结果的等价性。

## 复现

在可信仓库检出目录运行[工作流](../../../../examples/workflows/macro_panel.py)。以下 PowerShell 命令默认只生成预览，要求当前解释器可导入项目源码。指定 `LSPP_EXECUTABLE` 时应使用已初始化的 4.13 安装，并沿用其现有许可与偏好设置。执行需要可用的 Windows 交互桌面，每次输出都用不存在的本地 ASCII 目录，路径不含空格。

```powershell
$common = @('--model','examples/native/part_sets/panels.k','--macro','examples/native/part_sets/panel.mac','--name','Inspect')
$dir = Join-Path $env:TEMP ('panel-' + [guid]::NewGuid().ToString('N'))
python -B -m examples.workflows.macro_panel @common --output "$dir-preview"
```

显式添加执行路径才启动原生进程。第二次更换起点、终点和输出文件名。

```powershell
python -B -m examples.workflows.macro_panel @common --output "$dir-default" --execute "$env:LSPP_EXECUTABLE"
python -B -m examples.workflows.macro_panel @common --output "$dir-override" --execute "$env:LSPP_EXECUTABLE" --parameters '{"mstart":53,"mend":41,"dst":"diagonal.k"}'
```

每轮新建独立 Windows 桌面，校验线程所在桌面名，工作进程和原生子进程都置于受控作业中。只在新建的偏好副本清理历史宏路径。使用 `m=` 加载两个块，`c=` 打开输入并写入就绪回执。保留原生 `&name` 和 `&{name}` 引用。按所属进程检查菜单、列表 10609、全部块名，以及选中项的文字和索引，随后单次点击 Exec 10615。仅选中块追加执行回执。未使用全局按键、鼠标或桌面切换。执行等待超时不会重试点击。

每个工作目录都有 request.json。成功执行另有 verified.json，导出位于 run 子目录。完成要求就绪/执行两个不同的相关回执、期望节点数、唯一导出、正确的测距和坐标、原始输入与偏好未变。运行结束由进程作业关闭本次子进程。输出目录含本机偏好副本和日志，按私有工件保管。

## 范围

- 每块限定设置坐标系、单位缩放、一次节点测距和一次相对文件名的关键字导出。每块都检查，表达式默认值、interactive、外部脚本和附加命令均被拒绝。只接受受信任的扁平 ASCII 壳模型和受支持的卡片集合。
- 这是独立的 4.13 图形工作流。原有 MCP 的主机展开、[会话录制与回放](../a07-panel-recording/report.md)和原生 Macro/Exec 分开记录。没有验证无图形的 Macro/Exec、其他版本的面板编号、面板里的交互拾取或五个真实教程宏。A05 的相关验收仍有缺口。
- [离线证据核验](../../../../tests/test_macro_panel_evidence.py)复算节点距离与回执字节。[边界和故障用例](../../../../tests/test_macro_panel_workflow.py)检查错误块、越界路径、重复输出、坐标和拓扑变化、误选行、进程不匹配、超时未重试等。离线用例不启动 LS-PrePost。
