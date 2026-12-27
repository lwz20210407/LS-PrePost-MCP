<a id="top"></a>

<div align="center">

# LS-PrePost-MCP · LS-DYNA 前后处理自动化

### Model Inspection · Result Extraction · Native LS-PrePost Automation

**用自然语言检查 K 文件、提取场量和时程，让 LS-PrePost 出图，再用原始数据核对。**

*Connect an AI assistant to local LS-DYNA models, simulation results and LS-PrePost.*

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
![Native](https://img.shields.io/badge/LS--PrePost-Windows-24589C)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

**[🚀 跑通第一个模型](#start)　·　[🤖 接入 AI 助手](#mcp)　·　[📈 复现弹丸穿板算例](#impact)　·　[🧰 工具与参数](docs/TOOLS.md)**

</div>

LS-PrePost-MCP 是一个在本机运行的 [MCP](https://modelcontextprotocol.io/) 服务。AI 助手可以直接读取 LS-DYNA 模型和计算结果，也可以调用本机的 LS-PrePost 执行原生命令。以下面这组弹丸穿板结果为例。

> **弹丸穿板后，最后一帧仍存活的实体单元中，哪个单元的 von Mises 应力最大？它什么时候达到这个值？**

<p align="center">
  <a href="docs/images/impact-fringe.png"><img src="docs/images/impact-fringe.png" width="100%" alt="LS-PrePost 4.14 输出的弹丸穿板第 16 态实体等效应力云图，最大值位于单元 1722"></a>
  <br>
  <sub>图 1　Ansys Projectile Penetrating Plate · LS-PrePost 4.14 原生云图。点击查看完整标题、十段色带和极值编号。</sub>
</p>

**末态的最高应力出现在单元 1722。** 把这个单元的 16 个状态连成一条曲线，可以看到它在第 15 态就达到了峰值，第 16 态保持不变。

<p align="center">
  <a href="docs/images/impact-history.svg"><img src="docs/images/impact-history.svg" width="94%" alt="用户单元 1722 的 16 个等效应力样本，最后两个状态同为最大值"></a>
  <br>
  <sub>图 2　固定单元 1722，按 d3plot 原始状态顺序绘制。时间和应力均保留模型数值，未指定物理单位。</sub>
</p>

程序用原始应力的六个分量复算了单元 1722 的全部 16 个状态，和时程读取结果的最大绝对差约为 `1.73 × 10⁻¹⁸`。[图表复核记录](docs/decisions/evidence/q05-impact-history/report.md) · [16 个状态的 CSV 数据](docs/decisions/evidence/q05-impact-history/impact-history.csv)

本项目供 LS-DYNA 前后处理使用，不提交求解作业。当前包版本为 `0.4.0`，`v0.5` 仍在开发。请以这份 README 所在提交的脚本和[兼容范围](#versions)为准。

<table align="center">
  <tr>
    <td align="center"><a href="#start">🚀 第一个模型</a></td>
    <td align="center"><a href="#mcp">🤖 MCP 配置</a></td>
    <td align="center"><a href="#impact">🎯 弹丸穿板复现</a></td>
  </tr>
  <tr>
    <td align="center"><a href="#model">🧩 前处理与重开</a></td>
    <td align="center"><a href="#results">📊 场量、曲线与云图</a></td>
    <td align="center"><a href="#automation">⚙️ 宏、配方与批处理</a></td>
  </tr>
  <tr>
    <td align="center"><a href="#versions">🖥️ 版本选择</a></td>
    <td align="center"><a href="#faq">💡 常见问题</a></td>
    <td align="center"><a href="#docs">📚 文档与进度</a></td>
  </tr>
</table>

<a id="start"></a>

## 🚀 从两块相邻的壳板开始

先用仓库里的 [panels.k](examples/native/part_sets/panels.k) 查看部件和节点集。**第一步不需要安装 LS-PrePost，也不需要外部模型或 AI 客户端。**

<p align="center">
  <img src="docs/images/panel-sets.svg" width="92%" alt="两块相邻壳板分别属于部件 7 和 9。节点集 31 与 35 共享节点 23 和 37">
  <br>
  <sub>图 3　按 panels.k 原始坐标绘制的俯视示意图。两个壳共用一条边，部件和节点集分别编号。</sub>
</p>

### ① 安装主机环境

准备 Git、[uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Python 3.11 或更高版本。以下命令按 Windows 上的 PowerShell 7.3 或更新版本编写。在同一个终端依次执行。

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

如果正在查看开发分支或特定提交，克隆后先切换到相应版本，再执行 `uv sync`。`results` 安装 LASSO 结果读取器，`pydyna` 提供关键字相关能力。只运行下面的模型清点时，`uv sync --locked` 即可。后文的 `--no-sync` 使用已准备好的环境。

### ② 清点模型

```powershell
$env:LSPP_WORKSPACE = Join-Path $env:TEMP ('lspp-' + [guid]::NewGuid().ToString('N'))
New-Item -Path $env:LSPP_WORKSPACE -ItemType Directory -ErrorAction Stop | Out-Null
$env:LSPP_ALLOWED_ROOTS = (Resolve-Path ./examples).Path
$model = (Resolve-Path ./examples/native/part_sets/panels.k).Path
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

应得到 `succeeded` 和 `keyword-engine`。两个壳单元分别属于部件 **7（Left）** 和 **9（Right）**，共用截面 1 和材料 1。节点集 31、35 各有 4 个成员。文件里还有编号同为 31 的壳集和部件集，查询时要同时说明集合类型。

### ③ 用 LS-PrePost 复核公共节点数

如已安装并完成 LS-PrePost 首次启动，先把下面的路径改成本机可执行文件。用 `probe_scl` 读取节点数，再用 SCL 配方查询两个节点集。还没有安装时，可先试用下一节的 MCP 模型清点。

```powershell
$env:LSPP_EXECUTABLE = 'C:\path\to\lsprepost4.13.exe'
uv run --no-sync lspp probe_scl --json $request

$overlap = @{
    recipe = 'node_set_overlap'
    model = $model
    parameters = @{ first_id = 31; second_id = 35 }
} | ConvertTo-Json -Depth 4 -Compress
$run = uv run --no-sync lspp run_recipe --json $overlap | ConvertFrom-Json
$run.status
$run.artifacts | Format-Table path, verification
```

核对 `overlap.csv` 中的 `common_count=2` 与 `union_count=6`。从原始 K 文件可直接读出两个公共节点是 **23、37**。配方输出的是数量，逐个节点编号的对照方法见[节点集与部件集示例](docs/decisions/evidence/a08-part-sets/report.md)。

<a id="mcp"></a>

## 🤖 接入 AI 助手

在支持 MCP 的客户端添加本地 **stdio** 服务。下例使用常见的 `mcpServers` 配置格式。将仓库位置、工作目录、输入根目录和可执行文件替换为本机路径。客户端进程需要能找到 `uv`。

```json
{
  "mcpServers": {
    "ls-prepost": {
      "command": "uv",
      "args": ["--directory", "D:/work/LS-PrePost-MCP", "run", "--no-sync", "ls-prepost-mcp"],
      "env": {
        "LSPP_WORKSPACE": "D:/lspp-jobs",
        "LSPP_ALLOWED_ROOTS": "D:/work/LS-PrePost-MCP/examples;D:/models;D:/results",
        "LSPP_EXECUTABLE": "C:/path/to/lsprepost4.13.exe",
        "LSPP_TOOL_PROFILE": "compact"
      }
    }
  }
}
```

只读 K 文件时可省略 `LSPP_EXECUTABLE`。服务按 `LSPP_WORKSPACE` 解析相对输入路径，绝对路径须位于工作目录或允许的输入根目录内。Windows 用分号分隔多个根目录。Shell 里临时设置的变量未必会传给单独启动的客户端。

**连接后可以直接提出第一个问题。**

> 请用 model_info 查看 D:/work/LS-PrePost-MCP/examples/native/part_sets/panels.k。列出每个 Part 的编号、名称、材料号和截面号，再按集合类型列出成员数量。不要修改文件。

- `compact` 只注册 `lspp_find_operations`、`lspp_describe_operation`、`lspp_run_operation` 三个工具，依次查询操作、获取参数、执行请求。
- `full` 是默认模式，直接注册 `model_info`、`run_recipe`、`render_fringe` 等工具。两种模式使用同一套实现。
- 支持 Agent Skills 的客户端还可安装 [ls-prepost](skills/ls-prepost/SKILL.md)。客户端配置和可选后端见[安装指南](docs/INSTALL.md)。

<details>
<summary>查看 compact 模式下这次模型清点的实际参数</summary>

将以下对象传给 `lspp_run_operation`。`full` 模式直接向 `model_info` 传入 `arguments` 内的对象。

```json
{
  "operation": "model_info",
  "execution": "direct",
  "arguments": {
    "model": "D:/work/LS-PrePost-MCP/examples/native/part_sets/panels.k"
  }
}
```

</details>

[↑ 回到顶部](#top)

<a id="impact"></a>

## 🎯 复现首页算例 · 弹丸穿板

使用 Ansys 公开的 [Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)。同一目录下需保留主文件 `d3plot` 和续文件 `d3plot01` 至 `d3plot16`，共 **17 个文件、16 个状态**。工具只接收主文件路径。

| 要回答的问题 | 固定的量 | 比较的范围 | 核对结果 |
| --- | --- | --- | --- |
| 末态哪里应力最大？ | 第 16 态 | 5,664 个实体中排除已删除的 614 个，比较其余 5,050 个 | 用户单元 **1722**，von Mises 应力约 **0.01781219** |
| 该单元何时达到最大值？ | 单元 1722 | 16 个原始状态，逐态核对存活标记 | 第 15 态首次达到最大值，模型时刻约 **69.977625**，第 16 态同值 |

请求时刻为 `70.02`，最近的实存时刻是 `70.02789652944806`，对应第 16 态。两图都使用 `as_stored`。模型时间和应力的单位要由原模型说明确定，无法据此标成 ms 或 MPa。

<details>
<summary>从固定版本下载这 17 个公开结果文件</summary>

在上面的 PowerShell 终端内运行。下载位置是工作目录内的新文件夹。也可自行准备完整结果目录，将 `$source` 设为主文件绝对路径。

```powershell
$base = 'https://raw.githubusercontent.com/ansys/example-data/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile'
$folder = Join-Path $env:LSPP_WORKSPACE 'd3plot_projectile'
New-Item -Path $folder -ItemType Directory -ErrorAction Stop | Out-Null
$files = @('d3plot') + (1..16 | ForEach-Object { 'd3plot{0:D2}' -f $_ })
foreach ($file in $files) {
    Invoke-WebRequest -Uri "$base/$file" -OutFile (Join-Path $folder $file) -ErrorAction Stop
}
$source = Join-Path $folder 'd3plot'
Get-FileHash $source -Algorithm SHA256
```

将主文件 SHA-256 与[算例清单](docs/decisions/evidence/q02-fringe-display/titles.json)中 `sources.projectile.d3plot_sha256` 对照。[复现脚本](examples/workflows/impact_history.py)会再检查整组文件名和摘要，只接受这一版公开数据。

</details>

### 用文件读取器复算单元时程

在仓库根目录运行[单元时程示例](examples/workflows/impact_history.py)。输出位置须是结果文件夹以外的新目录。此命令读取应力分量，复核等效应力，生成 CSV 和 SVG，不启动 LS-PrePost。

```powershell
$history = Join-Path $env:LSPP_WORKSPACE 'impact-history'
uv run --no-sync python -m examples.workflows.impact_history --source "$source" --output "$history" --profile compact
```

输出目录包含 `impact-history.csv`、`impact-history.svg` 和 `summary.json`。可在摘要中查看 `element_id`、`peak_states`、`peak_times` 以及原始六分量重算的最大绝对误差 `max_abs_history_error`。

需要在自己的客户端获取同一条曲线时，调用 `extract_history` 并指定 `domain="solid"`、`quantity="von_mises"`、`entity_ids=[1722]`。`units` 和 `time_units` 都设为 `as_stored`。

### 用 4.14 生成并核对原生云图

要同时复现首页两张图，使用已初始化的 Windows 4.14 安装，再给一个新的输出目录。读取器会照常生成时程，LS-PrePost 额外输出 `impact-fringe.png`。

```powershell
$lspp414 = 'C:\path\to\lsprepost4.14.exe'
$images = Join-Path $env:LSPP_WORKSPACE 'impact-images'
uv run --no-sync python -m examples.workflows.impact_history --source "$source" --output "$images" --profile compact --native-executable "$lspp414"
```

<details>
<summary>在自己的 MCP 客户端中直接请求同一张云图</summary>

将客户端的 `LSPP_EXECUTABLE` 指向该安装。调用 `render_fringe`，将 `path` 换成实际文件路径。下例与图 1 一样使用等轴测视图。

```json
{
  "path": "D:/results/d3plot_projectile/d3plot",
  "family": "solid",
  "quantity": "von_mises",
  "time": 70.02,
  "view": "isometric",
  "zoom": 0.55,
  "averaging": "none",
  "units": "as_stored",
  "time_units": "as_stored",
  "render_mode": "private_desktop"
}
```

`compact` 模式把这组参数放进 `lspp_run_operation` 的 `arguments`，设置 `operation="render_fringe"` 和 `execution="direct"`。核对 `data.state`、`data.time`、`data.alive`、`data.deleted`、`data.extrema`，并确认 `status=succeeded` 且 PNG 产物为 `verified`。

</details>

程序按用户单元编号比较原生场值和文件读取结果，再核对图上的标题、时间、极值编号与色标刻度。原始数据不全时不推断缺失的用户部件号。这个案例只能据此描述全模型峰值，不能直接断定峰值属于弹丸或靶板。

[原生云图参数](docs/decisions/evidence/q02-render-fringe/guide.md) · [同一工况的 4.14 右视图核验](docs/decisions/evidence/q02-window-fringe/report.md) · [改看最大应力三轴度单元的时程](docs/decisions/evidence/i04-public-matrix/report.md)

<a id="model"></a>

## 🧩 前处理 · 装配后另存，重开后还在原位吗？

查模型结构用 `model_info`，查引用和网格问题用 `check_model`。修改前先按[工具参数](docs/TOOLS.md)确认 `edit_keywords`、`create_entities` 或 `mesh_ops` 支持目标卡片和模型组织方式。多文件装配能保存重开，不代表其中所有关键字都能保真编辑。

[主文件 main.k](examples/native/include_transform/main.k) 用两条 `*INCLUDE_TRANSFORM` 引用同一份 [plate.k](examples/native/include_transform/plate.k)。第一块板平移，第二块板绕 Z 轴旋转 90°。只看节点和单元总数，很难发现方向或位置偏差。

> 请另存这个装配，在新的 LS-PrePost 进程中重开副本。检查两个实例的部件号、节点坐标和单元连接，保留共享引用，列出所有差异。

用 `save_model` 执行。保留两个文件的相对位置，将 `model` 换成主文件绝对路径。

```json
{
  "model": "D:/work/LS-PrePost-MCP/examples/native/include_transform/main.k",
  "expected_counts": {"nodes": 8, "elements": 2},
  "expected_part_ids": [301, 601]
}
```

| 对照点 | 平移实例 | 旋转实例 |
| --- | --- | --- |
| 原节点 1 | 101 → (10, −2, 3) | 201 → (0, 0, 0) |
| 原节点 2 | 102 → (11, −2, 3) | 202 → (0, 1, 0) |

查看 `checks` 中的 `native_transform_geometry` 和 `data.differences`。正确的副本仍有两处引用、一个共享文件。优先打开 `data.main` 指向的输出主文件，保留原输入。此例覆盖指定的变换与编号偏移。缺失引用、循环引用、名称含未解析参数或搜索路径存在歧义时，先解决引用问题。

[双实例板复现](docs/decisions/evidence/i04-transform-batch/report.md) · [4.14 重开结果](docs/decisions/evidence/i04-414-include/report.md) · [公开装配 026 的同号壳与实体](docs/decisions/evidence/p11-assembly-026/report.md)

<a id="results"></a>

## 📊 后处理 · 先确定取数范围，再看曲线和云图

| 常见问题 | 输入与操作 | 需要核对的内容 |
| --- | --- | --- |
| 结果有多少状态，哪些量可读？ | `d3plot` → `result_info` | 实际时间轴、单元类型、存活标志和缺失项。[结果概览](docs/decisions/evidence/q01-validity/report.md) |
| 壳内外表面应力分别存在哪一层？ | `d3plot` → `extract_field`、`render_fringe` | 原生壳层与数据存储点分开指定，必要时按六个应力分量判别。[分层核对](docs/decisions/evidence/q02-auto-point/report.md) |
| 接触界面的峰值力和冲量是多少？ | `binout`、`rcforc`、`secforc` → `extract_database` | 保留接触侧，合力按同一时刻的三分量计算，冲量按有符号分量积分。[曲线与交互报告](docs/decisions/evidence/q06-force-history/report.md) |
| 哪些部件吸收了能量？ | `GLSTAT` 与可选 `MATSUM` → `check_energy` | 检查能量项、部件范围及缺失数据，再解释平衡误差。[能量报告](docs/decisions/evidence/q12-validity/report.md) |

**同一张壳云图，为什么最值没变，颜色却不同？** 原始单元值与显示平均是两个问题。对支持的四节点壳片，可以比较 `none`、`minmax` 和 `nodal`，再用变形后的网格位置核对内部色带。遇到多个存储点给出相同值时，单凭图例无法确定取了哪一层。[查看显示平均与几何对照](docs/decisions/evidence/q02-window-fringe/report.md)

[↑ 回到顶部](#top)

<a id="automation"></a>

## ⚙️ 从一次操作到一批算例

### 先看命令，再决定是否执行

沿用前面的双壳板模型。[panel.mac](examples/native/part_sets/panel.mac) 含两个宏块，下例预览第二块 `Inspect`。输出位置使用新目录，预览阶段不会打开原生窗口。

```powershell
$preview = Join-Path $env:LSPP_WORKSPACE 'panel-preview'
uv run --no-sync python -m examples.workflows.macro_panel --model ./examples/native/part_sets/panels.k --macro ./examples/native/part_sets/panel.mac --name Inspect --output "$preview"
```

节点 11 到 37 的坐标差是 (1, 1, 0)，距离为 √2。在 4.13 的[原生 Macro 面板测试](docs/decisions/evidence/a05-panel/report.md)中，程序按名称选中指定宏块，执行后读到距离 1.41421，并从另存文件逐点核对网格。通过 `run_script` 绑定宏参数后回放命令文件是另一种执行方式。涉及拾取时，可先按坐标和部件[查找唯一节点并绑定到宏参数](docs/decisions/evidence/a05-macro-picks/report.md)。

| 现有材料 | 建议入口 | 可得到的结果 |
| --- | --- | --- |
| 一段 cfile、SCL 或应用内 Python | `prepare_native_program` → `execute_native_program` | 查看参数、依赖和预期输出，按准备结果执行 |
| 一段已录制的测距命令 | [`record_to_recipe`](docs/decisions/evidence/a07-panel-recording/report.md) | 原始命令、参数化模板、YAML 和逐行记录。生成后还需核对与试跑 |
| 要重复使用的操作 | [`find_recipe` → `run_recipe`](docs/decisions/evidence/a08-part-sets/report.md) | 先查参数和已验证的运行方式，再给模型、实体编号及输出要求 |
| 多组测距参数 | `run_sweep` 或[批量测距示例](docs/decisions/evidence/a09-recipe-sweep/report.md) | 为每组起点和终点记录距离或失败原因，按记录恢复 |

<details>
<summary>试一下批量测距，用主机读取器核对一条边和一条对角线</summary>

继续使用第一步的 `$model`。`run_sweep` 当前接受同一份独立 K 文件的 1 至 50 组节点对。本例使用 `keyword` 后端，不运行原生程序。

```powershell
$batch = @{
    model = $model
    backend = 'keyword'
    cases = @(
        @{ id = 'edge'; parameters = @{ start_id = 11; end_id = 23 } },
        @{ id = 'diagonal'; parameters = @{ start_id = 11; end_id = 37 } }
    )
} | ConvertTo-Json -Depth 6 -Compress
$study = uv run --no-sync lspp run_sweep --json $batch | ConvertFrom-Json
Import-Csv (Join-Path $study.data.directory 'summary.csv') | Format-Table id, start_id, end_id, distance
```

应得到 `edge = 1` 和 `diagonal ≈ 1.41421356`。同目录还有 `distance.svg`。

</details>

### 厚度和密度同时变化，怎样检查生成的模型？

[壳厚与密度示例](examples/workflows/shell_design_sweep.py)从零件号追踪截面和材料，按 [CSV 参数表](docs/decisions/evidence/a09-shell-design/matrix50.csv)逐行生成模型副本，用厚度与密度的乘积比较名义面密度。

<p align="center">
  <a href="docs/decisions/evidence/a09-shell-design/report.md"><img src="docs/decisions/evidence/a09-shell-design/matrix50.svg" width="94%" alt="Beam 模型名义面密度比较。50 组输入中有三处缺口，对应被拒绝的参数"></a>
  <br>
  <sub>图 4　Beam 示例中的三个缺口分别对应零厚度、负密度和写入时会被舍入的厚度。图中比较的是输入参数，未运行求解器。</sub>
</p>

[模型限制与恢复方法](docs/decisions/evidence/a09-shell-design/report.md) · [按工程问题查找工作流](examples/workflows/engineering_request.md)

<a id="versions"></a>

## 🖥️ 选择本机 LS-PrePost 版本

下面列出 Windows 上已实际运行的代表性操作。选择版本时，同时核对安装构建、执行方式、数据类型和目标操作。只用 `model_info` 或 LASSO 直接读文件时，无需选择原生版本。

| 版本 | 可以从这些案例开始 | 需要留意 |
| --- | --- | --- |
| **4.10** | [装配保存与重开](docs/decisions/evidence/i04-transform-batch/report.md)、[基础配方](docs/decisions/evidence/a08-base-recheck/report.md) | 旧版内嵌 Python 的部分向量读取受限，先核实解释器与读取后端 |
| **4.11** | [无图形批处理与原生出图](docs/decisions/evidence/q02-render-fringe/report.md) | 当前仅开放无图形批处理，不开启图形会话 |
| **4.12** | [壳应力与显示平均](docs/decisions/evidence/q02-render-fringe/report.md)、[节点集配方](docs/decisions/evidence/a08-part-sets/report.md) | 核对具体配方的 `c`、`runc` 和视图参数 |
| **4.13** | [原生面板宏](docs/decisions/evidence/a05-panel/report.md)、[会话录制](docs/decisions/evidence/a07-panel-recording/report.md)、批处理 | 主要验证环境。原生面板依赖具体界面控件和 Windows 桌面 |
| **4.14** | [多文件重开](docs/decisions/evidence/i04-414-include/report.md)、[独立桌面云图](docs/decisions/evidence/q02-window-fringe/report.md) | 4.14.0.1 的纯无图形云图可能缺图例。已核对的实体和壳应力图需显式指定 `private_desktop` |

设置 `LSPP_EXECUTABLE` 选择默认程序。多版本并存时可用 `LSPP_EXECUTABLES` 登记多个路径，用 `list_installations` 检查配置，再用 `run_on_version` 在指定版本上执行支持的操作。[多版本配置](docs/INSTALL.md) · [历史版本与兼容范围](docs/COMPATIBILITY.md)

<a id="faq"></a>

## 💡 常见问题

<details>
<summary><b>能只用命令行吗？能先看方案而不打开模型吗？</b></summary>

可以。`uv run --no-sync lspp capabilities` 查看当前能力。在仓库根目录执行下面的命令可通过本地 MCP 查询方案，不运行求解或打开模型。

```powershell
uv run --no-sync python -m examples.workflows.engineering_request "提取接触力时程并计算峰值和冲量"
```

此例返回 `contact_force_history` 方案和所需输入。接触 ID、模型、单位和输出位置需另行给出。[查看后续操作](examples/workflows/engineering_request.md)

查调用方案可用 `search_workflows`。查命令、脚本 API 或关键字字段时使用 `search_docs`，并核对返回的出处与适用版本。外置手册需要自行取得使用许可并在本地建库。

</details>

<details>
<summary><b>为什么能打开 K 文件，却不能运行应用内 Python？</b></summary>

主机 Python 与 LS-PrePost 内嵌解释器分开管理。`model_info` 直接读取关键字文本，`probe_scl` 走原生 SCL，`uv run --no-sync lspp probe_environment` 会启动独立原生实例并检查应用内 Python。可按这三步定位失败位置。多版本共存时检查 `LSPP_CONFIG_SOURCE` 是否仍指向另一版本的配置副本。若工作目录含中文，可先换用本地短英文目录复查原生路径解析。[环境与路径说明](docs/INSTALL.md)

</details>

<details>
<summary><b>4.14 进程正常退出，为什么没有合格的 PNG？</b></summary>

退出码只能说明进程如何结束。图例缺失、标题或极值编号无法识别、壳层位置存在歧义时，工具会保留诊断并拒绝交付。4.14 的 `private_desktop` 会在独立 Windows 桌面运行图形进程，不切换到用户屏幕。当前验证限指定的 1657 × 767 原生布局及已核验的变量。[无图形反例](docs/decisions/evidence/q02-414-diagnostics/report.md) · [可用参数](docs/decisions/evidence/q02-render-fringe/guide.md)

</details>

<details>
<summary><b>如何判断某次调用的结果能否使用？</b></summary>

先看 `status`、`backend` 和 `scope`，再查 `checks`、`warnings` 和 `artifacts`。`partial` 表示有未覆盖项，例如缺少可信部件号时，只能在已确认的全模型范围内讨论峰值。遇到 `failed` 时按作业编号查日志。不要将诊断文件当成交付结果，也不要把删除单元或缺失量填成零。

</details>

<details>
<summary><b>程序会修改原文件或执行任意脚本吗？</b></summary>

模型编辑工具把输出写到作业目录，并保留输入。会话操作会改变当前会话状态。原生脚本具有运行账户的权限，文件范围检查无法隔离 Python 或 SCL 的副作用。只执行可信代码，并先审阅依赖、路径和输出。AI 客户端及其模型服务如何处理工具返回的数据，取决于各自的配置。

</details>

<a id="docs"></a>

## 📚 文档与进度

| 想查的内容 | 入口 |
| --- | --- |
| 环境、版本、故障处理 | [安装](docs/INSTALL.md) · [兼容性](docs/COMPATIBILITY.md) · [已知问题](docs/KNOWN_ISSUES.md) |
| 实际调用、模板与工作流 | [工具与参数](docs/TOOLS.md) · [工作流示例](examples/workflows/) · [内置配方](src/ls_prepost_mcp/native/recipes/) · [Agent Skill](skills/ls-prepost/SKILL.md) |
| 实现原理、测试与贡献 | [架构](docs/ARCHITECTURE.md) · [开发指南](docs/DEVELOPMENT.md) · [验证记录](docs/decisions/evidence/) |
| 规划与验收 | [任务目录](docs/TASKS.md) · [路线图](docs/ROADMAP.md) · [变更记录](CHANGELOG.md) · [待评估需求](backlog.md) |

在仓库根目录运行主机测试。原生测试的安装与样本要求见[开发指南](docs/DEVELOPMENT.md)。

```powershell
uv sync --locked --extra dev --extra results --extra pydyna
uv run --no-sync python -m pytest -q -m 'not native'
```

<details>
<summary><b>展开查看各项功能的验收状态</b></summary>

下表对应完整任务的验收范围。某个示例通过时，仍需按该示例所用的模型、版本和入口判断能否复用。

<!-- tasks:begin -->
| 类别 | 任务 | 当前状态 | 目标版本 |
|---|---|---|---|
| 前处理 | P01 模型检视 | 部分实现 | v0.5 |
| 前处理 | P02 关键字卡片读改增删（Include 保真） | 部分实现 | v0.5 |
| 前处理 | P03 材料 / 截面 / Part 创建与关联 | 部分实现 | v0.5 |
| 前处理 | P04 集合创建 | 部分实现 | v0.5 |
| 前处理 | P05 边界条件与载荷 | 部分实现 | v0.5 |
| 前处理 | P06 接触定义与初始穿透检查 | 部分实现 | v0.5 |
| 前处理 | P07 规则网格生成 | 部分实现 | v0.6 |
| 前处理 | P08 网格编辑 | 部分实现 | v0.5 |
| 前处理 | P09 模型检查 | 部分实现 | v0.5 |
| 前处理 | P10 控制与输出卡 | 部分实现 | v0.5 |
| 前处理 | P11 保存并原生重开验证 | 部分实现 | v0.5 |
| 前处理 | P12 运动副与刚体连接 | 部分实现 | v0.5 |
| 后处理 | Q01 结果概览 | 部分实现 | v0.5 |
| 后处理 | Q02 云图出图 | 部分实现 | v0.5 |
| 后处理 | Q03 场数据提取 | 部分实现 | v0.5 |
| 后处理 | Q04 工程量与失效掩码 | 已验收 | v0.5 |
| 后处理 | Q05 时程曲线（History） | 部分实现 | v0.5 |
| 后处理 | Q06 binout / ASCII 全库曲线 | 部分实现 | v0.5 |
| 后处理 | Q07 曲线运算 | 部分实现 | v0.5 |
| 后处理 | Q08 XYPlot 出图 | 已验收 | v0.5 |
| 后处理 | Q09 动画导出 | 部分实现 | v0.5 |
| 后处理 | Q10 截面力与剖切面 | 待实现 | v0.6 |
| 后处理 | Q11 测量 | 部分实现 | v0.6 |
| 后处理 | Q12 能量检查 | 部分实现 | v0.5 |
| 自动化 | A01 命令栏 Command（单条原生命令） | 已验收 | v0.5 |
| 自动化 | A02 cfile 命令流 | 已验收 | v0.5 |
| 自动化 | A03 SCL 脚本 | 已验收 | v0.5 |
| 自动化 | A04 应用内 Python 脚本 | 已验收 | v0.5 |
| 自动化 | A05 原生宏执行 | 部分实现 | v0.5 |
| 自动化 | A06 宏安装与快捷键管理 | 待实现 | v0.6 |
| 自动化 | A07 命令录制转配方 | 部分实现 | v0.5 |
| 自动化 | A08 配方库 | 部分实现 | v0.5 |
| 自动化 | A09 参数化批量 | 部分实现 | v0.5 |
| 自动化 | A10 知识检索 | 部分实现 | v0.5 |
| 通用 | G01 视图控制 | 部分实现 | v0.5 |
| 通用 | G02 显示控制 | 部分实现 | v0.6 |
| 通用 | G03 统一选择器 | 部分实现 | v0.5 |
| 通用 | G04 实体识别 Identify | 部分实现 | v0.5 |
<!-- tasks:end -->

</details>

## 📄 来源与许可

项目代码采用 [MIT 许可](LICENSE)。第三方命令目录的来源及 Apache-2.0 条款见 [NOTICE](NOTICE.md)。公开穿板算例来自 [Ansys Example Data](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)。LS-PrePost、LS-DYNA 及相关文档的权利归各自权利人所有，仓库不分发厂商软件、手册或私有模型。

[↑ 回到顶部](#top)
