# A07 复用同一节点参数的双测距回放

在 Windows 版 LS-PrePost 4.13.0.1 上，使用[双壳片模型](../../../../examples/native/part_sets/panels.k)和两个独立的无图形进程。两次均读到 6 个节点、2 个壳单元和 1 个状态，退出码为零。[脱敏回执](observations.json)记录原生测量行、程序与产物摘要。[离线测试](../../../../tests/test_recording_linked_evidence.py)直接读模型坐标，复算两个方向向量和欧氏距离，距离相对误差上限为 10⁻⁵。

沿用[先前的 GUI 录制](../a07-panel-recording/report.md)。按已保留的六条命令和 CRLF 重建 98 字节，逐字节摘要一致。第 7 行追加与原负对照相同的 `genselect clear`。本轮没有新的人工作业录制。

通过 compact MCP 的 `record_to_recipe` 将第 5 行的起点和第 6 行的终点绑定为 `reference`，第 5 行终点绑定为 `target`。第 6 行起点固定为 37。转换移除两条纯视图命令，第 7 行仍为 `unverified`。核对原文、两处替换位置、模型、输出合同和生成的测试后，按 YAML 与模板的联合摘要回放。两份原生日志都保留第 7 行。

| 执行入口 | reference | target | 第一次测距 | 第二次测距 |
|---|---:|---:|---|---|
| compact MCP `run_recipe` | 11 | 23 | 11 → 23，1 | 37 → 11，1.41421 |
| 生成的 `test_recording_l2.py`，pytest 1 项通过 | 41 | 53 | 41 → 53，2.23607 | 37 → 41，1 |

实际运行时 HEAD 为 `82a17e5`，已暂存的源码树为 `c1409ea97fd61a72924a03546502d91712b63200`。本地后续提交 `d97ecec` 保存同一棵树，供核对源码。结果只覆盖本表列出的批处理命令和版本。未知命令的业务效果、其他模型及其他版本仍需单独验证。
