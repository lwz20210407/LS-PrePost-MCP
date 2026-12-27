# A07 从 GUI 原生命令录制到两组批处理

在 Windows LS-PrePost 4.13.0.1 中，使用提交 `3be03cd9c772762c03c14fcb9b51b1caed88efb5` 的干净源码和[双壳片模型](../../../../examples/native/part_sets/panels.k)。通过 full MCP 新建独立的 Win32 GUI 会话并打开模型。程序向该进程的命令框逐条发送七条命令，等待每条命令写入原生日志。全程使用非交互桌面、独立工作区和临时配置。输入由程序发送，没有模拟人工点击。

[脱敏记录](observations.json)保留了每步的累计字节数及摘要。开始录制时，`lspost.cfile` 已有 1,938 字节。核对原文件标识和前缀后，停止录制得到 115 字节的 CRLF 原文，托管步骤为零。原会话正常关闭后再次核对原文。

| 原行号 | 命令 | 转换处理 |
| --- | --- | --- |
| 1、2 | `top`、`shad` | 移除纯视图操作 |
| 3、4 | `measure axes set 0`、`measure scalefactor 1` | 保留测量设置 |
| 5 | `measure dist N11 N23` | 起点绑定 `reference`，终点绑定 `target` |
| 6 | `measure dist N37 N11` | 终点共用 `reference` |
| 7 | `genselect clear` | 保留原文，标为 `unverified` |

[上一轮](../a07-linked-measurement/report.md)的第七行来自手工追加的副本。这次第七行也由真实 GUI 进程记录，七行原文与旧副本逐字节相同。full 与 compact 均通过 `record_to_recipe` 读取刚才保存的 `native.cfile`，生成原录制、CFile 模板、配方定义、逐行审计及 L2 测试骨架。导入过程没有执行命令。两份配方分别包含其自身的作业 ID，模板和测试骨架的字节完全相同。

核对 compact 生成的定义、模板、参数和模型后，按定义与模板的联合摘要串行回放。每次使用独立的 `c= -nographics` 批处理进程。生成测试通过专用环境变量传入另一组参数及复核摘要，pytest 返回 1 项通过。

| 入口 | reference | target | 第一次测量 | 第二次测量 |
| --- | ---: | ---: | --- | --- |
| compact MCP `run_recipe` | 11 | 23 | 11 → 23，1 | 37 → 11，1.41421 |
| 生成的 `test_recording_l2.py` | 41 | 53 | 41 → 53，2.23607 | 37 → 41，1 |

两次均为 6 个节点、2 个壳单元、1 个状态，退出码 0。独立复读模型节点坐标，逐个核对有符号分量，距离相对容差为 10⁻⁵。两次均读到完整的第七行回显。这只能确认该未知行得以回放，不能据此判断它的所有业务效果。

[离线回归](../../../../tests/test_gui_recorded_recipe_evidence.py)核对源码对象、逐行摘要、两份配方的五个文件及四次几何测量。核查前后，本机留存的 152 份原始文件摘要和修改时间均未变，用户偏好设置未变。文件中途创建、截短、替换、原位改写及编码边界由[主机测试](../../../../tests/test_session_recording_capture.py)覆盖，本次原生日志采用追加方式。
