# Q04 原生六分量与工程量复核

两个示例逐个用户 ID 读取 LS-PrePost 导出的应力。独立计算三项主应力、von Mises、应力三轴度、Lode 参数、Lode 角和归一化角参数，再核对 `extract_field` 的值、极值位置、状态和掩码。应力与时间使用原存储单位。无量纲量标为 1，角度使用弧度。这里没有验证等效塑性应变、失效判据、坐标变换或新的求解结果。

## 复现

在完整结果读取环境中，从项目根目录调用。每次使用新的输出目录、完整的原始结果及连续分卷。安装需支持已验证的无图形批处理，显式指定可执行文件和对应的独立配置。

~~~powershell
python -m examples.workflows.check_solid_metrics ./projectile/d3plot --state 16 --output ./out-projectile --native-executable "$env:LSPP_EXECUTABLE"
python -m examples.workflows.check_metrics ./solid-int/d3plot --family shell --part-id 3000 --state 22 --selector outer --output ./out-shell --native-executable "$env:LSPP_EXECUTABLE"
~~~

- [单点实体](../../../../examples/workflows/check_solid_metrics.py)要求整族实体的应力都只有一个存储点。按实际删除标记剔除失效单元，按每批最多 1,000 个用户 ID 分批导出原生默认应力，逐项复核所有存活实体。标记数据缺失、重复 ID 或多个存储点都会阻止执行。
- [多点壳与实体](../../../../examples/workflows/check_metrics.py)复用 [Q03 数值匹配](../q03-tensor-sampling/report.md)。选择集须包含 1 至 1,000 个存活单元。要求六个分量在指定状态共同唯一命中某个存储点。单点和多点两种入口都只在全部校验后写入 `metrics.json`。保留中途作业帮助诊断，不能由单一文件或进程退出码推断完成。

## 工程量与误差

独立计算使用六分量的差和剪应力求等效应力，用对称三阶矩阵特征方程的三角解获得降序的三个主值。设相邻的主值差为 h 和 l，Lode 参数取 (l−h)/(l+h)，单轴拉伸为 −1。Lode 角取 atan2(√3 l, 2h+l)，归一化角参数为 1−6θ/π。三轴度为平均正应力除以等效应力。在偏应力不足以定义比值时要求导出未定义值。每个可定义结果的相对容差为 2×10⁻⁵，绝对容差为 2×10⁻⁷。对每个极值另外检查用户 ID 所在行、数值及一基状态，允许数值容差内并列。

侵彻模型首次比较要求逐位相等，首批 1,000 行均存在微小差异，最大相对误差约 1.17×10⁻⁷。原生 SCL 接口用单精度读取。重新实跑的单点分支要求每个分量的绝对误差不超过该存储值绝对值的 2⁻²³ 倍，零仍须精确相等，没有借用较大分量的容差。标量 CSV 与二进制结果首次逐位比较也被拒绝。正式复验分别检查标量 CSV 的 9 位有效数字和 NPZ 的全部精度。工程量比较基于完整精度，张量 CSV 继续按 Q03 合同核验。

## 实测

| 公开来源 | 类型、状态与部件 | 原生选择与存储点 | 存活 / 删除 | 三轴度最大值的用户 ID |
|---|---|---|---:|---:|
| [Ansys 侵彻](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile) | 实体 16，全模型 | 默认，唯一点 | 5,050 / 614 | 1681 |
| [LASSO 多点](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) | 壳 22，3000 | outer，5 | 8 / 0 | 26 |
| 同上 | 实体 22，1000 | 1，1 | 8 / 0 | 12 |
| [UQPy](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles) | 壳 40，全模型 | mid，1 | 75 / 0 | 58 |
| [LASSO 分卷排序](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/order_d3plot) | 壳 7，3000 | outer，5 | 8 / 0 | 17 |
| [Bolt B](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) | 壳 102，20 | mid，1 | 556 / 0 | 200368 |

侵彻模型在 4.10、4.11、4.12、4.13 实测。其他行仅在 4.13 实测。侵彻模型缺少已确认的用户部件号，三轴度 3.64994654 只代表全模型末态峰值。三种掩码的 ID、存活标记及数值逐项核对，614 个删除单元只核对读取器筛选。没有声称原生验证了删除后的应力。

[可公开核对记录](observations.json)包含 29 个原生导出、28 个读取器张量作业和 90 个标量作业。按版本重复计 20,855 行、166,840 个工程量。最大三轴度绝对误差约为 1.08×10⁻⁷。底层进程记录保留 unverified，原生读取作业由上层产物检查判定成功。现场重新核验了每组作业归属、程序和回显、原生导出、输入族、标量 CSV 与 NPZ。族摘要为按文件名排序的文件名、制表符、SHA-256 和换行组成的 UTF-8 字节串的 SHA-256。原始文件及路径留在本机。

实测基于干净提交 fa1db10 和外置客户端。两个客户端按 LF 规范化并去除末尾空行。单点脚本入库时按项目检查要求调换两条相邻的示例导入语句并调整空行，执行语句及函数体不变。收据保留原脚本和入库脚本各自的摘要。
