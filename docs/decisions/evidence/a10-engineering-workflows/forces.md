# 公开力时程复算与结果核验

`check_force_runs.py` 只使用 Python 3.11 标准库，核对八份已固定哈希的 ASCII 原文。它不需要产品代码或 LS-PrePost，不执行宏、求解器或下载的脚本，不将读取器输出作为期望值。范围限四个碰撞盒设计和四次头盔摆锤仿真，来自两个项目。

## 来源与单位

每行的来源链接指向固定提交。将原始文件按原字节保存为 `<inputs>/<case>/<database>`，保留文件名与换行。输入目录、MCP 工作目录、交互式 HTML 和原始数据均放在仓库外。SHA-256 在核验脚本的 `CASES` 中，避免把 GitHub 网页、相似设计或换行变化当作同一个文件。

| case | database | 取值范围 | 每侧或截面时刻数 | 末时刻 |
|---|---|---|---:|---:|
| crash-d12-p13 | [rcforc](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/data/D12_Position13_3mm/rcforc) | 接触 48 双侧 | 1001 | 0.0299997 s |
| crash-d12-p15 | [rcforc](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/data/D12_Position15_3mm/rcforc) | 接触 48 双侧 | 1001 | 0.0299998 s |
| crash-d12-p30 | [rcforc](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/data/D12_Position30_3mm/rcforc) | 接触 48 双侧 | 1001 | 0.0299997 s |
| crash-d16-p15 | [rcforc](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/data/D16_Position15_3mm/rcforc) | 接触 48 双侧 | 1001 | 0.0299998 s |
| helmet-r2 | [secforc](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run2/pendulum/secforc) | 截面 1 | 250 | 24.9005 |
| helmet-r3 | [secforc](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run3/pendulum/secforc) | 截面 1 | 250 | 24.9005 |
| helmet-r10 | [secforc](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run10/pendulum/secforc) | 截面 1 | 166 | 16.5003 |
| helmet-r12 | [secforc](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run12/pendulum/secforc) | 截面 1 | 135 | 13.4002 |

[碰撞盒原报告](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/docs/technical_report.md#L92-L94)声明力和时间为 N、s，压缩力取第 48 号接触 SURFA 侧的负 Z 向力。该轴向峰值按表格顺序分别为 174031、174984、175726、168462 N，与[作者报告的原始压缩力峰值](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/docs/technical_report.md#L122-L128)一致。工作流的合力采用 XYZ 欧氏范数。第 38 号单面接触合力未定义。

头盔选用同一项目中四组不同的 scale、rotate、slack 组合，参数记录在各文件同目录的 `params`。保留 `ac ID 33377` 及 `as_stored`，不推断基底或单位。不确定短记录终止的原因，只核对实际写出的区间，不能外推到 250 个时刻或认定求解完整。

## 复算和检验

下列命令从仓库根目录执行。`FORCE_INPUTS`、`FORCE_RUNS`、`REFERENCE_JSON` 与 `AUDIT_JSON` 由调用者提供。输出文件路径必须是新文件。省略 `--output` 时打印 JSON。

```powershell
python -B tools/check_force_runs.py --inputs "$env:FORCE_INPUTS" --output "$env:REFERENCE_JSON"
python -B tools/check_force_runs.py "$env:FORCE_RUNS" --inputs "$env:FORCE_INPUTS" --check-jobs --output "$env:AUDIT_JSON"
```

第一条按原文固定列读取 XYZ、时间与截面打印模长，以有理数计算每段梯形积分，得到分量累计冲量。报告首次合力峰值、时刻、同一行的 XYZ 和末冲量。SURFA 对应 0，SURFB 对应 1，保留两侧独立原值。两侧相加可有 1 N 残差。

第二条核对 `<runs>/<case>/report/summary.json` 和每个 CSV。加 `--check-jobs` 时还读取 `<runs>/<case>/work/jobs/<id>/job.json` 和 `database.csv`。用 `--profile compact` 或 `--profile full` 可限制本批入口。核验预期涵盖 8 组、12 条时程、8,809 个样点、26,427 个三向力值和 26,427 个分量累计冲量值，含 36 个末冲量。全部保留作业时有 36 个主机作业。

时刻和直接打印的值在转换成浮点数后要求完全一致。派生合力相对容差 1e-12、绝对容差 1e-15，打印模长与派生合力的最大差值绝对容差 1e-14。冲量相对容差 1e-11、绝对容差 1e-12。任一项不符会返回非零退出码。该检查只核验离线文件，无法单独证明 MCP 调用过程、求解完成或原生 LS-PrePost 执行。
