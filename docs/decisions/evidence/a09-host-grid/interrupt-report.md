# A09 调用方中断时，哪些参数组会重新执行

取 [Example 14](https://lsdyna.synopsys.com/example-14/) 的[同一张 50 组参数表](../a09-serial-grid/observations.json)，在提交 `b4574709761d16d133ba3e86a6c622023f97fef5` 上按以下顺序执行。仅使用主机关键字后端和两个工作线程。通过进程内的完整接口及 compact 的 `execution="direct"` 路由调用 `run_sweep`，没有启动 LS-PrePost、调用求解器或进行并行原生压力测试。

| 调用 | 本轮派发 | 累计单组回执 | 累计单组文件 |
| --- | --- | ---: | ---: |
| full 首次执行 | c00 至 c22 | 23 | 46 |
| compact 调用方中断 | c23、c24 | 25 | 49 |
| full 续跑 | c25 至 c49 | 50 | 99 |
| compact 再次续跑 | 无 | 50 | 99 |

第二次调用中，测试程序在两个工作线程均已领取工作、尚未写完时，通过 Python 的 `_thread.interrupt_main()` 在调用线程触发 `KeyboardInterrupt`。工作线程随后完成各自的写入。已启动的 c23 测距成功，c24 的起止节点同为 161，按预期失败。此时汇总文件仍为首次调用的版本。没有新派发 c25 及其后续参数组。

恢复时保留先前 25 份回执，包括 c24 的失败原因。每次执行结束后，均逐个比较已经存在的单组文件摘要和纳秒修改时间。最后一次续跑未改动 99 份单组文件、模型快照、父作业记录、CSV 或 SVG。与[前次两阶段恢复](schema2-report.md)对照，[本次汇总表](interrupt-summary.csv)仅计划摘要不同。

[本次回执](interrupt-observations.json)保留四次调用的派发及完成顺序、各阶段文件清单摘要和 127 份本地文件的总清单摘要。前次在写入距离文件后、写入单组回执前直接退出，覆盖的故障时刻与本次不同。可执行 `python -B -m pytest -q tests/test_sweep_host_grid.py tests/test_sweep_interrupt_dispatch.py` 复核归档与调度行为。
