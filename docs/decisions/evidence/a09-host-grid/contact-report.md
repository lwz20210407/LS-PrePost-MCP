# A09 配方检索和速度校验更新后的 50 行参数表复测

[实测记录](contact-observations.json)与[结果表](contact-summary.csv)来自干净提交 `426616d8770b2c9db0ccd2f9e13104891230b436`。输入与[历史串行原生实测](../a09-serial-grid/report.md)相同，取自 [LS-DYNA Example 14](https://lsdyna.synopsys.com/example-14/)。本轮使用 keyword 后端和两个主机工作线程。没有启动 LS-PrePost 或求解器，不能证明原生多进程并行。

| 阶段 | MCP 入口 | 服务退出码 | 已保留的逐组文件 |
| --- | --- | --- | --- |
| 先完成 13 组 | full | 0 | 26 |
| 第 26 组测量落盘、回执写入前退出 | compact | 77 | 50 |
| 读取已有测量并完成余组 | full | 0 | 99 |
| 重复续跑 | compact | 0 | 99 |

独立读取程序核对了 142 份原始文件。中断时已有 25 份回执，另有第 26 组的测量文件。续跑沿用这些文件，重复调用未改变 50 份回执和 49 份测量的内容或修改时间。第 25 组的两端节点同为 161，按预期失败，表格中该行没有测量值，曲线上有缺口。其余各组的三个分量与距离均由模型坐标独立复算，196 个值与旧串行原生记录的最大绝对差约为 4.33 × 10⁻¹⁰ 模型单位。

相对[保存模块复测](persistence-report.md)，24 个绑定文件中 `automation/recipes.py`、`automation/velocity_sweep.py`、`domain/model/geometry.py` 和 `server.py` 有变化。五次主机测量都使用独立作业号和工作目录，去除各自已验证的计划摘要后，50 行的每列均与历史结果相同。本表只检验几何测量与恢复。速度配方独立检查编辑回执及写出的关键词。旧版本的原件和断言保留。校验仅涵盖各次读取和发布前的核对，外部进程仍可能在最后一次核对后再写入。

可用 `python -m pytest -q tests/test_sweep_host_grid.py tests/test_sweep_aggregate_recovery.py tests/test_sweep_interrupted_measurement.py` 核对公开记录、连续中断和损坏输出处理。需要完整 Git 历史才能检查原始源码。
