# A10 独立题集的源码与漏检复核

沿用[原始评测协议](../a10-frozen-20/protocol.md)、首次得分与全部漏检。两份配置各执行 40 次 MCP 调用。二者的排名文件 SHA256 相同，分类统计只计算一组。随后按原索引、原题、原程序和原评分函数进行本机只读复核，40 次检索及引文与首次结果相同。

## 配对结果

| 类别 | 两种范围都命中 | 仅启用外置时命中 | 仅公开时命中 | 均未命中 |
|---|---:|---:|---:|---:|
| 命令 | 0 | 0 | 1 | 2 |
| 脚本 API | 1 | 1 | 0 | 2 |
| 关键字字段 | 2 | 0 | 0 | 2 |
| 用户指南 | 0 | 2 | 0 | 1 |
| 配方 | 2 | 0 | 0 | 1 |
| 已知问题 | 2 | 0 | 0 | 1 |
| 合计 | 7 | 3 | 1 | 9 |

公开范围仍为 8/20，启用外置资料仍为 10/20。英文分别为 0/10 和 2/10。启用外置后，命令类的唯一得分丢失。公开范围中该题有两条正确引用，排在第 1 和第 3。启用外置后前三条都是外置资料。另一次只读观察将返回条数扩展到 10，核对前三条未变化，查到相同的两份公开引用排在第 5 和第 7。原评分只取前三条。

按[原命令评分规则](../../../../tools/evaluate_knowledge_profiles.py)，标题或片段中必须有一行以完整命令起始，允许缩进，命令后需为空白或行尾。外置首条的原文包含该词组，标题和整块原文仍不符合上述语法。其余两条原文均未出现该词组。两种范围共返回 78 条次引用，将每条片段换成其对应完整索引块后，命中位无一改变。因此本例存在实际排序回退，片段截短不能解释漏检。词组出现本身不能证明引用能解答工程问题。改进后沿用本题集仅作回归。

## 版本和复查

[分类及来源记录](review.json)逐项列出 15 个检索文件和两个评分文件的 Git blob、LF 及 CRLF 摘要。`28a911e` 至 `26943e10` 共 33 次提交，`8b32a4f` 至 `26943e10` 共 13 次提交，期间 `src` 子树一直是 `552630ed3c85d0324351e81e8a21f59a74d9a52f`。评分器在首次查询前只修正了一行输入格式校验，允许点分 API 标识。匹配函数和冻结答案均未变化。

- 无 Git 元数据可运行 `python -m pytest -q tests/test_knowledge_frozen_source_review.py tests/test_knowledge_frozen20.py`。根据[原提交的文件清单](tree.json)中 325 个 blob、名称及模式，按 Git 树排序和对象编码逐层重建 `src` 子树，核对 15 个文件在原树中的身份，并交叉检查分类及原成绩。
- 持有被测版本 `28a911e` 的源码副本，可另运行 `python -I -B tests/test_knowledge_frozen_source_review.py --historical-source $env:LSPP_FROZEN_SOURCE`，逐文件重算 15 个 Git blob 及 LF、CRLF 摘要。提供不同版本会在发生变化的文件处报错。
- 有完整 Git 历史可运行 `python -I -B tests/test_knowledge_frozen_source_review.py`，从原始提交检出全部 15 个文件的字节，核对五个阶段的源码树和评分器变化。后续版本对检索输入的改动由 `tests/test_a10_current_replay_evidence.py` 及其当期公开重放记录另行核对。
- 持有本机原件的审阅者可在下列受控目录复核。被测源码为 `28a911e`，评分目录需保留原始 CRLF 字节、初次汇总及 `8b32a4f` 的评分函数，本次使用 `8efc07c`。排名目录含 `full.json`、`compact.json`，输出使用未占用的文件路径。首次运行的检查脚本使用 LF，换行差异会影响该脚本自身的原始文件摘要。

```powershell
python -I -B tools/verify_frozen_knowledge.py --source $env:LSPP_FROZEN_SOURCE --scorer $env:LSPP_SCORER_SOURCE --index $env:LSPP_KNOWLEDGE_INDEX --cases $env:LSPP_FROZEN_CASES --rankings $env:LSPP_REFERENCE_WORK --output $env:LSPP_LOCAL_REVIEW
python -I -B tests/test_knowledge_frozen_source_review.py --local-review $env:LSPP_LOCAL_REVIEW
```

题目、答案、索引、逐题排名和本地核验文件均留在仓外。公开记录仅含分项汇总、退位诊断和文件摘要。缺少原件时能核对软件身份及统计关系，无法独立判断引文语义是否充分。此轮未更改检索行为或验收状态。
