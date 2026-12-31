# A09 串行批处理在第二组写回执前中断并恢复

2026-12-27 在 Windows 上，使用提交 `316b4d01a6f2c5885a64ab74412208c3d792b714`、LS-PrePost 4.13.0.1 和真实 MCP stdio。程序采用 `c -nographics`，每次都在独立工作目录中运行，使用私有配置副本。四次执行均正常退出，时间区间互不重叠。

## 输入与核对

模型来自 [LS-DYNA Example 14](https://lsdyna.synopsys.com/example-14/)，取[公开压缩包](https://lsdyna.synopsys.com/wp-content/uploads/dynaexamples/ex_14_solid_elform_1.k.zip)中的 `ex_14_solid_elform_1.k`。[模型登记](../a08-measurements/models.json)与原件 SHA-256 一致，含 324 个节点和 192 个实体单元。直接读原文件 `*NODE` 的 8、16、16、16 字符固定列，独立计算终点减起点的三个分量和距离。数值沿用模型单位。

| 组号 | 标识 | 起点 → 终点 | 原生距离 | 处理结果 |
|---|---|---|---:|---|
| 0 | thickness | 1 → 4 | 1 | 首次调用已归档 |
| 1 | diagonal | 46 → 324 | 11.54369717 | 中断后复用原生输出并补写父级回执 |
| 2 | invalid | 1 → 1 | — | 同点请求由主机拒绝，没有启动原生程序 |
| 3 | reverse | 16 → 1 | 3.881043674 | 继续成功，Y 与 Z 分量为负 |
| 4 | across | 4 → 324 | 14.14213562 | 继续成功，Z 分量为零 |

四组有效分量与距离均符合相对容差 10⁻⁶，零值要求相等。最大距离绝对误差小于 3.731 × 10⁻⁹。[汇总 CSV](summary.csv)保留原生子作业 ID 及测量文件相对路径。[对比曲线](distance.svg)在失败组断开。

## 中断边界与复核

1. 复制原件到独立工作区的 `plate.k`。按表的顺序传入 `cases`，每项含 `id` 及 `parameters.start_id`、`parameters.end_id`。固定 `recipe=node_distance`、`backend=lsprepost`、`workers=1`、`launch_mode=c`。第一次由 full 调用 `run_sweep`，`max_cases=1`，得到一组成功、四组待执行。
2. 以同一参数与 `resume_job_id` 在一次性 compact 服务器中通过 `lspp_run_operation` 的 direct 模式续跑，仍限一组。测试只在该服务器进程中拦截 `sweeps.atomic_json` 对 `c01/case.json` 的写入。确认子作业退出码为 0、测量与配方回执摘要有效后，在写入前调用 `os._exit(77)`。原有总表仍标记第二组待执行。
3. 新的 full 服务器不限组数地恢复。第一组的 30 个文件未变。中断时前两组共 59 个文件的摘要及修改时间均未变。第二组新增父级回执与中断前准备写入的内容逐字段一致。无效行单独失败，其余行继续。
4. 新的 compact 服务器再次恢复。返回内容与上次相同，五组目录的 121 个文件摘要和修改时间全部保持一致，原生执行次数保持 4。整体状态为 `partial`，对应 4 成功、1 失败。

[脱敏记录](observations.json)包含四个阶段的文件清单摘要，以及用于逐项比较的 25 个关键文件的时间和摘要。保留原生执行回执、测量文件和程序的摘要，省略本机路径、配置及原始日志。[离线测试](../../../../tests/test_serial_sweep_evidence.py)可重建各组程序、测量 CSV 和对比曲线，并验证中断边界与旧记录。原来的[两进程并发实测](../a09-parallel/report.md)和[独立客户端扫描](../a09-recipe-sweep/report.md)仍单独保留。

本轮复核的范围是原生子作业正常结束后、父级回执写入前的主机异常退出。未模拟 LS-PrePost 崩溃、断电或多个并发子作业同时中断，未调用求解器。
