# P01.4　离线测量首次模型摘要耗时

[计时脚本](model_scale_timing.py)只发起一次只读 `model_info`。每次启动一个新的 stdio MCP 服务，使用主机关键字引擎，不启动 LS-PrePost、求解器或其他工具调用。需要部件筛选和几何查询时使用[整模清单示例](model_inventory.py)。[公开阵列记录](../../docs/decisions/evidence/p01-scale/report.md)只供对照，[P01.4](../../docs/decisions/evidence/v05-criteria/report.md) 仍需指定私有语料的实测和独立评审。

## 准备和演练

在仓库根目录使用已装项目依赖和 `pydyna` 可选依赖的 Python。输入、配置、输出及日志均放在仓库外受控的本机目录，传入绝对路径。输入目录与输出目录分开，输出目录每次换新，文件系统需支持硬链接。若已设置 `LSPP_ALLOWED_ROOTS`，主文件须在允许范围内。不要在计时期间修改输入或并行跑其他基准。

在当前 PowerShell 会话中为下方变量指定本机路径。用 `P01_SAMPLE` 指定自建小模型的主文件，`P01_REHEARSAL_OUT` 指定尚不存在的输出目录。公开模型也只走演练入口。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
python -B -m examples.workflows.model_scale_timing --rehearsal "$env:P01_SAMPLE" --profile full --output "$env:P01_REHEARSAL_OUT"
```

若只需测试程序，可运行 `python -B -m pytest -q tests/test_model_scale_timing.py`。测试会自行生成小模型；阈值边界由独立数值用例覆盖。

## 获得授权后测量指定模型

请语料保管人独立核对本机输入、来源和已有摘要。仅在明确确认对应 `corpus:large_private` 后，按以下格式准备外部 UTF-8 JSON。将占位符改为实际值，按实际树增减条目。只接受这三个字段，键不能重复。

```json
{
  "corpus": "large_private",
  "model": "<主文件绝对路径>",
  "files": {
    "<主文件名>": "<主文件 SHA-256>",
    "<子目录/引用文件名>": "<该文件 SHA-256>"
  }
}
```

`files` 覆盖主文件和每层 INCLUDE，键相对主文件目录，用 `/` 分隔，值为原始文件字节的 64 位小写十六进制 SHA-256。在 Windows 本机用 `certutil.exe -hashfile "$file" SHA256` 逐一复查已确认的文件，输出也要保密。不得把演练结果改名或改填语料 ID。脚本只比对外部清单，无法证明提供者对语料来源的声明。

将 `P01_CONFIG` 指向已核实的配置，`P01_OUT` 指向新的输出目录，`P01_LOG` 指向单独的新本地日志文件。先确认三个变量均已设置，日志父目录已存在。以下命令选用 compact，测 full 时将配置名改为 `--profile full` 并更换输出和日志，串行执行。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
python -B -m examples.workflows.model_scale_timing --private-config "$env:P01_CONFIG" --profile compact --output "$env:P01_OUT" 2> "$env:P01_LOG"
$LASTEXITCODE
```

不要上传配置、输入、命令历史、日志、工作目录、收据或任何派生值。仅在本机向获授权的独立评审人展示本次完整记录。

## 本地复核

核对新目录中的 `timing.json`、运行时间、`run_id` 和代码版本。只有本轮正常返回且没有 `timing.partial` 的完整记录可供复核。中断后换新目录重跑，不复用旧记录。脚本不更新任务状态。

- `request` 保存实际工具和参数，full 直调 `model_info`，compact 通过 `lspp_run_operation` 直接执行。核对 `response` 中的 JobResult、主文件和引用树，比较 `binding`、`before` 与 `after`。仅支持主文件目录内的普通相对 INCLUDE；重复引用、硬链接重名、歧义和变换均拒绝。
- `elapsed_to_first_response_ns` 从工作流入口到首次摘要解包和结果校验完成，包含配置读取、预检和服务初始化。按此值判断是否 **≤ 60 秒**，不含 Python 启动和模块导入。单列 `setup_ns` 及与历史口径相同的 `model_info.seconds`（首个请求至解包）。`elapsed_through_checks_ns` 还含服务退出、复读和哈希复核。不要相加或用较短时间替换入口耗时。超过目标仍等待返回并保留完整计时。
- 单元总数取自 `response.data.elements`，须 **严格大于 300000**。关键字块数不等于单元数。服务退出后同一引擎重新解析文件并比对完整清单；要求各类单元有正整数 EID，同族内唯一，拒绝回退到行号的布局。核对 `reference_issues` 和原始引用诊断。首尾哈希无法排除中途改写后还原，同引擎复读也不能代替独立检查或网格质量验证。
- 退出码 0 表示演练完成（`rehearsal`）或私有记录待独立复核（`needs_independent_review`）。退出码 2 表示私有记录未达到规模或耗时条件（`outside_criteria`），或引用诊断待查（`check_diagnostics`）；命令行用法错误也可返回 2，此时没有本轮完整收据。运行失败或中断返回非零。任何退出码均不自动验收。
