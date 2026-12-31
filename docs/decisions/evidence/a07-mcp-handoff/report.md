# A07 已录 GUI 命令交给批处理前的复核

[观测记录](observations.json)对应提交 `c7e5663c553718f81328e42108cf388ac7cf07bf`，
2026-12-28 在自建 4.13 GUI 和隔离桌面实测，随后串行启动两个独立的无图形批处理。
[上次录制](../a07-gui-capture/observations.json)的行内容和检查规则继续保留。

本次用 Win32 向 LS-PrePost 命令输入框 30827 逐行提交七条指令，通过 MCP 开始和停止录制，
收集 115 字节 CFile。没有手工鼠标操作，也没有托管工作流步骤。

| 入口 | 原生录制内容的处理 | 实测状态 |
| --- | --- | --- |
| import_command_recording | 前两行视图命令可转为 GUI 步骤，第 3 至 6 行没有已验证的类型转换 | needs_review |
| inspect_workflow | 拒绝执行不完整的 GUI 工作流 | invalid，未执行 |
| record_to_recipe | full 读原始 CFile，compact 读导入任务冻结的副本。两个入口都显式指定三处字段，复用 reference 节点参数 | 均仅生成配方。删除视图行 1、2，保留第 7 行 genselect clear 并标为 unverified |

批处理转换不会自动执行。调用方须检查命令、模型 ID 和参数，按相应的 review_sha256 单独请求执行。
本次测试脚本完成这些检查后使用 [双壳单元模型](../../../../examples/native/part_sets/panels.k) 核对原生回显和节点坐标。
compact 的 run_recipe 以 11、23 测得 1 和 1.41421，生成的 L2 测试改用 41、53 测得 2.23607 和 1。
每组第二个距离都从节点 37 连到本组的 reference。每次均核到 6 节点、2 单元、1 状态。
这四次测距验证了参数替换。未单独读回选择缓冲区，第 7 行的语义仍未验证。
两个独立批处理作业各退出 0，自建 GUI 已关闭，用户配置摘要未变。

离线复核可运行 `python -m pytest -q tests/test_gui_recorded_recipe_evidence.py tests/test_recording_import_migration.py tests/test_recording_linked_evidence.py`。
