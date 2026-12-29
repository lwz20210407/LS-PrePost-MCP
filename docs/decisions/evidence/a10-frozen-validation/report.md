# A10 原封存题的双接口回归

同一组 20 道[事先封存的题目](../a10-frozen-20/protocol.md)在当前版本上复测。使用与[首次测量](../a10-frozen-20/report.md)相同的 45 份外置资料时，默认公开检索仍命中 8/20，允许外置资料后命中 10/20。逐题比对未发现先前命中变为未命中，也没有新增命中。本轮用于回归，不构成新的独立评测。

## 对照外置资料的范围

提交 `a6dde2a55e0040b92b77af25596cbc47468134ff` 下重建两个索引，公开库的 68,385 项逐条一致。较小的索引使用[八份资料](../a10-external-validation/report.md)，另一个使用原先封存的 45 份资料。两者均含 API 193 条和命令 16 条。指南分别有 10 条、793 条。原 45 份资料的 1,002 条外置文档与历史数据库逐列相同，八份资料的 219 条外置文档都在其中。

| 查询类别 | 题数 | 公开前三命中 | 允许八份资料 | 允许原 45 份资料 |
|---|---:|---:|---:|---:|
| 命令 | 3 | 1 | 0 | 0 |
| 脚本 API | 4 | 1 | 2 | 2 |
| 关键字字段 | 4 | 2 | 2 | 2 |
| 用户指南 | 3 | 0 | 0 | 2 |
| 配方 | 3 | 2 | 2 | 2 |
| 已知问题 | 3 | 2 | 2 | 2 |
| 合计 | 20 | 8 | 8 | 10 |

每份索引分别由 full、compact 两个 stdio 进程检索。每个接口分别在默认公开范围及允许外置资料的范围各查询 20 次，共 160 次调用。各索引内两个接口的排序回执逐字节相同。公开检索未返回外置引用。初次测量时观察到的[命令类失分](../a10-frozen-source-review/report.md)仍然存在。

公开范围中文命中 8/10，英文命中 0/10。允许八份资料时分别为 7/10 和 1/10，允许原 45 份资料时分别为 8/10 和 2/10。八份资料的结果虽与公开结果总分相同，API 有一题从未命中变为命中，同时有一道命令题失分。

## 保留评分器拒绝记录

原[评分器](../../../../tools/evaluate_knowledge_profiles.py)要求返回版本与索引字段一致。当前服务将 `catalog` 和 `unspecified` 显示为索引文本的 SHA256，另附范围说明。首次使用八份资料运行原评分器，引用核验拒绝此差异。该次无完整成绩，错误与回执摘要保留在[核对记录](audit.json)。

为复测，在项目外生成仅调整版本校验的评分器副本。对这两个原始标记，必须同时返回由 SQLite 原文重新计算的完整摘要与固定的版本范围说明。明确版本仍须原样匹配。其他字段、片段、问题顺序、答案匹配规则、评分和统计不变。原评分器、原问题、首次结果均保留。回归没有执行 LS-PrePost 或求解器。

## 本地复现

在装有项目开发依赖的环境中，从当前仓库根目录执行。使用有权访问的原题、上述索引、指定被测提交的干净源码目录，及尚未创建的本地输出目录和脚本路径。两次复测必须分开输出。下例使用原 45 份资料。

```powershell
python -B tests/test_knowledge_metadata_replay.py --write-adapter "$env:LSPP_REPLAY_SCRIPT"
$env:PYTHONPATH = "$env:LSPP_FROZEN_SOURCE/src;$env:LSPP_FROZEN_SOURCE"
python -B "$env:LSPP_REPLAY_SCRIPT" --source "$env:LSPP_FROZEN_SOURCE" --index "$env:LSPP_KNOWLEDGE_INDEX" --index-sha256 2b570f7babeb4713fec068239f8781282dcca0aae5b99f8493465735415c15b2 --cases "$env:LSPP_FROZEN_CASES" --cases-sha256 f659ae6173161947e24fdb9c179e150659d8df9b682e6472023364e35d7a9364 --output "$env:LSPP_REFERENCE_WORK"
```

题目、答案、逐条排名、外置资料与原文片段保留在本机。仓库中只保存汇总、对照和校验摘要。可用 `python -m pytest -q tests/test_knowledge_metadata_replay.py` 离线核对，不要求外置资料。
