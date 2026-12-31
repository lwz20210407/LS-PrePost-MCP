# P09 单次调用综合模型检查

通过 MCP 的 `find_recipe(task_id="P09")` 查询 `model_audit`，再调用 `run_recipe`。下例中的质量阈值和长度容差是复现输入。实际模型应按本项目单位和网格要求指定。

~~~json
{"recipe":"model_audit","model":"<model.k>","parameters":{"thresholds":{"area":1.5,"volume":0.5},"coincident_tolerance":0.000001},"launch_mode":"c"}
~~~

只查看原始数值时可传 `parameters={}`。此时坐标完全相等的节点仍会被列出，质量不采用隐含物理阈值。检查限无 INCLUDE、可读、可绑定输入摘要的单一关键词文件。主机 `check_model` 和原生 Keyword Check 用同一份输入，两个来源的诊断分别保留。

* `data.model_audit.issues` 按来源和实体 ID 列出问题。重合点对还带另一个节点 ID 和距离。不同来源可能报告同一根因，记录数不能当作独立缺陷数。
* `data.model_audit.complete` 与 `coverage_gaps` 记录未评级网格、导入告警、诊断无唯一 ID、截断、阈值无对应单元等情况。合并索引最多 250 项，重合节点对最多展示 200 对。覆盖不完整时需查阅原始报告和日志。
* `data.check_model` 保留主机质量统计及引用诊断。`data.keyword_check` 和 `findings.txt` 保留原生分类、细节和原始输出。检查成功且模型有问题时 `check_status=failed`。不修改模型，不执行求解器，不判断模型能否安全提交求解。

## 配方实测

五个文件版本分别使用 [PyDYNA 固定样本](https://github.com/ansys/pydyna/blob/3286c93226b37541105d5cf385aca45f7ab67f29/tests/testfiles/initial/solution/test_elementary_transform.k) 和其七个可复现变体，另有两份[自建混合网格](../../../../tests/test_model_audit_recipe.py)。公开样本及变体通过 compact 调用，混合网格使用 full 和 compact 调用。每次均核对输入散列、原生命令和回显、完成计数、报告原文、主机复算及合并结果。

| 样本 | 观察 | 覆盖提示 |
| --- | --- | --- |
| 公开原件 | 24 个节点、5 个六面体，零问题 | 显式长宽比阈值 1.5 |
| 新增未引用材料 | 材料 901 | 两来源均报告 |
| 缺失材料 | 悬空材料 902、未使用材料 1 | 原生另有导入告警 |
| 重复定义 | 材料 1 | 原生表无此条，导入告警另列 |
| 缺失节点 | 节点 90、受影响六面体 1，原生另报孤立节点 19 | 单元 1 无法评级，导入告警另列 |
| 反转实体 | 六面体 1，主机有符号体积 −64 | 4.14 原生漏报，保留差异 |
| 重合节点 | 节点 1 和 70 的距离为 0 | 显式容差 1e−6 |
| 拉长网格 | 六面体 5，长宽比 4 | 主机按给定阈值检出 |
| 自建混合原件 | 24 六面体、壳 501、四面体 601，零问题 | 未给阈值，面积 1，体积 1/6 |
| 自建混合变体 | 节点 301 与 701 重合、材料 901 未使用、壳 501 和四面体 601 低于指定阈值 | 面积下限 1.5，体积下限 0.5 |

五版为 4.10.0.1 至 4.14.0.1，各完成 10 次检查。每个作业使用 Windows Job 隔离和 `c -nographics`，作业间无重叠。4.10 和 4.11 的固定版本字段均为 4.9.0.1，保留文件版本冲突与 `runtime_verified=false`。未验证 RUNC。使用的基线 HEAD 为 `82a17e5e5614b0d562a32cee0574d9772ae04c2a`，工作树包含未提交变更，实际集成源树及摘要分列在 [recipes.json](recipes.json)。主机数据散列按紧凑排序 JSON 计算，仅把核对过的当前输入文件绝对路径替换成文件名。

## 4.11 首轮拒绝和复测

初始树 `13213cf9d79c264e5c8cc51e02b189b3e8c662db` 在 4.11 的第七次检查后拒绝通过。相同缺节点模型此前报告节点 90 未定义、节点 19 未引用，这次还报告单元 1 负体积，与 4.10、4.12 已观察到的[波动](../p09-solid-audit/report.md)相同。缺节点的网格没有可确认的真实体积。这行原生日志不会替代主机的未评级标记。

复测树 `0da68d0389b61fd7e5b34ab6c14f5f51221fdaf0` 仅在该缺节点样本的 4.10、4.11、4.12 匹配这两种精确序列。仍要求完整分类计数、诊断顺序、两个节点 ID 及额外一行的确切文本和单元 ID，错误 ID、替代文字、重复或乱序均拒绝。配方程序、聚合代码及原生测试用例字节不变。4.11 在全新工作区完成全部 10 次检查，仍出现同一额外诊断。归档将首轮 7 个作业标为拒绝并单独保留，不计入通过的 50 个检查。

复现时将 `LSPP_P09_PUBLIC_SOLID` 设为上述公开原件的绝对路径，每版单独运行 `python -m pytest tests/test_model_audit_recipe.py -m native --run-native --native-strict --native-executable "<LS-PrePost.exe>" --native-output "<new-dir>"`。未设置该变量时只执行自建混合样本。
