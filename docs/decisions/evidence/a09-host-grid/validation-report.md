# A09 配方校验与保存逻辑改动后的主机复测

在干净提交 `a6dde2a55e0040b92b77af25596cbc47468134ff` 重放两组独立的主机扫描。两个新父作业各运行 50 行，保留各自的失败行。1,381 份文件的快照为 `29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734`。与[上轮复测](schema2-report.md)相比，24 份绑定文件中仅 `automation/recipes.py` 和 `domain/model/persist.py` 变动。复核程序仅使用 Python 标准库，独立核对各阶段的请求、响应、文件字节和修改时间。

## 双工作线程中断恢复

在 [Example 14](https://lsdyna.synopsys.com/example-14/) 上，对 7 × 7 网格的距离逐行计算，另插入一行同起止节点的反例。四次请求分别执行初次提交、受控中断、恢复和重复恢复。中断前已经落盘的 25 份回执均保留，重复恢复没有改动已完成文件。[检查记录](validation-observations.json)与[扫描表](validation-summary.csv)保留了 49 个成功结果和第 25 行的错误信息。196 个距离与分量和[先前 4.14 记录](../a09-serial-grid/summary.csv)的最大绝对差为 `4.328e-10` 以内。图中有 49 个点，失败位置断开。

## 发布前校验

对另一份模型使用完整和精简 MCP 接口发起七次请求。初次完成 20 行，第 18 行保留输入错误。第 35 行回执写入后，受控修改首行的距离文件，发布被拒，连续两次恢复均明确指出损坏文件。还原后再次恢复并重复查询，[结果表](../a09-publication-guard/validation-summary.csv)保留 49 行成功与 1 行失败。两组三行反例分别修改 `distance.csv` 和 `case.json`，均未误报成功。此前两个误报和早期诊断失败仍见[历史记录](../a09-publication-guard/report.md)。

[发布检查记录](../a09-publication-guard/validation-lines.json)和[双线程记录](validation-observations.json)绑定相同的产品源码，作业和输入彼此独立。本轮仅使用关键词后端，未启动 LS-PrePost 或求解器。原生并发、其他版本和正式验收均不据此更新。
