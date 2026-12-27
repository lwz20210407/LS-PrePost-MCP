# A08 历史原生实测与源码版本

[原始 4.13 汇编](../a08-413/report.md)把九批早期原生结果与一次后续离线审核分开保存。本次用九份原始 `execution-context.json` 和评审提交 `26943e10` 的完整祖先历史，再核对每个版本。这里没有启动新的原生进程。

## 30 份配方的来源

| 原始 Git 状态 | 实测批次 | 唯一配方数 |
|---|---|---:|
| 干净 | base | 4 |
| 有本地改动 | parts、measures | 5 + 2 = 7 |
| 未取得 Git 身份 | coordinates、geometry、motion、shell、guards、interfaces | 1 + 4 + 5 + 4 + 3 + 2 = 19 |

按原始用例的完整 pytest 节点标识去重。每批的原始文件清单保存在[源码记录](sources.json)中。以 base 为基准，逐批独立应用各自的差异项，空值表示删除路径。将还原的路径到原始 SHA256 映射按键排序并按 Python 默认 JSON 格式编码，九份记录全部复现原回执的 `source_snapshot_sha256`。原始 Git 身份缺失处仍为空。

## 版本核验结果

从 `28a911e` 到 `26943e10` 的 33 次提交、其中 `8b32a4f` 之后的 13 次提交，连同起点的 Git `src` 子树均是 `552630ed3c85d0324351e81e8a21f59a74d9a52f`。这证明离线审核使用的产品源码与评审提交一致。九批实测更早，以下 SHA256 前 16 位已统一换行，完整值在 `history_matches` 与 `reviewed_files`。

| 核心路径（相对 src/ls_prepost_mcp） | 九批原生实测 | 离线审核及评审提交 |
|---|---|---|
| automation/recipes.py | 77f0f079011a7654 | 7811e1c5a7725437 |
| server.py | 4f4c62d1f9447c04 | c62c2355987e8ba0 |
| programs.py | 02e11bad2fdb53aa | 9163ad75d8fb690b |
| data/operations.json | 6ab83cfedc5fcba0 | 10b246ea2c4e42cc |

对 76 个相对路径在评审提交全部祖先中检出 237 个不同的 Git blob，逐项比对原始字节、LF 和 CRLF。30 份模板均可对应同一内容。30 份配方说明中，10 份对应过往的不同版本，20 份未在同路径历史中找到完全匹配内容。6 个测试文件在九批出现 9 种路径与摘要的组合，1 种一致、2 种对应不同版本、6 种无匹配。记录中的 `seen_at` 表示可读取该文件版本的见证提交，无法由单个文件推定整批实测的 Git 头。

原记录足以证明旧版原生行为和模板延续性。调度层的四个文件都存在实质差异，仍需在具有完整身份的干净源码上执行相同 30 项用例，保留反例、重开以及先前的异常退出。此次源码核验不增加原生用例数或正式验收数。

## 独立复核

- 在不带 Git 元数据的源码包中，运行 `python -m pytest -q tests/test_recipe_413_source_review.py tests/test_recipe_413_evidence.py`。这会重建九份清单，核对配方到原始批次的归属、原始模板及当前配方调度边界。
- 在保留评审提交全部历史的仓库中，另运行 `python -I -B tests/test_recipe_413_source_review.py`。它要求完整历史，核查逐提交的树、每个见证提交的文件字节和没有匹配的路径。浅克隆不满足这一步。
