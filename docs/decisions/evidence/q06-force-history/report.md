# 接触力与截面力时程

工程问题是“接触 2 每一侧在哪一刻受力最大，整个记录区间的三向冲量是多少？” [工作流](../../../../examples/workflows/force_history.py)使用 stdio MCP 请求 `extract_database`，核对每份 CSV，再输出离线交互图表、摘要和逐点数据。Q06 保持部分完成。[数值记录](evidence.json)保留输入摘要、作业标识和对照误差。

## 运行

在装好完整依赖的仓库根目录执行。输入变量指向原始文件，输出变量分别指向结果目录以外、尚不存在的独立目录。仅在已配置的无图形环境显式指定可执行文件。默认使用 compact，另可指定 full。

```powershell
python -m examples.workflows.force_history "$env:BINOUT0000" rcforc 2 "$env:BOLT_OUT"
python -m examples.workflows.force_history "$env:RCFORC" rcforc 48 "$env:CRASH_OUT" --force-unit N --time-unit s --native-executable "$env:LSPP_EXECUTABLE"
python -m examples.workflows.force_history "$env:SECFORC" secforc 1 "$env:SECTION_OUT" --profile full
```

打开输出下的 `report/index.html`，切换接触侧、定位峰值或逐点查看样本。`summary.json` 记录峰值、首次出现时刻、三向冲量、警告和 CSV 摘要。用 CSV 复核全量数据。HTML 是 MCP 数据图表，原生对照只覆盖注明的分量。

- 按用户实体 ID 和记录侧分别取 XYZ，同一时刻计算欧氏范数，不将两侧叠加。冲量按实际时间间距对三个有符号分量分别做梯形积分，从首样点开始。只有一个样点时保留峰值，积分留空。
- ASCII 的 `component="resultant_force"` 是派生值。SECFORC 的 `force_magnitude` 是文件打印值，舍入可能不同。保留 ac ID，不推断基底。binout 在工作流中由三向存储列计算合力。单位参数仅标记，不换算，缺少依据时使用 `as_stored`。
- 原生核对仅对 ASCII 的 `x_force`、`y_force`、`z_force` 开启 `native_check`。另行验证的 RCFORC 原生命令编号 4 不等于派生列开启了该开关。未定义的单面接触合力不补零。

## 2026-12-26 验证

ASCII 采集使用干净提交 `7839b8b50921f477218a1d172d1c2895240c6ed4`。两种 MCP 入口分别在 7 份公开输入上通过 14 个实体请求、26 条时程、11,264 行独立原文对照，3 个无可用结果的 ID 均被拒绝。18 条时程可积分，8 条只有一个样点。两种入口的分量 CSV 哈希一致。

| 公开输入 | 选取范围 | 首次合力峰值 |
|---|---|---|
| [铝制碰撞盒](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/data/Baseline_5mm/rcforc) | 接触 48，SURFA | 187876.004 N，0.000359303 s。[单位依据](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/docs/technical_report.md#L92-L94) |
| [头盔 run1](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run1/pendulum/secforc) | 截面 1，ac ID 33377 | 3.886926，时刻 9.0001，原始单位 |
| [恢复的 Bolt_B_Explicit](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) | binout 接触 2，侧 0 | 45.126543，时刻 0.184870869，原始单位 |

原生无图形验证覆盖本机 4.10.11、4.11、4.12、4.13。四版最初都无法用旧选择符导出碰撞盒的 SURFA。按输入原文区分 slave/master 和 SURFA/SURFB 后，每版三向力核对碰撞盒 48、PILLARS 2、头盔 run1 截面 1 共 15 条曲线。另比较碰撞盒 48、PILLARS 2、Ansys 教程 1 的双侧合力各 6 条。四版合计 60 条分量、24 条合力，分别为 51,048 和 16,984 对时间与数值。时间相对容差 1e-6，数值相对容差 2e-5，数值绝对容差为该条参考曲线最大绝对值乘 1e-6。

## 恢复的真实分片

[公开副本的旧合并记录](https://github.com/9AE52/editOpeniGame/commit/d0a8d77160de08528b1e914427dee40708039165)保留此前 hu-shuhan/editOpeniGame 的历史。112 个文件的 Git blob、大小与历史 SHA-256 已复核。后续本地工作树用 full 和 compact 从 binout0000 读取 0000、0004、0005、0007。两侧各 1,000 行的时间、XYZ 与直接 LASSO 读数相同，单独复算了合力和三向冲量。两种入口生成的两份侧别 CSV 分别相同。

这一组没有 SECFORC。PILLARS 的同名螺栓案例有 1,001 个时刻，时间和载荷不同，不能作为这份 MPP 结果的单机基准。仍缺同一模型同次工况的 SMP 对照和 binout 全库原生对照。以上均未运行求解器。
