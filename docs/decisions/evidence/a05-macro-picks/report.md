# 用模型里的实际选择结果运行宏

工程师要选取 Part 2 顶面某个位置的节点，再让已有宏处理它。这里让 `query_entities` 负责查找用户 ID，用 `macro_pick_jobs` 把查询作业传给宏。取值来自原模型，模型或所选实体变化时必须重新准备宏。

## 先预览，再执行

在完整依赖环境的项目根目录运行。[示例](../../../../examples/workflows/macro_pick.py)读取[四节点模型](../../../../examples/native/macro_pick/plate.k)和[节点选择条件](../../../../examples/native/macro_pick/node.json)。输出路径要在输入目录之外且尚不存在。预览无需 LS-PrePost。第二次调用会重新检查选择条件，在明确指定安装程序后执行一次无图形作业。

```powershell
$sample = 'examples/native/macro_pick'
$out = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
python -m examples.workflows.macro_pick "$sample/plate.k" "$sample/node.json" "$out/preview"
```

需要真实读回时，确认环境变量 `LSPP_EXECUTABLE` 指向已安装的 LS-PrePost 可执行文件，在同一个终端执行以下命令。

```powershell
python -m examples.workflows.macro_pick "$sample/plate.k" "$sample/node.json" "$out/native" --profile full --native-executable "$env:LSPP_EXECUTABLE"
```

选择条件取 Part 7 与指定球的交集。预期节点用户 ID 为 79。查看输出目录的 `summary.json`，其中有查询和准备作业、执行摘要、展开后的命令。执行版还会核对 LS-PrePost 读回的 `selection.txt` 与导出哈希。`picked.k` 包含完整模型，判断选中了哪个节点要看 `selection`。

## MCP 对话示例

> 在这个模型里，找出 Part 7 中距离 (1, 2, 3) 不超过 0.01 的节点。只有一个候选时，将它绑定到 pick.mac 的 pick_node 宏的 N1 参数，先给我看命令。确认后运行并核对 LS-PrePost 实际选中的用户 ID。

1. 用 `query_entities(path=..., source_kind="keyword", selector=...)` 查询同一份扁平关键字模型。选择器 JSON 见上文。只使用成功且结果恰为一个实体的作业，传递其 `job_id`。
2. 用 `prepare_native_program(language="macro", path=..., macro_name="pick_node", macro_pick_jobs={"N1": query_job_id}, outputs=[{"name":"picked.k","kind":"keyword"}])` 准备[多宏文件](../../../../examples/native/macro_pick/pick.mac)。检查 `data.rendered_source`、`data.macro_pick_binding` 和 `data.sha256`。
3. 用 `execute_native_program(prepared_job_id=..., expected_sha256=..., model=..., inspect_selection=True)` 执行已审阅的作业。核对 `data.selection.user_ids`、导出文件及显式检查。与当前模型不符的查询、错误模型、多个候选和类型不匹配不会自动改用字面值。
4. 对已经审阅的可信脚本，也可以直接用 `run_script(language="macro", code=..., macro_name=..., macro_pick_jobs=..., model=..., outputs=...)`。此时传入宏文本，省去单独的准备调用。结果保留 `prepared_job_id`、`transport`、展开的 cfile、原生日志和选择读回。使用 compact 时，通过 `lspp_run_operation` 调用同名操作。

每个拾取名只能使用一种输入。普通 `parameters` 仍可传字符串和有限数值，直接给出的 ID 不做存在性保证。选择绑定要求引用占据独立命令参数。节点对应 `(n)`，壳或实体单元对应 `(e)`，部件对应 `(p)`。带查询绑定时仅允许同一文件、同一版本的 keyword 批处理。执行前检查原文件与暂存字节，拒绝 GUI 会话、结果文件及 Include 装配。脚本拥有应用程序自身权限，运行前要核对脚本会执行的命令。

## 实测范围

[记录](evidence.json)对应干净提交 `83f1b0a5a351287f360899f5604ead6b2cd9ece5`。Windows 上串行验证 4.10.11、4.11、4.12、4.13，全部使用无图形批处理。每次执行都对照原始输入摘要、暂存模型、展开命令、选择文件、输出及运行状态。

| 输入 | 筛选条件 | 实际读回 | 覆盖 |
|---|---|---|---|
| 四节点壳板 | 节点 79、壳 103、Part 7 各绑定到不同宏块 | 节点 79、壳 103、Part 7 的壳 103 | 四版各 3 次 |
| [官方碰撞盒](https://lsdyna.synopsys.com/crashbox/) | Part 2 的 518 个节点，顶面 14 个，按球心 (116, 48, 272.483) 再筛选 | 节点 1538，同时属于部件 2 和 3 | 四版各 1 次，另在 4.13 直接执行 1 次 |
| [官方侵蚀接触](https://lsdyna.synopsys.com/contact-eroding-ii/) | Part 2 的 5,082 个节点，顶面 847 个，按球心 (23, 4.8, 0) 再筛选 | 节点 7668 | 四版各 1 次，另在 4.13 直接执行 1 次 |

两个公开模型的平面容差为 1e-6，球半径为 0.01，沿用原模型长度单位。仅指定顶面时分别返回 14 和 847 个候选，直接执行请求均被拒绝，未生成准备或执行作业。加入位置条件后用真实 stdio MCP 分别在 compact 和 full 复验。共 22 次原生正例和 2 次多选拒绝。模型需另行获取，原文与第三方文件不随仓库分发。

要复现公开算例，下载表中模型并解压，先核对输入哈希。以下命令从验证记录提取实际用过的选择条件。将 `$case` 改为 `contact-eroding-ii` 可复现第二例。环境变量 `MODEL_DIR` 指向该例解压后的模型目录。

```powershell
$case = 'crashbox'
$record = Get-Content docs/decisions/evidence/a05-macro-picks/evidence.json -Raw | ConvertFrom-Json
$ref = $record.models.$case
$model = Join-Path $env:MODEL_DIR $ref.file
if ((Get-FileHash -LiteralPath $model -Algorithm SHA256).Hash -ne $ref.sha256) { throw 'Model hash mismatch' }
$ref.selector | ConvertTo-Json -Depth 16 | Set-Content "$out/$case.json" -Encoding utf8
python -m examples.workflows.macro_pick $model "$out/$case.json" "$out/$case-preview"
```

A05 仍为 partial。这里将宏编译为 cfile 再执行，未验证原生 Macro/Exec、交互暂停、可见 GUI 会话、任意命令效果或五个教程宏。脚本不能在运行中依赖模型变化后仍沿用原选择。实际验证的是查询时的输入身份以及上述明确读回的结果。

[文件头兼容性记录](public-syntax.json)另外对照了 [Chalmers 附录第 72–73 页](https://odr.chalmers.se/server/api/core/bitstreams/46a1f0ea-3bfa-4e27-968c-8597b9af9e32/content#page=72)和 [4a 演示第 10 页](https://www.4a-engineering.at/downloads/references/ms_development/s3v1_Jilka.pdf#page=10)。旧实现拒绝首行，修订后保留文件头及行号，分别生成 78 条和 8 条原命令。两份转录只做离线语法验证，没有执行第三方脚本。
