# P09 实体模型的 Keyword Check 交叉检查

2026-12-27 在 Windows 上串行检查一个公开模型和七个可重建的变体。原模型来自
[PyDYNA 公开测试数据](https://github.com/ansys/pydyna/blob/3286c93226b37541105d5cf385aca45f7ab67f29/tests/testfiles/initial/solution/test_elementary_transform.k)，
含 24 个节点、5 个八节点实体。保留原文件，所有故障均写入工作副本。
主机通过 MCP `check_model` 检查，显式设置长宽比上限 1.5 和重合距离 0.000001。
原生端通过 MCP 准备、核对并执行 `modelcheck checkgeneral` 和 `modelcheck writetofile`。

| 输入 | 主机检查 | 原生 Keyword Check 与导入日志 |
| --- | --- | --- |
| 未修改 | 0 个错误，最小有符号体积 64 | 五版均无发现 |
| 新增材料 901 | 未被引用 | 五版均指出材料 901 |
| Part 1 引用缺失材料 902 | 报告 MID 902 缺失和 MID 1 闲置 | 五版另报 24 个节点无质量。4.14 缺少其余版本中的 Part 1 材料错误 |
| 复用材料 1 | 指向两个重复定义的位置 | 导入日志记录重复，Keyword Check 只统计一个材料并显示无发现 |
| 单元 1 最后一个节点改为 90 | 节点 90 缺失，19 闲置，仅 4 个完整单元参与评分 | 五版均指出 90 和 19。此次 4.10 和 4.12 另报单元 1 负体积，缺失节点时其几何量不可验证 |
| 单元 1 反向连接 | 有符号体积 −64，最小缩放雅可比 −1 | 4.10 至 4.13 报负体积，4.14 与干净报告字节相同 |
| 节点 70 与 1 重合 | 指出两节点和间距 0 | 五版仅报节点 70 闲置 |
| 拉长单元 5 | 长宽比 4 超过给定阈值 | 五版均无关键字问题 |

4.13 的 full 和 4.14 的 compact 各通过八个工作流对照。
4.10 的 full、4.11 的 compact、4.12 的 full 通过独立兼容性探针分别执行相同 MCP 操作，
24 份报告中有 22 份与 4.13 的对应报告字节相同。上表保留另外两份差异。
4.10.11 安装版报告文件版本 4.10.0.1。它和 4.11 的固定资源都标为 4.9.0.1，
原样记录资源冲突，各版本均未声明运行时版本识别通过。

随后对 4.10 至 4.13 各自用相同可执行文件、相同模型和相同检查程序
[重跑一次缺节点反例](missing-node-replays.json)。四次仍报告节点 90 缺失、19 闲置，
均没有额外负体积错误。4.10 和 4.12 的首次与复测报告不同，附加诊断有波动，
目前没有证据解释原因。复测源树与首测不同，记录的七个关键文件摘要一致。
对这两版的这个输入，校验器只接受已观察到的两种精确结果，任意其他错误、节点号、
类别、条数或次序变化仍会拒绝。两轮主机均剔除单元 1，未用缺失节点的几何量作判断。

## 复核与边界

旧解析器在 4.14 干净样本上拒绝了实际报告。修正后同一份报告摘要再次出现，
新解析器按原生的 Error、Warning 列序和实际六类关键字逐项核查。
检查包括命令回显、输入和输出摘要、终态、隔离与配置保护。40 个执行作业均退出 0、
无超时、配置源未修改。进程层的 `engine_status` 仍为 `unverified`。
此记录只支持以上样本和操作的对比，不覆盖其余模型、提交求解的可行性、配方链路或完整 P09 验收。
未运行求解器或修改原模型。

[脱敏回执](observations.json) 包含旧失败、实测源树、工作树状态、可执行文件摘要、作业标识、
主机结果、原生分类和报告摘要。原生日志仅在任务临时目录保留。
在仓库根目录用 `python -m pytest tests/test_solid_keyword_receipts.py tests/test_solid_keyword_audit.py`
离线复核。已取得原始字节的公开输入时，可运行
`python -m examples.workflows.solid_keyword_audit --source test_elementary_transform.k --output fresh --profile full`
复核主机。显式提供 `--native-executable` 后才会串行启动八个原生检查，输出目录须为新路径。

## 通过 MCP 检查工程师自己的平铺模型

在已配置 LS-PrePost 的 MCP 中用 `find_recipe(query="keyword_check", task_id="P09")` 查找，
再用 `run_recipe(recipe="keyword_check", model="work/model.k")` 执行。
`data.keyword_check` 返回各类别统计、总数、诊断编号、能明确识别的诊断级别和导入告警。
编号或级别有歧义时保留原文，相关字段为 `null`。长报告只内联前 100 行，完整的
`findings.txt` 及原生日志通过对应产物和证据字段返回。作业成功只说明检查完成，
还须分别查看 `keyword_findings` 和 `input_diagnostics`。网格质量、重合、重复定义
及其他引用问题仍须调用 `check_model`。不自动修复，也不判断求解是否可行。

另在集成树 `6e57e05ae89f1e36806237deee5f1a5fbffc07ab` 上通过真实 stdio MCP
串行运行了[配方测试](../../../../tests/test_keyword_check_recipe.py)。五个文件版本均各跑
一次 full 和一次 compact，使用仓内 impact 教学模型的单文件副本，77 个节点、24 个实体。
full 原样无发现，compact 插入未引用材料 901，五版都精确报告唯一编号 901，
模型检查状态为 `failed`，执行状态为 `succeeded`。此模型在五版均显示 TITLE，
前述公开模型 4.14 缺少 TITLE 的情况只针对该输入。十份[配方回执](recipes.json)
记录启动时源快照、实测的候选清单与模板摘要、两个模式的输入以及逐作业结果。
复核后只对实测文件版本标记 `c_nographics`，`runc` 仍未验证。
