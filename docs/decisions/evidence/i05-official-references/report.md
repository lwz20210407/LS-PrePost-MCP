# I05 / A10 官方资料外置导入

本轮用有效资料检查完整索引和 MCP 访问范围。索引器与检索器取自 `88b8351e372633ad33e4ac3a8464c06e8f127f2a` 的 284 个已提交源码及输入文件。新增导入脚本在外部独立运行。[来源及汇总](evidence.json) 不包含手册文本、外置索引、私有命中行或本机路径。

## 可用资料

原站 TLS 证书域名不匹配时，本轮使用互联网档案馆保存的原 LSTC 脚本手册，核对归档摘要及封面版本。脚本仅支持未加密的 Rev.11（2024-05-14）193 页 PDF，保留印刷页码。不同版本的安装能力须另外实测。[原始链接](https://ftp.lstc.com/anonymous/outgoing/lsprepost/SCLexamples/lsppscripting.pdf) [归档快照](https://web.archive.org/web/20260304012532id_/https://ftp.lstc.com/anonymous/outgoing/lsprepost/SCLexamples/lsppscripting.pdf)

用户指南使用 Ansys 在线帮助 v271（页脚 2027 R1）的公开 HTML 章节，避免旧版 PDF 的断词问题。支持 2.1、2.2、3.1、10.1 至 10.4。前六节按 `user_guide` 导入，10.4 按 `command` 导入，排除导航和网页脚本。当前只验证这七节的文字和表格，未覆盖插图或其余章节。网页组件会随站点更新，导入程序核对结构与版本，不提供发布者身份认证。请核对来源、版本及实际文件指纹。[用户指南目录](https://ansyshelp.ansys.com/public/Views/Secured/corp/v271/en/lsdyna_prepost/lsdyna_prepost.html) [命令行选项](https://ansyshelp.ansys.com/public/Views/Secured/corp/v271/en/lsdyna_prepost/lspp_ug_cmd_index_cmd_line.html)

## 从获准的本地副本复现

在项目根目录使用绑定本项目 `src` 和根目录的 Python 环境。导入 PDF 需 `pypdf`，HTML 需 `lxml`，可使用独立工具环境。本轮分别用 6.21.4 和 6.1.1。索引器 `--all-keywords` 需项目 `pydyna` 可选依赖，本轮为 `ansys-dyna-core 0.12.1`。关闭其他私有手册输入，勿指向课程资料或受限模型。下例以 PowerShell 环境变量 `LSPP_REFERENCE_INPUT` 和 `LSPP_REFERENCE_WORK` 指定两个项目外目录。

```powershell
$src = $env:LSPP_REFERENCE_INPUT
$work = $env:LSPP_REFERENCE_WORK
$pages = @(
    'lspp_ug_ui_layout', 'lspp_ug_ui_toolbar_mgr', 'lspp_ug_pd-file',
    'lspp_ug_cmd_index_command', 'lspp_ug_cmd_index_cmd_file',
    'lspp_ug_cmd_index_cmd_line', 'lspp_ug_cmd_index_basic_cmd'
)
$opts = foreach ($page in $pages) { '--guide-page'; Join-Path $src ($page + '.html') }
$refs = Join-Path $work 'references'
$index = Join-Path $work 'references.sqlite'
python -B tools/prepare_lspp_references.py --output $refs --scripting-pdf (Join-Path $src 'lsppscripting.pdf') @opts
if ($LASTEXITCODE) { throw 'Reference import failed' }
python -B tools/build_knowledge_index.py --output $index --external-sources (Join-Path $refs 'manifest.private.json') --all-keywords
if ($LASTEXITCODE) { throw 'Index build failed' }
$env:LSPP_KNOWLEDGE_INDEX = $index
```

可以只提供 PDF，或仅提供部分 HTML。导入器不联网，按来源 ID 检查重复，要求新目录，生成文本、指纹和清单。所有外部资料固定按私有处理。生成物只留在获准的本地目录，切勿提交或发布。外部查询使用 `search_docs`，显式提供 `include_private=true` 和 `category=api`、`user_guide` 或 `command`。`command_help` 仅查公开命令。命令类结果沿用产品的现有来源实例分级，不证明已执行。

## 验证范围

首建和导入器复建的八份输入转换结果、索引及构建报告逐字节相同。68,548 条记录中，公开资料包括 66,900 条去重字段和 38 条无字段关键字记录。另有 193 个 API 页块、10 个指南块和 16 个命令块为外置私有来源。逐块检查文本位置、摘要、许可、版本和本地引用。未使用受限课程或私人模型。

`full` 与 `compact` 分别通过真实 MCP stdio 进行 37 次调用。每种模式的 20 个定向功能探针中目标来源均在前三，17 个在第一位。另有 16 次默认隐藏检查及一次显式私有零命中诊断，两种模式的引用、排序和等级一致。探针依据已知文档及接口设计，在查询前固定，仅验证接入。未调整排序、重放或更改项目冻结题集，不计入独立质量评测。未运行原生软件。

`tests/test_prepare_lspp_references.py` 使用合成内容验证外置路径、版本、页码、可见性和重复输入处理。Python 3.12 带文档依赖时 12 项通过。默认 3.11 环境 7 项通过，5 项因缺少可选 HTML 解析器跳过。I05/A10 仍为 partial。
