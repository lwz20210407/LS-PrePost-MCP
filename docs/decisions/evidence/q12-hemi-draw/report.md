# 半球冲压中工件场量与能量的核对

用 [VTK 半球冲压测试数据](https://github.com/Kitware/VTK/tree/3401f288fab60cac9f423b4dbf1fe0f376cb557b/Testing/Data/LSDyna/hemi.draw) 对比同一次计算的三种记录。关键字给出工件归属，d3plot 给出变形及应力，GLSTAT 给出能量平衡所需的外功。全部保留模型单位。**同一时刻的两份总能量有差异**，本例的平衡残差使用 GLSTAT 中的总能量和外功。

## 复现

[主机记录](host.json)中四个输入的 `fetched` 字段是实际使用的下载地址。将各文件按 `path` 命名，逐项比对 VTK 提交中的 SHA-512 指针。它们均来自 vtk.org。版权与再发布条件见 [VTK 许可](https://github.com/Kitware/VTK/blob/3401f288fab60cac9f423b4dbf1fe0f376cb557b/Copyright.txt) 与 [Kitware 关于测试数据的说明](https://discourse.vtk.org/t/availability-of-testing-data-associated-with-vtk-and-paraview/6481/2)。仓库不收录输入文件。

在装有完整结果依赖的环境中，把仓库根和 `src` 加入 PYTHONPATH。每次运行使用新的输出目录。默认调用只读取原件。后两次显式请求在输出目录内另建供 LASSO 读取的兼容副本。三次均通过独立 MCP 客户端执行，不启动求解器或 LS-PrePost。

~~~text
python -m examples.workflows.hemi_draw hemi.draw results-original
python -m examples.workflows.hemi_draw hemi.draw results-full --profile full --legacy-copy
python -m examples.workflows.hemi_draw hemi.draw results-compact --profile compact --legacy-copy
~~~

每个输出目录的 `summary.json` 将原件与副本的测量分开。一项返回失败时检查对应的 `work/jobs/<job_id>/job.json`。这里只接受四个输入的指定内容与完整两卷文件族。[读取核对](../../../../examples/workflows/hemi_draw_source.py)参考 [VTK 读取器](https://github.com/Kitware/VTK/blob/3401f288fab60cac9f423b4dbf1fe0f376cb557b/IO/LSDyna/vtkLSDynaReader.cxx) 的控制字位置，并直接检查原始 ID 表、几何、状态长度、删除槽位及卷尾标记。

## 原始输入

- **Q01** 原始 `result_info` 三次均失败，LASSO 2.0.4 报 `Invalid header entry ndim: 6240587481094`。保留全部作业编号与错误原文。原始 2009 年 MPP971 文件的类型字为零。
- 两卷分别存有 31 态和 1 态。直接读取共 1,603 个节点、1,453 个壳单元。原始关键字中 1,599 个节点的坐标、1,452 个壳的连接与部件槽位全部对应。另有 4 个节点和 1 个壳不属于这份关键字的清单。工件由关键字的部件 1 确认，共 528 个壳。
- **Q12** 原始 GLSTAT 的 `check_energy` 三次均成功，能量 CSV 摘要相同。逐行核对 121 个时刻的总能量、动能、内能、沙漏能、滑移能、外功、阻尼能、侵蚀分量和残差。没有输入 MATSUM，也没给阈值，`passed` 保持空值。
- 末时刻 5.99893 的总能量为 467.158，外功为 466.313，平衡残差为 0.845。最大绝对残差为 0.856，最大相对残差约为 0.1824%。沙漏能与内能之比的峰值约为 3.7223%，有 34 个时刻因内能分母过小保留空值。
- 按 GLSTAT 原有的六位有效数字匹配时间，不插值。31 个唯一配对的时刻动能与内能均相符，30 对总能量有差异。该样本的 d3plot 总量与动能加内能的相对差小于 `2e-7`，GLSTAT 还单独记录了滑移能、沙漏能和刚性墙能量等。第 32 态的时刻约为 6.00056，已超出 GLSTAT 末时刻，未作配对。

## 原始两卷的 LS-PrePost 4.13.0.1 核对

[原生记录](original-413.json)来自 compact 的两次串行 `run_script` 调用。LS-PrePost 收到的两卷与 VTK 原件逐字节一致。DataCenter 在末态读到全部 32 个时刻、1,603 个节点和 1,453 个活跃壳单元。原生部件编号为 1 至 5，名称均为空。板料的归属另经关键字和原始连接关系核实。

第 30 态的模型时间为 5.7997517585754395。按板料 528 个壳的用户编号配对应力六分量，原生 `INNER` 与第 2 存储点逐值相等。第 1 和第 3 点分别有 528 个单元不符。用原始张量计算 von Mises 应力，与原生逐单元输出的最大绝对差约为 5.3813 × 10⁻⁸。未作节点平均。3300 × 2550 原图的时间、量名、11 个刻度和极值均经核对。最低值 0.0221812 位于 165 号壳，最高值 0.495167 位于 391 号壳。没有验证图中模型标题。该匹配只说明本算例的这个状态，不能推断其他模型的层次顺序。

[复查客户端](../../../../examples/workflows/hemi_draw_native.py)默认只验证输入并打印计划。第二行显式指定原生程序和配置，在新目录里使用临时配置，串行运行两个独立的无界面作业。第三行只回读原作业，不启动 LS-PrePost。运行前将示例名替换为本机实际路径。图像在 `native-check/work/jobs/<field.job>/fringe.png`。

~~~text
python -m examples.workflows.hemi_draw_native hemi.draw
python -m examples.workflows.hemi_draw_native hemi.draw --execute native-check --executable lsprepost.exe --config lsppconf
python -m examples.workflows.hemi_draw_native hemi.draw --verify native-check --executable lsprepost.exe --config lsppconf
~~~

[回执测试](../../../../tests/test_hemi_draw_native_receipts.py)保留了原生调用与主机读取结果的区别。提交 46faa7f5fd99313f903b0250a0740d05c4309f7f 中的服务端执行了原生作业，随后用上述客户端独立复核。此处未调用 `render_fringe`，也未消除原始 `result_info` 的失败。

## 仅在显式兼容副本上获得的 MCP 结果

副本只把主卷从零开始偏移 44 处的一个字节由 0 改为 1，明确标注为单精度 D3PLOT。所有其他字节及续卷逐一核对。LASSO 读取副本的 16 组数组与独立读取原件的结果逐值相同。副本上的 `result_info` 识别 32 态，末态删除壳数为零。读取器没有独立的用户部件 ID 表，仍报告 `part_id_scope=unavailable`。

[客户端](../../../../examples/workflows/hemi_draw.py)先在全模型 1,453 个壳上核对场量，再用已对照关键字的壳编号定位工件极值。第 2 存储点不预设为任何几何表面。

| 场量 | 状态 | 工件最小值及壳编号 | 工件最大值及壳编号 |
| --- | ---: | --- | --- |
| von Mises 应力 | 30 | 0.0221812，165 | 0.495167，391 |
| 等效塑性应变 | 31 | 0.0626071，42 | 0.424272，313 |

另外逐态核对节点 1、7、568 的 Y 位移与速度，壳 13、313、391 的等效应力与塑性应变。位移由变形位置减去参考坐标得到。共 12 条时程，每条 32 个状态。full 与 compact 的 2 个场量文件和 12 个时程文件分别逐字节一致。

[隔离测试](../../../../tests/test_hemi_draw.py)检查越界输入、异常续卷、重复打印时间及记录损坏。[回执测试](../../../../tests/test_hemi_draw_receipts.py)核对原始失败与副本结果的分界。这份证据只适用于指定算例，不说明一般旧格式已获支持。
