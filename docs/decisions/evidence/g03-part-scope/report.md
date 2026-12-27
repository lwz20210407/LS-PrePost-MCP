# G03 部件范围检查后的选区复测

在干净提交 `612b716bdc6fc79ab7f228a440b8d74fa89a3c64` 上按[节点](../g03-result-surface/report.md)和[壳片](../g03-feature-angle-states/report.md)的原命令与输入，经 full 和 compact 的 stdio MCP 接口运行。两次采集的 1,116 份文件快照一致。与[端点归属复测](../g03-endpoint-replay/report.md)相比，旧清单里变更的模块为 `entity_query.py`。新记录额外绑定 `domain/model/selectors.py`。两份新记录均保留前一份记录的摘要。

| 原样重放的范围 | 两种配置合计 | 结果 |
| --- | --- | --- |
| [8 组节点](surface.json) | 48 次识别，14 次时程 | 396 条曲线，34,416 个采样点 |
| [6 组变形壳片](states.json) | 36 次识别，10 次场量，10 次时程 | 部件范围 15,046 行，选中 154 行，256 条曲线，21,482 个采样点 |

118 个作业编号与前两轮 236 个编号互斥。每个场景的网格、部件、参考态和变形态成员、警告、数值及摘要与前次一致。Bolt B 的窄盒试验保留一个壳片进入和另一个选区由一个变为空的两种结果。空选区跳过相应的场量与时程。配对失败仍然拒绝，不将 HAT 的部分归属及 d3plot 材料或截面编号缺失算为成功。本轮只在主机运行，不启动原生程序或求解器。

可执行 `python -m pytest -q tests/test_feature_angle_states_receipts.py tests/test_result_surface_receipts.py` 核对先前记录、源码及本次全部场景。
