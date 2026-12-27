# Q06 用原生 SCLBinout 核对 binout 数据库曲线

在 `extract_database` 中设 `native_check=true`，先按输入文件族和储存列读取曲线，再由 LS-PrePost 批处理读取目标分支所属分片的独立副本。CSV 保留主机读数。成功后可从 `data.native_comparison` 查版本、分片、文件摘要、原生任务编号、曲线条数、样本量和最大误差。默认关闭该选项，不启动原生程序。

## 五版实测

使用 [Bolt B](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) 四分片和 [pyansys-heart](https://github.com/ansys/pyansys-heart/tree/24a476c3a4b5348b1ac92365c9a8c7564a45c79d/tests/heart/assets/post/main) 单文件。两个公开来源与 [Q12](../q12-native-binout/report.md) 的 SHA-256 一致。每版使用相同的 15 个请求，独立按 LSDA 分支和存储 ID 重读原始值，逐行检查主机及原生 CSV。五版主机结果逐文件相同，成功的原生 CSV 在同一请求下也逐文件相同。

| 文件资源版本 | MCP 配置 | 验证成功 | 拒绝出具结果 | 成功曲线 | 已核对值 |
|---|---|---:|---:|---:|---:|
| 4.10.0.1 | full | 9 | 6 | 28 | 20,449 |
| 4.11.0.1 | compact | 9 | 6 | 28 | 20,449 |
| 4.12.0.1 | full | 9 | 6 | 28 | 20,449 |
| 4.13.0.1 | full | 9 | 6 | 28 | 20,449 |
| 4.14.0.1 | compact | 15 | 0 | 81 | 73,449 |
| 合计 | | 51 | 24 | 193 | 155,245 |

以下分片名省略前缀 `binout`。Bolt B 所有请求均从 `binout0007` 发起，1000 个状态。heart 从 `binout` 发起，161 个状态。每个通道只在所列输入、列和版本上有实测。

| 输入和分支 | 原始列名 | 样本选择 | 成功版本 |
|---|---|---|---|
| Bolt B 0000 GLSTAT | `sliding_interface_energy` | 全局标量 | 五版 |
| Bolt B 0000 MATSUM | `x_momentum`、`y_rbvelocity` | 零件 310、20，或全部 7 个零件 | 五版 |
| Bolt B 0005 NODOUT | `x_displacement`、`rz_velocity` | 节点 1200000、1100002，或全部 2 个节点 | 五版 |
| Bolt B 0000 SLEOUT | `friction_energy`、`slave` | 全部 3 个界面，或 10013、2 | 五版 |
| Bolt B 0000 RCFORC | `y_force`、`x_moment` | 接触 2 的两个存储侧 | 4.14 |
| Bolt B 0000 SPCFORC | `x_force`、`x_moment` | 45 个力节点，或力矩节点 100062、100093 | 4.14 |
| Bolt B 0004 ELOUT / beam | `axial`、`moment_s` | 梁 1000000 | 4.14 |
| heart GLSTAT | `system_damping_energy` | 全局标量 | 五版 |
| heart MATSUM | `internal_energy` | 全部 8 个零件 | 五版 |

SPCFORC 的两条 `x_moment` 曲线均为零，只验证可读性、编号、时序和未写数组的防护，未验证该分量对不同非零力矩的区分能力。其他 14 个请求均含非零样本。

## 调用示例

在允许的工作区下建 `bolt` 目录，将同一算例的 `binout0000`、`binout0004`、`binout0005`、`binout0007` 全部放入。使用 full 配置时，以下为 `extract_database` 的参数。

~~~json
{
  "path": "bolt/binout0007",
  "database": "nodout",
  "component": "x_displacement",
  "entity_ids": [1200000, 1100002],
  "units": "as_stored",
  "time_units": "as_stored",
  "native_check": true
}
~~~

在 4.14 与 compact 配置下调用 `lspp_run_operation` 可核验两个接触侧。

~~~json
{
  "operation": "extract_database",
  "execution": "direct",
  "arguments": {
    "path": "bolt/binout0007",
    "database": "rcforc",
    "component": "y_force",
    "entity_ids": [2],
    "units": "as_stored",
    "time_units": "as_stored",
    "native_check": true
  }
}
~~~

梁轴力使用 `database="elout"`、`branch="beam"`、`component="axial"`、`entity_ids=[1000000]`。SPCFORC 的力与力矩分别使用 `force_ids` 和 `moment_ids`。当梁 ID 按状态重复存储时，必须验证每个状态的完整编号列表一致后才能建立固定列对应关系。全局量省略 `entity_ids`。单位仅用来标注读数，不做物理换算。

## 失败案例与限制

- 初次 4.13 对照中，RCFORC 两列都得到从侧值，第二列第 37 个状态首次不符。SPCFORC 45 条曲线退化为相同的近零值，第一列第 35 个状态首次不符。ELOUT 未产生数据行。三次均拒绝发布结果，见 [保留的失败记录](observations.json) 中的 `unguarded_refusals`。
- 按 [LS-PrePost Scripting Rev. 11](https://web.archive.org/web/20260304012532id_/https://ftp.lstc.com/anonymous/outgoing/lsprepost/SCLexamples/lsppscripting.pdf) 的 Binout reader 函数及 Binout_Datatype 枚举，用具名 `idtype` 选择主从侧、SPC 节点类型或梁类型。调用前设入具名类型，再用 `SCLBinoutInit` 核验类型是否恢复初值。4.10 至 4.13 的上述实测文件未通过，24 次拒绝均没有发布 CSV。建议对这三类使用实测通过的 4.14。若只需要主机结果，明确设置 `native_check=false`。不会自动切版或降级。
- 对时间和数值数组分别用两个不同初值读取两遍，要求两次输出逐项相同。单独的 4.13、4.14 反例故意省略 SPC 节点类型，原生返回成功却保留两套初值，在状态 38、46 直接观察到差异并触发拒绝。该检查允许真实读数恰好等于任一初值。
- 原生核验只处理目标分支归属唯一、该分片没有大小续档的 binout。限制为最多 1000 条曲线、100 万个标量，要求时间严格递增。同一分支跨片、id/side 键不明确、状态缺失、源文件变化、未写数组或比对失败均拒绝。普通主机合并仍沿用原 MPP 规则。
- 逐点比对不插值或重排状态。时间容许误差为读取值绝对值的 1e-6，绝对容差为 0。数值容许误差为读取值绝对值的 2e-5 加该曲线绝对峰值的 1e-6。实测时间最大绝对误差为 2.3827305994927883e-7，Bolt B 数值最大绝对误差为 0，heart 为 3.0210447221179493e-5。

[实测回执](observations.json) 绑定执行源码树、输入、版本、可执行文件散列、双 CSV 散列和作业编号。[离线回归](../../../../tests/test_binout_database_receipts.py) 核验五个版本与拒绝分支，[分发及异常测试](../../../../tests/test_binout_database_verification.py) 另覆盖分片归属、实体轴、篡改、缺行、非法时间和读取器不一致。回执限上述输入与实测范围，Q06 保持部分完成。
