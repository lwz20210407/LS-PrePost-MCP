# VTK 半球拉深的场量与能量复测

在干净提交 `e0cb46c8` 对 [VTK 原始输入](host.json) 重跑三组 MCP 请求。compact 首先只读原文件，随后 full 与 compact 各自另建一份兼容副本。原文件三次读取均保留 `ndim` 拒绝。兼容副本只改第 44 个零基字节，并对照 16 个原始数组。这是离线验证，未启动原生程序或求解器。

复现时以同一输入目录依次调用 `python -m examples.workflows.hemi_draw INPUT OUTPUT --profile compact`、`python -m examples.workflows.hemi_draw INPUT OUTPUT --profile full --legacy-copy` 和 `python -m examples.workflows.hemi_draw INPUT OUTPUT --profile compact --legacy-copy`。每次选择不同的新输出目录。

旧示例因新增 `sliding_ratio` 而拒绝当前 CSV。修订后以原 GLSTAT 的滑移界面能和内能独立计算比值，逐行核对 87 个有效值与 34 个空值。按打印时间精度匹配到 31 个状态，第 32 个状态没有对应 GLSTAT 采样。第 2 至 31 个状态两种记录的总能量定义不同，保留原差异。

每个兼容副本导出两张各 1,453 行的单元表和 12 条各 32 点的时程。单元表逐行核对 17 位有效数字、单元号与删除标记。另在内存中按原 9 位有效数字输出格式复算历史摘要，去掉新增的 `components`、`state_index_base`、`native_comparison` 三个元数据项。能量表历史摘要仅排除新增滑动比值列。三张表均与历史记录一致，时程全文件摘要保持不变。

[复测差异](replay-d68h.json)记录新的作业、清单与 CSV 摘要。作业次序为原始清单、能量、兼容清单、两张场量表、四组时程。测试从历史记录重建各份报告，逐份核对本次完整 JSON 的规范化摘要。
