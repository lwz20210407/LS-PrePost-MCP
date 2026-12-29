# P09 由调用者指定质量阈值

检查结果中的 `data.ok` 只表示已检查的主机项目有没有客观缺陷。判断工程限值时，读取 `checks` 中的 `caller_quality_limits`，结合 `data.threshold_violations`、`data.thresholds_not_applied` 和 `data.complete`。例如，壳面积为 1 本身不构成错误。当调用者指定最小面积 1.5 时，该壳会出现在超限清单中。

## 重现原评审的请求

使用[测试模型生成函数](../../../../tests/test_model_audit_recipe.py)的 `mixed(0.)`。在干净提交 `648be4db` 的 full 和 compact 服务分别通过 stdio 发出八个请求，调用 `check_model`。每次都核对输入摘要。两种入口均未启动原生程序，也没有创建作业或写出模型。[实测记录](limits-d59.json)保留 16 份响应摘要。

| 请求 | 限值检查 | 结果 |
|---|---|---|
| 将阈值名拼为 `misspelled` | 请求失败 | 指出未知键，没有质量结论 |
| 省略阈值 | not_applicable | 只给出实测值，壳 501 面积 1，四面体 601 体积 1/6 |
| 最小面积 1.5、最小体积 0.5 | failed | 501 和 601 分别出现在对应的超限清单 |
| 最小面积 1、最小体积 0.1 | passed | 面积恰好达到限值，两项均满足 |
| 指定梁长度，模型没有梁 | missing | 明确列出未应用的 length，覆盖不完整 |
| 跳过网格检查但指定最小面积 | 请求失败 | 指出必须启用网格检查 |
| 提交空阈值表，再次省略阈值 | not_applicable | 两次都没有沿用上一次给定的限值 |

## 与五个版本的原生检查联用

[嵌套装配](../p09-nested-check/replay-d55.json)中，两条入口在五个版本上的十次无阈值调用均为 `not_applicable`。另十次按给定的面积和体积限值识别 501 和 601。原生 Keyword Check 与调用者定义的网格限值分别判定。

[缺失节点的复测](missing-node.json)保留五版两路调用的十组原生作业和原始变体。实体 1 缺角点 90，要求长宽比限值 1.5 时无法评级。十次均将限值检查标为 `missing`，且客观缺陷检查失败，未将已评级单元超限数为零解释为全模型通过。4.11 和 4.12 各有一次原生报告额外列出体积错误。不同版本的原始报告按各自身份保留。

[主机复核](../../../../tests/test_model_quality_limit_profiles.py)、[嵌套装配复核](../../../../tests/test_nested_assembly_receipts.py)和[缺失节点复核](../../../../tests/test_model_audit_ungraded_replay.py)分别验证上述三组证据。
