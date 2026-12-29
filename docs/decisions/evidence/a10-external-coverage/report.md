# A10.1 外置知识索引的六类检索复核

同一份外置索引分别通过 full 和 compact 的 MCP 标准输入输出接口检索。两次的命中顺序、返回内容和错误类别一致。
[原有的 20 个定向探针](queries.json)中有 19 个在前三条中找到目标，六类来源均有实际命中。脚本 API 命中 9/10，
用户指南 5/5，命令 2/2，关键字字段 1/1，配方 1/1，已知问题 1/1。定向探针已经公开使用过，不能作为独立留出集。
A10 维持 partial，未改变排序或登记新的原生验证。

## 查询与来源

页码按原 PDF 计数，行号从 1 开始，范围两端均包括在内。外部资料的行号对应同版工具提取的文本，
仓内文件的行号对应提交 `b4574709761d16d133ba3e86a6c622023f97fef5`。关键字字段单独标注卡片、偏移和宽度。
[证据清单](evidence.json)记录原文件及提取文本摘要、命中文档摘要、片段摘要和字符偏移。
[资料来源清单](../i05-official-references/evidence.json)列出每个外部资料编号对应的版本和地址。

| 类别 | 检索词 | 目标来源 | 原文定位 | 前三名次 |
|---|---|---|---|---|
| api | `SCLSwitchStateTo` | `lstc-scripting-r11` | PDF 第 2 页，第 64–76 行 | 2 |
| api | `SCLGetDataCenterFloatArray` | `lstc-scripting-r11` | PDF 第 4 页，第 144–155 行 | 2 |
| api | `SCLSaveDCToFile` | `lstc-scripting-r11` | PDF 第 5 页，第 199–208 行 | 1 |
| api | `SCLCmdResultGetValueCount` | `lstc-scripting-r11` | PDF 第 6 页，第 209–222 行 | 1 |
| api | `SCLCalcGeomLength` | `lstc-scripting-r11` | PDF 第 165 页，第 14459–14473 行 | 1 |
| api | `SCLMeasureGeomShellSolid` | `lstc-scripting-r11` | PDF 第 166 页，第 14505–14516 行 | 1 |
| api | `calc geom length` | `lstc-scripting-r11` | PDF 第 165 页，第 14459–14473 行 | 1 |
| api | `fringe_dc_to_model` | `lstc-scripting-r11` | PDF 第 178 页，第 14983–14994 行 | 1 |
| api | `cmd_result_get_value_count` | `lstc-scripting-r11` | PDF 第 179 页，第 15009–15024 行 | 2 |
| api | `get_data` | `lstc-scripting-r11` | PDF 第 180 页 | 未命中 |
| user_guide | `Layout` | `ansys-lspp-v271-2-1` | 第 1–7 行 | 1 |
| user_guide | `Toolbar Manager` | `ansys-lspp-v271-2-2` | 第 1–3 行 | 1 |
| user_guide | `File Import` | `ansys-lspp-v271-3-1` | 第 1–24 行 | 1 |
| user_guide | `Command Files` | `ansys-lspp-v271-10-2` | 第 1–12 行 | 1 |
| user_guide | `runc` | `ansys-lspp-v271-10-3` | 第 9–20 行 | 2 |
| command | `fringe` | `ansys-lspp-v271-10-4` | 第 109–111 行 | 2 |
| command | `runscript` | `src/ls_prepost_mcp/native/commands.py` | 第 57–62 行 | 2 |
| keyword | `*MAT_ELASTIC` | `keyword_docs:*MAT_ELASTIC` | 卡 0，RO 偏移 10，宽 10 | 1 |
| recipe | `shell_edge_topology` | `src/ls_prepost_mcp/native/recipes/shell_edge_topology/recipe.yaml` | 第 1–19 行 | 1 |
| known_issue | `SELECT-BLANK` | `docs/KNOWN_ISSUES.md` | KI-001，第 8–16 行 | 1 |

## 未命中的复核

`get_data` 在旧版测试中能找到第 180 页。此次重新检索时，前三条全部来自仓库示例。
保持类别为 `api` 并开启外部资料，先以原上限 3 重试，再只将上限调到 50。两次前三条与首轮逐字相同。
放宽上限后共得到 21 条，前六条都是源码示例，脚本手册第 180 页排第七，命中提取文本第 15065–15072 行。
这次追查没有改变初次未命中的记录。[追加请求](calls02-requests.json)和[返回摘要](calls02-results.json)单独存放。

## 复现边界

1. 在上述提交下，使用 [公开语料](../a10-boundary-sets/evidence.json)和上述八份同摘要资料重建仓库外部 SQLite 索引。脚本手册的 Rev.11 是文档修订号。本次不运行求解器。
   公开条目 68,385 个，受可见性控制的条目 219 个，其中脚本 API 193 个、命令 16 个、指南 10 个。
2. 将 `LSPP_KNOWLEDGE_INDEX` 指向该库。按[首轮请求](calls01-requests.json)的顺序分别调用两个接口。完整接口直接使用 `operation` 和 `arguments`，精简接口调用 `lspp_run_operation` 并设 `execution=direct`。
3. 对照[首轮返回摘要](calls01-results.json)。每个接口首轮 48 次调用，核对 67 条实际返回，追加 2 次调用核对 24 条返回。
   每条结果均核对来源、文档版本、证据等级和片段归属。所有结果均为 `reference_unverified` 且 `executable=false`，配方的原生验证标签来自既有记录。
4. 每个接口有 17 次默认可见性检查，均未暴露外置资料。错误的分类、上限 51、长 1001 字符及空白查询均被拒绝。
   虚构 API、不存在的字段和限定到错误类别的查询返回空列表。三个较长关键字名称分别检索，所有返回值都归属对应关键字。

只发布查询参数、来源定位、计数与摘要。外部原文、片段、数据库、用户路径和完整调用记录留在仓库外。
