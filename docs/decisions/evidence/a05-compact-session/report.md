# A05 批处理与显式 GUI 会话中的宏绑定

在提交 `89cbcc18cd8690277f0d57c24bec17aa853609e3` 上，分别通过 full 和 compact 两种 MCP 客户端运行[双块宏](../../../../examples/native/part_sets/panel.mac)。两次均只选择 `Inspect`，加载同一份[两部件模型](../../../../examples/native/part_sets/panels.k)，在 LS-PrePost 4.13.0.1 中串行执行。

| 调用 | 参数来源 | 节点 | 独立几何参考 | 原生日志 | 导出文件 |
| --- | --- | --- | --- | --- | --- |
| full 的 `run_script` | 宏内默认值 | 11 → 37 | √2 | 1.41421 | `selected.k` |
| compact 的 `lspp_run_operation` | 覆盖数值和文件名 | 53 → 41 | √5 | 2.23607 | `diagonal.k` |

compact 先按 `execution="gui"` 查询会话参数并预览。尝试同时传入 `context="batch"` 时，参数验证拒绝了冲突请求。随后在专用桌面创建的会话里执行，核对模型身份、保存目录与结果后关闭会话。两份关键字输出均保留六个节点、两个壳单元、四个集合及部件、材料和截面。用户设置在执行前后保持一致。

[回执](observations.json)保存两份请求、命令轨迹、作业身份和 161 份私有文件的清单摘要。与[前次执行](../a05-direct-macro/report.md)对照，脚本、绑定、几何和测量结果一致。批处理引擎的通用状态仍为 `unverified`，此处的成功依据是 MCP 产物校验与独立测量回读。由主机选块并展开为 CFile，本次未验证 LS-PrePost 的 Macro/Exec 界面直接解释整份文件，未更改 A05 验收状态。
