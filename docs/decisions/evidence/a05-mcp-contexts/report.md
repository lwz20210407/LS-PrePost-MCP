# A05 在 MCP 批处理和自建会话中回放同一份用户宏

2026 年 12 月 27 日在 Windows 使用 LS-PrePost 文件版本 4.13.0.1。两个独立桌面共串行启动三个进程。取自提交 `28a911eff61df31a071fc56dd2dd4b21bf409e97` 的同一份[双块宏](../../../../examples/native/part_sets/panel.mac)和[双壳模型](../../../../examples/native/part_sets/panels.k)。见[回执汇总](observations.json)。

| MCP 环境 | 选中宏块与参数 | 原生回显 | 模型与结果 |
| --- | --- | ---: | --- |
| full 批处理 | `Inspect` 默认值，11 → 37 | 1.41421 | 生成并验证 `selected.k` |
| compact 新会话，首次 | `Inspect` 覆盖值，53 → 41 | 2.23607 | 已写出文件。原生回报的活动模型目录为会话根目录，MCP 拒绝采纳 |
| compact 新会话，复测 | 沿用首次覆盖值及同一份 `bound.mac` | 2.23607 | 活动模型与最后检查点均为当前作业的 `diagonal.k` |

## 复现所用的 MCP 调用

1. 将两份输入置于许可工作区。用 `prepare_native_program` 读取 `panel.mac`，指定 `language="macro"` 和 `macro_name="Inspect"`。批处理采用默认值。会话提供 `{"mstart":53,"mend":41,"dst":"diagonal.k"}`。声明 6 个节点、2 个单元、1 个状态和相应的单个 keyword 输出。
2. 检查候选。两个宏块为 `AUnused` 和 `Inspect`，选中后保留 `*macro begin`、`*macro end`、参数定义、`N&mstart`、`N&{mend}` 及 `"&dst"`。确认未选宏块的命令与 `other.k` 均不在候选内。只运行已复核的可信代码。
3. 批处理调用 `run_script`，设置 `language="cfile"`、`context="batch"` 和 `model="panels.k"`。用准备作业的 `bound.mac` 作为名为 `replay.mac` 的依赖，并传入文件实际 SHA-256。入口为 `openc command "replay.mac" nodialog`。保留相同输出与计数约定。底层通用引擎的状态为 `unverified`。上层 MCP 对声明产物和计数验证成功，测距数值另行核对。
4. 在独立桌面启动自建会话，使用 `open_in_gui_session` 打开同一模型并核实来源。复测调用 `run_script`，设置 `language="cfile"`、`context="session"` 和自己的 `session_id`，将 `bound.mac` 统一为 LF 的文本原样作为顶层 `code`。保留相同输出与计数约定。执行副本只有 `parameter dst` 一行改成当前作业的绝对路径。两次会话最终均已关闭。

首次会话使用了和批处理相同的依赖形式。嵌套文件中的相对输出名没有得到顶层的绝对路径绑定。实际文件存在、原生计数相同、测距正确，依然无法证明当前模型来源，故保留零份已验证产物。复测沿用原模型身份检查，未重跑已经成功的批处理。

## 独立复核与边界

独立标准库程序按原生日志偏移核对三个作业。两组位移向量分别为 (1, 1, 0) 和 (−2, 1, 0)，显示距离与 √2、√5 的绝对差均不超过 0.000005，单位沿用模型坐标。三份导出均为 3,302 字节，仅创建时间行不同。检查了 6 个节点坐标、2 个壳的连接顺序与零件号、两个零件、四个集合、壳厚和弹性材料基本字段。检查未覆盖求解结果。日志摘录将本次作业的本地目录写成 `$JOB`，原始日志与文件清单均单独留存摘要。

此次由 MCP 按名选择一个块，再由原生命令文件解释器解析参数。没有把多块文件直接交给 Macro/Exec，也没有使用交互式拾取。[独立原生面板试验](../a05-panel/report.md)另行记录。该样例来自仓库，不计入五份外部课程宏。后续修改的代码需单独复测。

以下命令只检查历史 Git 对象、本机文件的选择与绑定逻辑、模型身份守卫和数值回显。

```powershell
python -m pytest -q tests/test_mcp_macro_contexts_evidence.py
```
