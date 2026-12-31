# Q02 / Q03 / Q04 · 实体等效应力与实际云图核对

[无图形核对程序](../../../../examples/workflows/solid_fringe.py)接收完整 d3plot 族和 1 起算的状态。按实体用户 ID 核对 Q03 数值、Q04 存活标记和 LS-PrePost 原生数值。最后从原生 PNG 读回标题、时间、极值、极值单元 ID 和 11 个色标刻度。支持 Windows 上已验证的两种 3300 × 2550 版式。没有会话依赖，只有显式传入可执行文件才执行。

## 复现

在含 Lasso 的项目环境中执行。每次使用不同的新目录，结果族目录只读。输出目录中的 `summary.json` 只在全部核对通过后写入。使用 `jobs.render` 指向 `work/jobs/<id>/fringe.png` 和同目录 `native.csv`。读入器的存活和全部 CSV 分别见 `jobs.reader` 和 `jobs.population`。

```text
python -m examples.workflows.solid_fringe --source "<Bolt_B_Explicit/d3plot>" --part-id 10 --state 102 --native-executable "<exe>" --output "<new-directory>"
python -m examples.workflows.solid_fringe --source "<d3plot_projectile/d3plot>" --state 16 --view right --native-executable "<exe>" --output "<another-directory>"
python -m examples.workflows.solid_fringe --source "<result_files/d3plot/d3plot>" --state 22 --native-executable "<exe>" --output "<third-directory>"
```

在[实测清单](checks.json)查看固定来源、族摘要、各次作业编号、原生表、两份读入器表和 PNG 摘要及读图结果。族摘要按入口文件和续卷文件名排序，将文件名、制表符、该文件 SHA-256 和 LF 逐行拼接为 UTF-8 后计算 SHA-256。来源是 [Bolt_B_Explicit](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)、[Ansys 侵彻结果](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)和[Ansys 实体结果](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot)。不提交输入和原图。

## 本机串行验证

| 结果与范围 | 状态 | 每次存活/总数 | 最小值 EID | 最大值 EID | 版本 |
|---|---:|---:|---:|---:|---|
| Bolt，部件 10 | 102 | 784/784 | 100028 | 100248 | 4.10、4.11、4.12、4.13 |
| Bolt，部件 10 | 60 | 784/784 | 100103 | 100394 | 4.13 |
| Bolt，部件 10 | 76 | 784/784 | 100099 | 100640 | 4.13 |
| Ansys 侵彻，全体 | 16 | 5050/5664 | 305 | 1722 | 4.10、4.11、4.12、4.13 |
| Ansys 侵彻，全体 | 15 | 5050/5664 | 305 | 1722 | 4.13 |
| Ansys 实体，全体 | 22 | 548/548 | 9 | 391 | 4.10、4.11、4.12、4.13 |

15 次运行核对 32,146 行存活实体。数量含同一输入的不同版本。结果沿用原存储单位，每个实体只有一个存储点。关闭平均，按存活实体极值设色标。已用保留的原始作业离线核对存储数组维度、实际启动的命令文件、脚本和执行回显。逐 ID 比较原生值和读入器值，相对容差 1e-6，零值必须一致。原生数值来自 SCL，CSV 中请求的时间由脚本填写，另以两后端时间轴、当前状态原生断言和 PNG 标注核对。4.10、4.11 的文件版本字符串与固定资源字段有差异，按文件字符串分组。

[固定版式读取器](../../../../examples/workflows/fringe_readback.py)按已知字形像素掩码辨识文字，并检查十个离散颜色区间。数值按实际显示精度的半个末位单位比较。时间 5 或 6 位有效数字，极值 6 位，刻度 4 位。中央 60% 宽高范围中着色像素须达 0.5%，用于排除空白窗口。待识别区域出现未知字形、检测到文字重叠、图片含透明像素或尺寸不合要求时拒绝。无法检测任意区域的遮挡。极值 ID 必须指向实际达到该值的实体，允许并列。

## 对照和边界

- Bolt 第 102 态未隔离部件时，数值表摘要与正确作业完全相同，PNG 却报最小值 0、EID 200000。显式隔离部件 10 后得到 0.00908388、EID 100028。两张图色标相同，单看色标会漏报。
- 侵彻第 16 态的原生可见性返回 5,664 个实体。按存储标记排除 614 个删除实体。只有原生 ID 集恰好等于全部或全部存活 ID 集时才继续。保留存活零值，拒绝未知 ID、重复 ID、部分缺失或只掺入少数删除 ID。
- 同一侵彻模型在等轴测下网格遮挡刻度，程序拒绝。右视图能读完。第 15 与 16 态极值和色标一致，时间为 69.9776 和 70.0279，仍需核对状态和时间。标题记录未证明 Part 身份的输入只允许全体范围。
- 此处没有逐像素到实体的映射，也未验证壳层、多个积分点、其他变量、任意视角和不同字体。公开 API 的完整 Q02 验收仍在进行。相关[读图回归](../../../../tests/test_fringe_readback.py)和[跨来源回归](../../../../tests/test_solid_fringe.py)可离线运行。
