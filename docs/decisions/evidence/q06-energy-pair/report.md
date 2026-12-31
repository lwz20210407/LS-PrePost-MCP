# Q06　GLSTAT 与 MATSUM 的 ASCII 能量核对

三组公开输出共 1,215 项能量对照，其中 138 项超出显示精度允许的差异。独立复核从原始数字重新计算，逐项确认了这 138 处差异，也确认其余 1,077 项落在界内。18 个导出作业的 3,645 行数据均与原件相符。

## 来源与复现

使用 [K-agent 固定版本中的公开算例](https://github.com/LLK-LL/K-agent/tree/ef4235c60f0e09619b3005346e5c6a0ec13653f4/skills/lsdyna-kfile/template_build)及其 [MIT 许可](https://github.com/LLK-LL/K-agent/blob/ef4235c60f0e09619b3005346e5c6a0ec13653f4/LICENSE)。[核查记录](observations.json)列出六份原件的固定链接、Git blob 标识、字节数与 SHA-256，附三个结果 CSV 的 SHA-256 和逐分量统计。原始输入、导出文件及作业日志均留在仓库外。

工作流为 `examples/workflows/energy_reconciliation.py`，回归用例为 `tests/test_energy_reconciliation.py`。在项目环境中，将各例的 `glstat` 和 `matsum` 原样保存在仓库外同名目录。先创建输出父目录，把下列 `CASES` 和 `OUT` 替换为输入及输出父目录，每次使用新的输出子目录。

```text
python -B -m examples.workflows.energy_reconciliation CASES/cold_start --output OUT/ball --profile full
python -B -m examples.workflows.energy_reconciliation CASES/drop_e2e_full --output OUT/block --profile compact
python -B -m examples.workflows.energy_reconciliation CASES/drop_e2e --output OUT/short --profile compact
python -B -m pytest -q tests/test_energy_reconciliation.py
```

三个公开样本各有超界项。按命令行约定，工作流写出 `energy.csv` 和 `summary.json` 后应返回退出码 2。每例独立执行。接口配置来自工作流摘要。作业收据显示使用 `extract_database` 的 `ls-dyna-ascii` 后端。此项验证读取现有输出，未启动求解器或 LS-PrePost，未覆盖二进制数据库或原生软件版本。

## 核查结果

| 输入 | 接口 | 时刻数 | 两库印出时刻不同 | 导出行 | 能量对照项 | 动能超界 | 内能超界 | 沙漏能超界 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| cold_start | full | 201 | 178 | 1,809 | 603 | 0 | 1 | 0 |
| drop_e2e_full | compact | 201 | 182 | 1,809 | 603 | 134 | 2 | 0 |
| drop_e2e | compact | 3 | 2 | 27 | 9 | 0 | 1 | 0 |
| 合计 | | 405 | 362 | 3,645 | 1,215 | 134 | 4 | 0 |

三组输入代表球体和块体跌落两个工况。`drop_e2e` 与完整块体例的原件哈希不同，但本次核对的三项能量和两库时间轴恰好重复完整例的前三点。合计保留了这组短记录。

- 块体完整例的动能在第 68 至 201 行连续超界。第 68 行全局动能与分项总和相差 7.63，舍入界为 0.06，超出 7.57。
- 三例的首行内能均相差 2 × 10⁻²⁰。MATSUM 两个分项均印为零，按零值精确的约定计入超界。
- 完整块体例另一处内能超界在第 67 行，差值绝对值为 6 × 10⁻¹⁰，界为 5.5 × 10⁻¹⁰。内能绝对差最大的是第 109 行，0.05 仍在 0.055 的界内。每个分量的行号都从 1 开始。

## 复核方法与边界

复核程序逐行读取 GLSTAT 周期、MATSUM 时间块及图例，以精确分数表示原文数值。非零值取末位半个单位为半径，零值取零半径。对两条时间轴枚举所有时刻组合，405 对同序时刻的闭区间都相交，其他组合均不相交。未插值或采用最近时刻替代。

每个时刻按原文 `mat.#` 1 和 2 累加分项区间的上下界，再与 GLSTAT 区间求交。区间不相交时记录两区间之间的距离。所有导出值、时刻、编号、首次超界行、最大超界量及所在行、最大绝对差及所在行均已核回。原件、暂存副本和作业输入摘要一致。复验的 18 个作业编号均为新编号，18 份导出 CSV 和三份对照 CSV 各自与首轮结果逐字节相同。

另用合成数据复验了量级跨度过大时的误判。原先使用 28 位十进制精度会漏掉 0.99995 的超界量。修订后比较函数在局部使用 240 位精度，调用方设为 10、28 或 240 位时，超界量都与精确分数一致。另一个指数覆盖 −99 到 +99 的正负抵消样例也全部相符。

工作流要求两文件的标题与求解器版本行匹配，每个时间块的 `mat.#` 顺序固定。相同标题和版本无法单独证明来源于同一次运行。编号沿用原文，不映射至模型材料卡。时间和能量均按原单位比较。超界仅表示上述显示精度假设无法解释差异，不能据此判定物理能量不守恒。
