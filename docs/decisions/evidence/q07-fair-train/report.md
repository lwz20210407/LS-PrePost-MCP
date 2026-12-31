# Q07 实测拉伸曲线与试验汇总核对

[FAIR Train: tensile testing data，版本 1.0](https://doi.org/10.5281/zenodo.19007867) 收录了 11 份原始金属拉伸试验。数据作者按发布页署名为 Brian, Schuster、Erwin, Cazares、Edgar, Tarin、Wodo, Olga。数据许可为 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。下表由原始测量值计算，采用首个峰值截断，未转发原件或执行压缩包附带的代码。

## 复现

下载发布页提供的 `TensileTestProject.zip`，保持压缩包原样。SHA-256 为 `e2f0aa23c3d9ec3982b18157791b5479dfa37e66b5decc501776b418a52fe0ed`。安装项目及结果依赖，在仓库根目录运行以下命令。每次请求使用新的输出目录。

~~~powershell
python -m examples.workflows.fair_train D:/data/TensileTestProject.zip tensile-279 --specimen 279 --profile compact
python -m examples.workflows.fair_train D:/data/TensileTestProject.zip tensile-all --profile full
~~~

[数据读取](../../../../examples/workflows/fair_train_data.py)按原始顺序取载荷、时间、横梁和引伸计位移，同时读取原始截面积和标距。以宽度乘厚度独立核对面积，并将力峰值及对应的工程应力分别与工作簿中的最大力和极限抗拉强度比较。两项汇总值各保留三位小数，因此允许绝对差分别为 0.0005 N 和 0.0005 MPa。

[工作流](../../../../examples/workflows/fair_train.py)在每件试样上调用一次 `curve_ops`。横梁位移减引伸计位移只表示两个测量信号的差，未解释为试件伸长或设备柔度。力与引伸计位移按原时间配对，不调整起点，不去噪。工程应力取载荷除原始面积，工程应变取引伸计位移除 50 mm 初始标距。工程曲线另转为百分数和 MPa。真应变取工程应变加一后的自然对数，真应力取工程应力乘以一加工程应变。后一换算假设均匀变形、体积不变，截止于首次载荷达到最大值的样本。峰前是否已局部变形仍需依据实验判断。

## 原始与入选样本

| 试验号 | 来源标记 | 原始行数 | 截至峰值行数 | 峰值工程应力 MPa | 峰值对应的工程应变 % |
|---|---|---:|---:|---:|---:|
| 269 | Brass | 8,127 | 7,070 | 386.490048 | 23.74791 |
| 272 | Copper | 5,868 | 3,355 | 208.602454 | 2.59712 |
| 273 | Brass | 7,799 | 6,760 | 332.850148 | 22.21999 |
| 274 | 4130 | 7,319 | 5,491 | 452.030343 | 12.61171 |
| 275 | Aluminum | 5,595 | 4,970 | 311.189013 | 10.09567 |
| 276 | 1018 | 4,668 | 3,323 | 405.377410 | 1.08699 |
| 277 | Copper | 5,668 | 3,542 | 259.767754 | 2.68664 |
| 278 | Brass | 7,961 | 7,287 | 362.907653 | 23.09529 |
| 279 | Aluminum | 5,543 | 4,844 | 261.227991 | 10.79488 |
| 280 | 4130 | 7,438 | 5,798 | 486.163194 | 14.65707 |
| 281 | 1018 | 4,585 | 3,296 | 393.799388 | 1.04336 |

## 核对范围

[采集摘要](observations.json)记录提交 `923cc74ed340f41f0e1a19aa20fd43a9dbadaa25` 的 448 个受测文件清单摘要、输入、作业编号和结果摘要。在独立目录逐个核对该提交中的 Git 对象后，通过 full 和 compact 分别读取全部 11 个试样。每个入口从 70,571 个样本中保留 55,736 个。每个试样生成五份 CSV，两个入口的同名 CSV 摘要分别相同。对原始工作簿及全部输出用独立 42 位十进制运算复算，数值最大绝对差低于 1.14 × 10⁻¹³。与工作簿汇总对照时，载荷峰值最大绝对差低于 0.000493 N，极限抗拉强度最大绝对差低于 0.000454 MPa。

运行后查看 `summary.json` 中的 `operation_metadata`、`excluded_after_peak` 和 `job_id`。五份结果在 `work/jobs/<job_id>/` 目录。将 `LSPP_FAIR_TRAIN_ZIP` 指向原始压缩包可运行[完整双入口回归](../../../../tests/test_fair_train.py)。[回执测试](../../../../tests/test_fair_train_receipts.py)可离线执行。

本次只运行主机 MCP。原始时间不均匀，步长中位数约 20 ms，无法支持 SAE CFC 600。本组没有人为加密采样或执行滤波。同参数原生滤波对照另见[高采样率公开碰撞力记录](../q07-public-force/report.md)。
