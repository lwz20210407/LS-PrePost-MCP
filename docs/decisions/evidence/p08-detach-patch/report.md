# P08.4 按壳单元编号分离共享节点

工程师准备把单个壳单元从相邻面片中分离时，需要保留原网格和节点坐标，只让选中的单元改用独立的节点。边角处有些节点本来就没有邻接单元。这些节点应保留原编号。

[工作流](../../../../examples/workflows/detach_patch.py)复用[私有桌面实录](../p08-detach-gui/report.md)的七行命令，通过 MCP `run_recipe` 显式加载[外部配方](../../../../examples/native/detach_patch/recipe.yaml)。命令由 LS-PrePost 执行。[检查程序](../../../../examples/workflows/detach_checks.py)在执行前列出每个共享节点的新编号，在导出后核对整个网格。

## 预览分离位置

在安装了项目及 `pydyna` 可选依赖的环境中，从仓库根目录执行。先用[自建面板](../../../../examples/native/detach_patch/panel.k)检查分离计划。

```powershell
$panel = "examples/native/detach_patch/panel.k"
python -m examples.workflows.detach_patch $panel --shell-id 3001
```

面板含 20 个四节点壳，沿两条边分别划分 5 和 4 个单元。30 个节点使用间隔为 2 的编号，最大编号为 2059。选择角上的 3001 号壳时，计划将 2003、2013、2015 依次复制到 2060、2061、2062。2001 只属于这个壳，保持原编号。预计自由边数从 18 增加到 22。预览不启动原生程序，也不创建输出目录。

用 `--first-node` 可以另选一段连续编号。起号必须大于已有的最大节点号，整段编号不得超出八位整数范围。省略时自动从最大编号加一开始。运行前可以检查返回的 `mapping`、`connectivity` 和 `program`。

## 执行并核对新模型

指定 Windows 上文件版本为 `4.13.0.1` 的 LS-PrePost 和独立准备好的 `lsppconf` 副本。配置中需有一条 `tempfile_path`。等待其他原生作业自然结束后执行。输出目录应位于已存在的本地目录中，使用简单英文路径，每次使用新目录。下面的命令使用 compact 模式，省略 `--profile` 时使用 full。

```powershell
$destination = Join-Path $env:TEMP ("detach-" + [guid]::NewGuid().ToString("N"))
python -m examples.workflows.detach_patch $panel --shell-id 3003 --first-node 7100 --execute --profile compact --destination $destination --executable "$env:LSPP_ENGINE_EXECUTABLE" --config "$env:LSPP_CONFIG_SOURCE"
```

工作流为本次作业建立新的 MCP 服务、模型副本、临时路径和配置副本。它会对照准备与执行两个作业的记录，检查[完整命令](../../../../examples/native/detach_patch/template.cfile)、原生回显、引擎退出、DataCenter 数量和导出的关键字。只有核对通过才在指定目录顶层写出 `detached.k` 和 `verified.json`。若失败，保留工作目录供排查。作业目录中的中间文件未经上述全部校验，不宜直接用于后续分析。

## 实际读回

| 位置 | MCP 模式 | 壳编号 | 新节点 | 分离后连接 | 自由边 | 核对后的关键字 |
|---|---|---:|---|---|---:|---|
| 内部 | full | 3008 | 2060 至 2063 | 2060、2061、2063、2062 | 26 | [内部](inner.k) |
| 边上 | compact | 3003 | 7100 至 7103 | 7100、7101、7103、7102 | 24 | [边上](side.k) |
| 角上 | full | 3001 | 2060 至 2062 | 2001、2060、2062、2061 | 22 | [角上](corner.k) |

三份关键字均从 `*KEYWORD` 起保留原生导出内容。三个作业逐一核对原有 30 个节点的坐标、每个新旧节点的对应关系、其余 19 个壳的连接、部件、截面及材料。执行机器使用独立桌面的进程保护驱动，三次均为 4.13 的无图形 `c` 模式，退出码为 0，配置与原始输入未变。

实测使用提交 `c8bf3998b8ae968bae8eeb64727ed2dea5487edd` 的 MCP 服务和单独封存的外部工作流。[核查记录](evidence.json)分别列出实测文件和后续检查程序的摘要。实测后新增了卡片多余列、材料保留槽及准备作业绑定的检查，三份原始记录均通过离线复核。命令、YAML 和自建面板保持原样。

## 适用范围

该工作流面向单文件、标准格式、ASCII 的普通四节点壳网格，要求各有一张节点表和壳单元表，一个部件、一个 ELFORM 2 壳截面和一张弹性材料卡。四个厚度值、密度、弹性模量和泊松比需显式提供。选择一个至少共享一条边的壳。存在未引用节点、重复角点、节点约束、外部引用、集合、载荷、混合网格或额外卡片时停止。导出精度造成的坐标或材料变化也会阻止发布。

这份配方保留 `user_definition_unverified` 身份，原有 `mesh:detach_shells` 主机编辑候选保持不变。多壳、其他版本、`runc` 和求解器未在本次试验中验证。可以单独执行[离线测试](../../../../tests/test_detach_patch.py)。

```powershell
python -m pytest -q -m "not native" tests/test_detach_patch.py tests/test_detach_shell_recipe.py
```
