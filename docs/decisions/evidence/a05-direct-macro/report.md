# A05 在两个 MCP 上下文中执行同一份原生宏

2026-12-28 在私有桌面、独立临时配置中用 LS-PrePost 4.13 串行复测。
来源为 [panel.mac](../../../../examples/native/part_sets/panel.mac) 和
[panels.k](../../../../examples/native/part_sets/panels.k)。完整记录在
[observations.json](observations.json)，对应干净提交 `c7e5663c553718f81328e42108cf388ac7cf07bf`。
可执行文件版本资源为 4.13.0.1，启动横幅显示 v4.13.4。

| MCP 请求 | Inspect 参数 | 原生回显 | 导出模型和检查 |
| --- | --- | --- | --- |
| full 的批处理 | 默认 N11 到 N37 | (1, 1, 0)，1.41421 | selected.k，6 节点、2 壳单元、1 状态 |
| compact 的已有会话 | 指定 N53 到 N41 和 diagonal.k | (−2, 1, 0)，2.23607 | diagonal.k，检查点和活动模型均在当前作业目录，随后关停自建进程 |

两次实际请求都是 `run_script(language="macro", macro_name="Inspect")`，传入含两个块的完整源码。
后端把选中的宏及参数编译到 CFile，未执行 AUnused 或生成 other.k。
会话执行前，参数声明与保存命令中的两个路径都已绑定到同一作业目录。
原生批处理引擎本身返回 unverified，MCP 另行核对声明产物和计数，两个响应各含一个 verified 产物。
独立的只读复核逐一读取 157 个原始文件的清单，比较输入和两份导出模型的节点坐标、壳连接、
材料、截面、部件和四个集合。两次测距与输入坐标独立计算的值相差均不超过 0.000005。
未给定单位制，距离沿用输入数值。

[旧的依赖宏及会话失败记录](../a05-mcp-contexts/observations.json)继续保留。
本次仅覆盖具名块与字面参数，未验证工具栏 Macro/Exec、交互拾取或课程宏数量。
复核命令为 `python -m pytest -q tests/test_direct_macro_receipts.py tests/test_script_macro_session_save.py tests/test_mcp_macro_contexts_evidence.py`。
