# A09 两套公开模型的正负初速度扫描

在部件 2 上将初始 Z 向速度改为原值的 50%、75%、100% 和 125%。在第二组和第三组之间插入对部件 999 的请求，该模型里没有对应的初速度卡。完整入口处理前三组后暂停，精简入口续跑剩余两组，再由新的完整入口进程重复续跑。

| 输入文件与来源 | 原始 VZ | 四个成功组回读值 | CSV | 曲线 |
| --- | ---: | --- | --- | --- |
| [球体冲击板](https://github.com/jesuscastellano95-max/LS-DYNA-FEM-Portfolio/blob/5a801b05d653b88829b6921683c5ce296ddc3138/01_Ball_Impact_on_Plate/model/ball_impact_plate.k) | −20 | −10、−15、−20、−25 | [参数与文件](ball-summary.csv) | [初速度](ball-velocity.svg) |
| [鸟撞模型](https://github.com/jesuscastellano95-max/LS-DYNA-FEM-Portfolio/blob/5a801b05d653b88829b6921683c5ce296ddc3138/03_Bird_Strike_Simulation/model/03_Bird_Strike_Simulation.k) | 2.5 | 1.25、1.875、2.5、3.125 | [参数与文件](bird-summary.csv) | [初速度](bird-velocity.svg) |

速度沿用各自输入文件的单位。每张图的横轴是请求序号。第 3 个请求失败，汇总表写出错误原因，图上留出断点。两次扫描最后都保留 `partial` 状态，每次都有四个成功组和一个失败组。重复续跑时，各自的 18 份文件均未改写。

## 如何核对输出

[核验记录](observations.json)绑定提交 `ac0032ef` 的 64 份源文件及测试文件。独立的标准库进程复查了 60 份工作文件，核对固定提交中的输入文件摘要、两种入口的响应、子作业参数、CSV 每一行和 SVG 的每个点与连线。

复算时，按原始字节下载上表固定版本的 K 文件，先比对来源中的 SHA-256。取球体冲击板模型第 17,655 行或鸟撞模型第 5,846 行的第 51 到 60 列，对应 `*INITIAL_VELOCITY_GENERATION` 的 VZ 字段。将这十个字节替换为核验记录中该组的 `text`，保留全部其他字节，包括换行符。新摘要应与 CSV 中的 `edited_sha256` 一致。两套模型的 100% 组均与输入逐字节相同。

本次只用单线程主机配方生成和复读关键字文件，未调用原生界面、求解器或并行进程。仓库中仅存放[离线复核测试](../../../../tests/test_signed_velocity_evidence.py)、测量汇总和来源，不附第三方模型。
