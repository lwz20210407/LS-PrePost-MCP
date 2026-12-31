# Q05 在多分片 binout 上核验零件与全局时程

`extract_history` 的 `source_kind="binout"` 和 `native_check=true` 现在可同时用于有多个文件的 MPP 输入。调用者可以给同组任一标准分片名。主机先按已有规则读取曲线，再用 [Q06](../q06-native-binout/report.md) 独立确认 GLSTAT 或 MATSUM 分支唯一所属的分片，逐个核对时间、存储 ID 和数值。每个请求只运行一次批处理，即使涉及多个零件。

## 使用

将 [Bolt B](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) 的四个 binout 文件放在工作区的 `bolt` 下。full 模式调用 `extract_history` 可输出四个指定零件的时程。

~~~json
{
  "path": "bolt/binout0007",
  "source_kind": "binout",
  "domain": "part",
  "quantity": "kinetic_energy",
  "entity_ids": [120, 20, 310, 10],
  "units": "as_stored",
  "time_units": "as_stored",
  "native_check": true
}
~~~

compact 模式通过 `lspp_run_operation` 核对全局总能量。

~~~json
{
  "operation": "extract_history",
  "execution": "direct",
  "arguments": {
    "path": "bolt/binout0004",
    "source_kind": "binout",
    "domain": "global",
    "quantity": "total_energy",
    "units": "as_stored",
    "time_units": "as_stored",
    "native_check": true
  }
}
~~~

`data.native_comparison` 保留原生作业编号、时间与数值误差。MPP 额外返回 `database_job_id`、`owner`、文件族 SHA-256、版本及使用的 SCL 枚举。全局量没有实体 ID，零件时程以 MATSUM 的原始 ID 对齐。每条曲线独立保存 CSV。时间与数值单位均为调用者声明，不换算。

## 结果

| 输入 | 请求 | 版本范围 | 每版曲线 | 每版样本 |
|---|---|---|---:|---:|
| Bolt B 四分片 | 从 0007 读取 120、20、310、10 的动能 | 4.10 至 4.14 | 4 | 4,000 |
| 同组 | 从 0004 读取全局总能量 | 4.10 至 4.14 | 1 | 1,000 |
| 同组 | 从 0005 读取 20、100 的 X 向动量 | 4.10 至 4.14 | 2 | 2,000 |
| 同组 | 从 0000 读取全局滑移界面能量 | 4.10 至 4.14 | 1 | 1,000 |
| [平面应变冲击单文件](https://github.com/saudbinayed/binout/tree/345d6997514059baf0c4e1f0608dafef9c43ee7d/LS-DYNA-sample) | 零件 4、3 的动能和全局总能量 | 4.13、4.14 | 3 | 414 |

4.10、4.12、4.13 使用 full，4.11、4.14 使用 compact。共 24 次请求、46 条曲线、40,828 个值，独立比较 LSDA 原始读数、历史 CSV 和原生 CSV。MPP 还核对 Q06 输出及所属文件 `binout0000`。全部时间和数值的最大绝对误差均为 0。零件 310 的全部动能值是零，该序列仅作为零曲线及 ID 顺序对照。其余曲线都含非零样本。

[回执](observations.json) 记录源码树、模块、源文件、可执行文件及各层 CSV 的摘要和任务编号。四分片的 SHA-256 与 Q06 相同。单文件保留原有按实体核验途径，核对原件和原生暂存副本的完整 SHA-256。两案例各自验证，未将它们当作同一工况的 MPP 与 SMP 配对。

## 保护范围

- 同一目标分支分布在多个分片、存在目标大小续档、实体轴不明确、时间重复或非严格递增时，拒绝出具原生一致结论。普通非原生读取沿用既有合并规则。
- Q05 与 Q06 两次主机读数必须完全相同。原生结果的时间误差上限是原始时间绝对值的 1e-6。数值误差上限为原始数值绝对值的 2e-5 加对应曲线绝对峰值的 1e-6。零曲线绝对容差为 0。
- 本次扩展不涉及 d3plot 零件或全局原生对照。不能从显示序号、标题或另一模型猜测零件身份。

[分发与反例测试](../../../../tests/test_history_native_mpp.py) 和 [实测回执测试](../../../../tests/test_history_native_mpp_receipts.py) 可离线执行。
