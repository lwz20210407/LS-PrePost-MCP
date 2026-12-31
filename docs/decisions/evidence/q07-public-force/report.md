# Q07 用公开碰撞力记录对照 XYPlot

使用 [SourishShetty 铝碰撞盒的五个 RCFORC 文件](https://github.com/SourishShetty/Aluminium-crashbox-simulation/tree/fa433c12960ccd1f02b6daac2c9918ab97673022/data)。根据[来源的单位和接触说明](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/docs/technical_report.md#L92-L94)，时间为秒、力为 N，选取接触 48 的 SURFA 侧。这里保留原始 Z 向力的符号，未转换成压缩力。

## 数据与方法

1. 使用 `extract_database` 的 ASCII 模式提取 `database="rcforc"`、`component="z_force"`、`entity_ids=[48]`。逐行与原始 SURFA、SURFB 两侧核对。每个文件的两侧各有 1001 个点。
2. 仅将已核对的 SURFA 侧按原顺序写为 `time,value` 两列。数据没有单元存活标志，不能据此判断删除状态。文件时间步不均匀，先将原始秒时间轴按 20 微秒间隔作线性插值。各输入的最小相邻间隔均大于此间隔。网格从 0 到 0.02998 秒，共 1500 点，不向后外推。末段不足一步的样本未扩展，实际结束时刻见回执。
3. 在 `curve_ops` 中保留秒轴，并显式转换一份毫秒轴。每种单位分别做二阶 Butterworth 60、600 Hz 以及 SAE CFC 60、600，全部声明 `convention="lsprepost"`。该设置选择与 XYPlot 对照的旧版滤波算法，不作为 SAE J211 认证。每次调用都记录公式和参数。
4. 在 4.13 与 4.14 上分别打开秒轴的 `Baseline_5mm` 和 `D12_Position30_3mm` 等步长曲线。每个滤波配置单独运行一个进程。先用 `savefile xypair` 读回未滤波曲线，再用 `xyplot 1 filter bw 60 sec 0` 等命令滤波并再次导出。末尾的 0 保持不变，未单独推断该选项的意义。

## 结果

| 检查 | 范围 | 结果 |
|---|---|---|
| 主机 full 与 compact | 5 个输入，每个 2 种时间单位、4 个参数组合 | 各 40 条，两个入口输出散列逐文件相同 |
| 原生 4.13.0.1 | 2 个输入，仅秒轴，每个 4 个组合 | 8 条、12,000 点全部符合 |
| 原生 4.14.0.1 | 与 4.13 相同 | 8 条、12,000 点全部符合 |

未滤波 XY 导出按原生 float32 存储和文本打印精度检查，相对容差 5e-11，绝对容差 0。滤波后时间轴须与未滤波导出的时间轴逐值相等。主机参考值记为 y，每点允许误差 `2e-5 * abs(y) + 1e-6 * max(abs(y))`，峰值取本条完整曲线。全部样本及首末两点都纳入比较。两版的最大绝对差均为 0.218751 N 以内，最大误差与允许误差之比约为 0.294。首轮只比较了这两个版本的秒轴结果。

## 五版与两种时间单位的补测

[补测回执](matrix-d14.json)对应提交 `96193f8e751803798e18cda395880a4608af084b`。原始文件、两种 MCP 入口的主机结果和七个相关模块的摘要均与首轮一致，沿用已核对的主机 CSV。保留上表的 16 项原生记录，另在 4.10.11、4.11、4.12 上分别补齐秒和毫秒，在 4.13 和 4.14 上补齐毫秒，共新增 64 项。各次均在独立配置下串行执行。另从原始 XY 文件重读全部 80 组控制曲线和滤波曲线，核对命令回显、配置保存位置和每个时刻的原生值。

| 时间轴 | 原生命令时间参数 | 组数 | 每组点数 | 最大绝对差（N） | 最大误差占允许值的比例 |
|---|---|---:|---:|---:|---:|
| 秒 | `sec` | 40 | 1,500 | 0.218751 | 29.37% |
| 毫秒 | `msec` | 40 | 1,500 | 0.072267 | 78.23% |

表中误差向上取整。五版在同一输入、同一时间单位和同一参数下的未滤波文件及滤波文件分别逐字节相同。[回归测试](../../../../tests/test_curve_public_force_matrix.py)要求每个组合仅出现一次，检查全部端点并保留两种时间轴各自的最大误差。结论只适用于表中的两个碰撞盒工况、步长和参数组合。

## 示例

准备好上述 `time,value` 的单侧 CSV 后，可用以下参数调用 `curve_ops`。两个滤波步骤都读取同一份等步长输入。

~~~json
{
  "inputs": [{"name":"force","path":"surfa.csv","time_unit":"s","value_unit":"N"}],
  "operations": [
    {"op":"resample","input":"force","dt":0.00002,"output":"uniform_s"},
    {"op":"sae_filter","input":"uniform_s","cfc":600,"convention":"lsprepost","output":"sae600"},
    {"op":"butterworth_filter","input":"uniform_s","order":2,"cutoff_hz":600,"convention":"lsprepost","output":"bw600"}
  ]
}
~~~

[实测回执](observations.json) 记录原始文件与主机中间产物的散列、各自编号、版本、命令、原生控制曲线和滤波结果的散列、误差及端点对照。[离线测试](../../../../tests/test_curve_public_force_receipts.py) 约束这些范围和误差门槛。

## 原生命令更新后复核主机数据

[本轮主机复查](host-d68.json)在提交 `ee5d35c8` 上执行。五个公开碰撞案例各以两种 MCP 入口重读力时程，逐一核对 120 个 CSV 文件。每条用于滤波的时程均为 1,500 个采样点，秒与毫秒两种输入与前次一致。此处只记录主机处理，原生滤波另行验证。
