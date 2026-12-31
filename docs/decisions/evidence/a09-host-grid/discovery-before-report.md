# A09 两个主机工作线程的 50 行中断恢复

`run_sweep` 在提交 `e4a759614b7c245a4ab585e2f3783d4b28644208` 上使用 `keyword` 后端，设置 `workers=2`。四次独立 MCP stdio 进程按顺序处理同一个父作业。[原始参数表](../a09-serial-grid/observations.json)和公开 Example 14 模型与[上次 4.14 串行原生实测](../a09-serial-grid/report.md)相同。本轮未启动 LS-PrePost 或求解器，主机线程数不能用来证明原生并发。

| 阶段 | 客户端 | 退出码 | 已生成文件与断点 |
| --- | --- | ---: | --- |
| 首次执行 | full | 0 | 完成前 13 行，保存 26 份结果与回执 |
| 中断 | compact | 77 | 第 25 行两节点相同被拒绝。在第 26 行距离文件写完、案例回执写入前结束自有服务进程。此时有 25 份回执和 25 份距离文件 |
| 恢复 | full | 0 | 复核第 26 行已有距离文件并补写回执，继续余下 24 行。49 行成功，1 行失败 |
| 再次恢复 | compact | 0 | 99 份逐行文件和 4 份汇总及输入文件的时间戳、字节摘要均保持不变 |

[独立复核](discovery-before-observations.json)核对 142 份本地原件。每一阶段都保存当时的时间戳和字节摘要清单散列。回归从最终清单重建各次断点并验证未改写。中断发生时没有原生子进程。四次实测范围限于已记录的故障点，未验证任意外部进程后续再写等情况。

[本次汇总](discovery-before-summary.csv)按输入次序保留同点反例，因此总体状态为 `partial`。独立复读原始网格的 324 个节点坐标，检查 49 个有效节点对的三项有符号分量及距离。196 个值均与主机输出一致，对照 4.14 原生串行结果最大绝对差小于 4.328 × 10⁻¹⁰。单位沿用模型。[距离图](../a09-serial-grid/distance.svg)与本次生成的 SVG 在统一换行后字节相同，失败行处断开。

运行 `python -m pytest -q tests/test_sweep_host_grid.py tests/test_a09_publication_evidence.py tests/test_sweep_process_recovery.py` 可复查来源、原始参数、四阶段断点和既有损坏反例。
