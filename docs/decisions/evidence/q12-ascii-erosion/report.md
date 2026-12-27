# Q12 从公开 GLSTAT 核验非零侵蚀能

`check_energy` 在 full 与 compact 下分别读取相同的 72 份 ASCII 文件，共 144 次调用。两种配置的能量 CSV 对每份输入均逐字节相同。以下统计每个输入只计一次。共检查 37,341 个记录时刻，其中 3,903 个时刻的侵蚀内能非零。

| 公开输入与版本 | 文件数 | 记录时刻数 | 侵蚀内能非零的文件 |
|---|---:|---:|---:|
| [SourishShetty 的铝碰撞盒](https://github.com/SourishShetty/Aluminium-crashbox-simulation/tree/fa433c12960ccd1f02b6daac2c9918ab97673022/data) | 5 | 5,005 | 4 |
| [XiaoZhefu 的课程设计后处理数据](https://github.com/XiaoZhefu/2026-Summer-Course-Design-Postprocessing/tree/7191fd6eac470bbfa03c8cbd656c1bea2f829b9d/raw) | 12 | 12,012 | 0 |
| [DenyW 的 bilayer-crush-wave](https://github.com/DenyW/bilayer-crush-wave/tree/a6571b6fdef7707a38af09ce5654e6d07d072480/data/raw/fe)，[数据许可 CC BY 4.0](https://github.com/DenyW/bilayer-crush-wave/blob/a6571b6fdef7707a38af09ce5654e6d07d072480/LICENSE-DATA) | 55 | 20,324 | 0 |

用于核验的是各提交中的 `glstat` 原件。仓库只保留核验摘要及散列。DenyW 数据按各文件原有的状态数读取，统计量来自原始数据，无重采样。

增加可选的原生 GLSTAT 核对后，在提交 `a4f39922f9941ded1c950ecef9f7f10bb503c3af` 上用相同参数[重跑全部主机作业](replayed.json)。这些调用仍关闭 `native_check`。144 个新作业都没有启动原生程序，72 份能量 CSV 与首次运行逐字节相同。每项 `match_sha256` 校验原回执中除两个作业编号外的全部字段，含来源、首个非零状态、时间、分量计数及峰值。重跑不增加案例数，也不计作原生验证。[单独的原生对照](../q12-glstat-native/report.md)另有记录。

## 非零记录

表中时间、能量均沿用原始数值，状态序号从 1 开始。首个非零时刻指离散记录中首次观察到非零值。

| 铝碰撞盒目录 | 首个非零状态 | 原始时刻 | 非零状态数 | 侵蚀能峰值与末值 |
|---|---:|---:|---:|---:|
| D12_Position13_3mm | 26 | 0.00074984 | 976 | 34,000 |
| D12_Position15_3mm | 25 | 0.000719795 | 977 | 32,767 |
| D12_Position30_3mm | 25 | 0.000719954 | 977 | 80,547.1 |
| D16_Position15_3mm | 29 | 0.000839828 | 973 | 34,782.2 |

72 份文件中的侵蚀动能、侵蚀沙漏能均为零。这两个分量的非零算术及缺值行为另用合成测试覆盖。此处验证 ASCII 读取与能量计算的对应关系。未调用 LS-PrePost 原生进程，未读取 MATSUM，也未判定模型的工程合格性。此前 [Q12 binout 原生对照](../q12-native-binout/report.md) 的非零侵蚀分量覆盖仍有限。

## 复核

在允许的工作区内放置公开输入，在 full 配置下调用 `check_energy`，或通过 compact 的 `lspp_run_operation` 以 `execution="direct"` 转发相同参数。

~~~json
{
  "path": "D12_Position13_3mm/glstat",
  "input_format": "ascii",
  "include_parts": false,
  "units": "as_stored",
  "time_units": "as_stored",
  "native_check": false
}
~~~

1. 按[回执](observations.json)中每个来源的仓库、提交和相对路径定位文件。核对 Git blob、输入 SHA-256 和返回 CSV 的 SHA-256。回执记录 full 和 compact 两个各自独立的操作编号。
2. 独立逐行匹配完整的点线标签，以 `time` 分块，检查时间严格递增。逐状态对照时间、动能、内能、沙漏能、外功、总能量以及三个侵蚀分量。仅接受完整能量字段名，不使用名称中含有侵蚀字样的能量比值列。
3. 这些公开输入没有单独的总侵蚀能字段，但每个状态都写出了三个侵蚀分量。对照时将它们逐状态相加，与 `energy_balance.csv` 中的 `eroded_energy` 逐值比较。再核验各项峰值、末值和缺测计数。
4. 用记录的总能量及外功计算 `TE(t) - (TE(0) + W(t) - W(0))`，逐值对照平衡残差。总侵蚀能单独列出，不叠加到实测总能量中。

[离线回归测试](../../../../tests/test_energy_erosion_receipts.py) 还检查写明总侵蚀能时优先保留该值、三个分量缺任意一个时的空值处理，以及侵蚀能不会重复计入平衡残差。
