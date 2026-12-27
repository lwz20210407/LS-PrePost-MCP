# 用六分量应力判定壳层并导出等效应力云图

用户只需指定壳层，不用猜测存储点号。[工作流](../../../../examples/workflows/shell_layer_fringe.py)先对本次选中的全部存活壳运行 [Q03 应力采样](../q03-tensor-sampling/report.md)。只有一个存储点同时符合六个带符号分量时，才将该点与原生层名交给 `render_fringe`。输出中的 `stored_point` 从 1 开始，只适用于本次结果族、状态、部件和程序版本。不同层的等效应力可能相近，剪应力方向也可能相反，单凭一个等效应力值无法分层。

## 使用

在启用 results 依赖的项目根目录运行。指定本机可执行文件，沿用已配置的 `LSPP_CONFIG_SOURCE`。输入为单独目录中的完整 d3plot 结果族，输出为已存在的父目录下尚未创建的路径。示例使用无图形批处理，不占用现有建模会话。一次只处理一个状态和一个层名，可用 `inner`、`mid`、`outer`。编号均为用户编号。

~~~powershell
python -B -m examples.workflows.shell_layer_fringe "$uqpy/d3plot" --state 40 --layer mid --native-executable "$exe" --output "$out/sheet"
python -B -m examples.workflows.shell_layer_fringe "$bolt/d3plot" --state 102 --part-id 20 --layer outer --native-executable "$exe" --output "$out/plate"
~~~

只有 `summary.json` 写出且 `status` 为 `matched` 时才使用其中 `image` 指向的 PNG。摘要保留程序、输入族、图和表的 SHA-256。检查 `comparison.csv` 的同一行即可复核一个壳单元。

| 列名 | 数据来源 |
|---|---|
| shell_id | 选定状态存活壳的用户单元号 |
| stored_tensor_mises | 从匹配点 NPZ 读六分量，按 Q04 定义复算 |
| native_tensor_mises | 从原生 SCL 六分量 CSV 独立复算 |
| fringe_input_mises | 按该存储点调用 `extract_field` 提取的等效应力 |
| native_fringe_mises | 实际出图作业中另行读出的原生等效应力 |

遇到同层命中多个存储点、无匹配、用户编号缺失、绘图数值或图例不符时停止。仅用于有存活标记、显式多存储点和完整六分量的普通壳结果，选定范围最多 1,000 个存活单元。保留原单位和存储坐标。画图关闭平均，仅检查原始场量、原生标题、图例刻度、极值和着色区，不从图上给每个像素指定所属单元。中途失败时子目录可能已有诊断表或图。

## 公开结果实测

[UQPy 壳片](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles)使用三卷结果。[螺栓连接](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)使用 103 卷。文件版本 4.10.0.1、4.11.0.1、4.12.0.1、4.13.0.1 各一套。实际执行代码的核心文件与 `b017fa7` 一致，新增客户端的摘要和每次核对保存在[记录](verified.json)中。

| 输入 | 层名与匹配点 | 存活壳 | 最小值 / 最大值单元号 | 图中场值与复算值的最大绝对差 |
|---|---|---:|---|---:|
| UQPy 第 40 态，整片 | mid → 1 | 75 | 5 / 65 | 4.8991 × 10⁻¹⁰ 以内 |
| 螺栓第 102 态，部件 20 | outer → 3 | 556 | 200510 / 200018 | 2.3542 × 10⁻⁸ 以内 |

四版合计输出八张图和八张对照表，共 2,524 行，包含重复验证的单元号。两例的六分量原生记录均与对应存储点逐值相等，Q04 的两个复算列与图输入列相等。另以三个法向应力差的平方和的一半加上三个剪应力平方和的三倍，再开平方独立复核。按用户号检查每行的实际出图值，取相对容差 10⁻⁶、绝对容差 0。两例的图中极值编号与原始数据一致。UQPy 的空标题按占位规则核对。

另用 [tensor_sampling](../q03-tensor-sampling/report.md) 对同一螺栓状态和部件分别运行 `mid`、`inner` 和 `outer`。四版均唯一匹配 1、2、3，独立核对 12 个原生作业、40,032 个带符号的应力分量。此处只是该模型三个层的单独验证，未将该对应关系写成程序默认值。

## 不能交付的输入

下面的情况应当保留诊断信息，不产生最终对照表、合格图和摘要。前置检查属于主机端，不能计入原生运行数。

- [solid-int](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) 第 1 态部件 3000 的 `mid` 原生应力全部为零，四版都同时命中 5 个存储点，无法唯一选层。使用 `--state 1 --part-id 3000 --layer mid` 复现。
- 对以下三例用第 1 态、不指定部件、`mid` 验证输入边界。[QD 壳片](https://github.com/qd-cae/qd-cae-python/tree/805e19645c2acaf8725194a0803e2e86fda7201d/test)超过一次原生选择 1,000 个单元的上限。[水球模型](https://github.com/prabhatkumar8453/Modelling-strategies-for-numerical-simulation-of-Water-sphere-FSI./tree/a062c9bbd83020ffe3f6841e5ed620bb64979cfa)未读到时间帧。[鸟撞样本](https://github.com/loumalouomega/meshioplusplus/tree/5ec46b9cf85242ee9aa3a90e4e4fa183ad300d4d/tests/python/meshes/lsdyna_d3plot/dyna/bird_strike)触发读取器壳布局警告，存活标记与部件索引不满足当前校验，未据此推断壳层或物理删除。

## 自动选点功能加入后再次核对

[新版记录](verified-auto.json)采用引入 [MCP 自动选点](../q02-auto-point/report.md)的代码树。上述客户端仍用独立六分量作业判层，调用出图时显式指定匹配到的整数位置。四版各复跑两个正例和一个全零态反例。正例共 2,524 行，全部原生六分量、出图用标量与四列 CSV 均与首轮摘要相同。全零态在四版仍然拒绝，三项主机前置检查重新运行，错误类别均未变化。

这一轮没有重新采集首轮的 12 项螺栓三层选择器对照。记录中这组数据单列为原始来源，4 万余分量不重复计入新增观察。两轮的原始作业号和导出摘要通过[回归测试](../../../../tests/test_shell_layer_receipts.py)相互核对。

## 加入独立桌面渲染路径后的旧版回归

[第三轮记录](verified-window.json)使用含有独立桌面路径的代码。4.10.11、4.11、4.12 和 4.13
仍以无图形模式执行。每版的 UQPy 壳片第 40 态均匹配中层第 1 点，Bolt B 第 102 态的部件
20 均匹配外层第 3 点。按单元号重算 2,524 行结果，六分量记录与标量表的摘要未发生变化。
全零态仍有 5 个候选点，四版均拒绝。QD、水球和鸟撞样本在 4.13 的前置检查均给出相同原因，
未启动原生渲染。保留首轮 12 项层序对照，未将它们计作本轮新增测试。

## 四版壳层复测与中断留档

[本轮记录](verified-d14.json)来自提交 `96193f8e751803798e18cda395880a4608af084b`。按单元号重读全部应力张量和原生标量 CSV，8 张图合计 2,524 个存活壳单元。六个应力分量与独立读取结果逐项相等，原生等效应力与张量重算值的最大绝对差为 2.35420 × 10⁻⁸。4 次全零态请求均在渲染前拒绝。与上轮相比，6 份 PNG 逐字节相同，4.11 的 2 份只在左下角的 FPS 数字区域变化。原始文件哈希及差异坐标均有保留。

4.13 首次运行在 Bolt B 渲染完成前中断。同组已生成的 UQPy 图和未完成的 Bolt B 作业单独留档，不计入上述统计。复测使用了新的工作区。12 项历史层序标定保留原始来源。另用原始文件复查 QD、水球和鸟撞三个前置拒绝条件，未调用原生程序。
