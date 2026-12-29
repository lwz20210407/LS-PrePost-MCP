# 第五轮独立评审与反例复核

2026-12-29，AGY 分九组只读抽查提交 `91e702e2e1c44fc4e0c18439c855cc6ded81be7a`，对应 Git 树 `dcc737f8ab3b56c29b5c6abb6b19e38a1e4aba99`。评审人员阅读源码和原生作业记录，没有重新启动 LS-PrePost。九组均未建议将所审功能改为 `done`。下表列出需要复验的条件和可定位的样本。评审提出的怀疑仍需用实际输入区分产品缺陷、证据遗漏和超出原条件的要求。

| 范围 | 抽查记录 | 复核结论与下一步 |
|---|---|---|
| P02、P03 | [INCLUDE 编辑](../p02-parameter-replay/report.md)、[材料与截面](../p03-binding-replay/report.md)、[单位](../p03-stdio-units/report.md) | P02.1 的指定单文件改动保留。P02.2–6 需要对长格式、插入位置、删除后的依赖引用、表达式和原生重开逐项复验。P03.1–3 检查材料字段与单位、重复 PID 及 Part 关联。失败重载会触发 [JobResult 必要检查](../../../../tests/test_required_checks_review02.py)，不能只看构造时传入的状态。 |
| P11 | [五版保存与重开](../p11-save-stdio/report.md) | P11.1–3 退回。核查 INCLUDE 树、目标路径边界和预期为零的计数。保存前拒绝不能代表重开后报告差异。 |
| P09 | [重复定义](../p09-coverage-audit/duplicates.md)、[质量阈值](../p09-coverage-audit/limits.md) | P09.1–3 退回。壳的第一或第二个必填角点为零时不能用第三个角点替代。未评级实体参与阈值检查时应报告覆盖缺口。P09.4 以原模型摘要和只读标记为据，作业目录副本与输入文件分开核查。 |
| Q03 | [场量逐行对照](../q03-serial-tensors/report.md) | Q03.1–3 退回。检查数值精度、身份列、批间时间容差、未提供删除标志的处理和多积分点壳。保留原生 mid 未匹配的样本。 |
| Q05 | [原始存储点](../q05-d3plot-histories/comparison-d56.md)、[部件与全局量](../q05-native-mpp/owner-d56.md) | Q05.1 的四种模式分布在 d3plot 与 binout 两组，各有真实用例。Q05.2 保留多实体逐条标识证据。Q05.3 需复核不同采样点产生相同数值时的解释，尤其是全零状态。 |
| Q09 | [五版动画](../q09-field-movie/von-mises-d56.json) | Q09.1–3 退回。已有 full 的 GIF、compact 的 MP4 及第 37、39 态独立静帧。需核查两种入口、帧时序和实际解码后首末帧的感知哈希能否从原始记录独立重算。 |
| Q12 | [能量项](../q12-native-binout/report.md)、[部件分解](../q12-partition/report.md) | Q12.1–3 退回。重点构造损坏的 ASCII 部件头、侵蚀能、时间轴错位与未给阈值的对照，核对能量归属和报告结论。 |
| A07 | [命令交接](../a07-mcp-handoff/report.md)、[螺栓云图](../a07-bolt-replay/report.md) | A07.1–4 退回。分别检查视图过滤、未识别命令的保留、两个独立参数对产物的影响和带退出命令的测试骨架。 |
| G03、G04 | [双坐标选区](../g03-paired-sets/states.md)、[显隐状态](../g03-selection-visibility-replay/report.md)、[实体识别](../g04-paired-identify/context-38.md) | G03.2 的五版 255 行位置与入选编号支持两种坐标模式。其余条件继续核查同网格解析、传递到下游工具和隐去部件的保护。G04.1–2 复核材料归属、删除状态及零应力时与 Q03 的一致性。 |

## 统计口径

[逐条证据表](../v05-criteria/report.md)保留旧样本链接。对已有反例或关键步骤无法复读的条件，暂列为“部分证据”。原生作业数、测试通过数及单个观察值均不计入正式验收。后续修复在新提交上重新核对后再更新。
