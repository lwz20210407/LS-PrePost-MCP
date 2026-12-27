# Q07 曲线有效性与 Q05 时程数据回归

在干净提交 `8efc07c5290709cfabffbe11b0b29e7fccf75ac0` 上复测[初次修复](../q07-validity-review02/report.md)选择的九份测试文件。这九份文件的 Git 内容均与原记录一致。五个产品模块中，工程曲线读取模块未变。运算工具、曲线计算、后处理后端和公共契约在两轮之间有改动，已按新版本重新测试。

| 核查范围 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| 曲线有效性与时程删除标记 | 27 | 0 | 0 |
| 运算接口、差值和解析量 | 63 | 0 | 0 |
| 单位和工作流关联 | 39 | 0 | 0 |
| 另行核验的历史曲线、FAIR Train 和原生滤波记录 | 6 | 0 | 0 |

本次主机回归中的 129 项与证据复核的 6 项分开统计。原记录的 17 个基线失败和另一组 15 个失败均保留。无有效性声明的 CSV 不能据此认证物理有效性。此次未启动 LS-PrePost 或求解器。原生滤波的逐点误差见[双版控制组](../q07-version-selection-refresh/report.md)。

[记录](evidence.json)列出命令所需的文件列表、分组结果、逐文件校验和、JUnit 与输出摘要。复现时对 cases.tests 与 evidence_tests.tests 分别执行 python -B -m pytest -p no:cacheprovider -q，分别指定新的 --basetemp 与 --junitxml 输出位置。
