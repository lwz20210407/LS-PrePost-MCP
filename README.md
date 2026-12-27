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

**[🚀 跑通第一个模型](#start)　·　[🤖 接入 AI 助手](#mcp)　·　[📈 复算弹丸时程](#impact)　·　[🧰 工具与参数](docs/TOOLS.md)**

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

程序用原始应力的六个分量复算了单元 1722 的全部 16 个状态，和时程读取结果的最大绝对差约为 `1.73 × 10⁻¹⁸`。 下面的[复算步骤](#impact)使用主分支已有的 `extract_history` 导出时程。图 1 来自开发版在 LS-PrePost 4.14 上的实测，供对照使用。

本项目供 LS-DYNA 前后处理使用，不提交求解作业。当前包版本为 `0.4.0`，`v0.5` 仍在开发。各功能的适用范围见[任务目录](docs/TASKS.md)。

<table align="center">
  <tr>
    <td align="center"><a href="#start">🚀 第一个模型</a></td>
    <td align="center"><a href="#mcp">🤖 MCP 配置</a></td>
    <td align="center"><a href="#impact">🎯 弹丸时程复算</a></td>
  </tr>
  <tr>
    <td align="center"><a href="#model">🧩 前处理与重开</a></td>
    <td align="center"><a href="#results">📊 场量、曲线与云图</a></td>
    <td align="center"><a href="#automation">⚙️ 脚本与配方</a></td>
  </tr>
  <tr>
    <td align="center"><a href="#versions">🖥️ 版本选择</a></td>
    <td align="center"><a href="#faq">💡 常见问题</a></td>
    <td align="center"><a href="#docs">📚 文档与进度</a></td>
  </tr>
</table>

<a id="start"></a>

## 🚀 从两块相邻的壳板开始

先清点一个只有六个节点、两个壳单元的 K 文件，再检查它们共用的边。**这个示例无需安装 LS-PrePost，也无需外部模型或 AI 客户端。**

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

`results` 安装 LASSO 结果读取器，`pydyna` 提供关键字相关能力。只运行下面的模型清点时，`uv sync --locked` 即可。

### ② 在临时工作目录生成双壳板

以下命令新建工作目录，后续示例继续使用它。两块板共享节点 23 和 37。

```powershell
$env:LSPP_WORKSPACE = Join-Path $env:TEMP ('lspp-' + [guid]::NewGuid().ToString('N'))
New-Item -Path $env:LSPP_WORKSPACE -ItemType Directory -ErrorAction Stop | Out-Null
$model = Join-Path $env:LSPP_WORKSPACE 'panels.k'
@'
*KEYWORD
*TITLE
Two unit panels with a common edge
*NODE
11,-1,0,2
23,0,0,2
37,0,1,2
41,-1,1,2
53,1,0,2
67,1,1,2
*ELEMENT_SHELL
105,7,11,23,37,41
207,9,23,53,67,37
*PART
Left
7,1,1
*PART
Right
9,1,1
*SECTION_SHELL
1,2
0.1,0.1,0.1,0.1
*MAT_ELASTIC
1,1,100,0.3
*SET_NODE_LIST
31
11,23,37,41
*SET_NODE_LIST
35
23,53,67,37
*SET_SHELL_LIST
31
105,207
*SET_PART_LIST
31
7,9
*END
'@ | Set-Content -LiteralPath $model -Encoding ascii
```

### ③ 清点部件、材料和集合

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

应得到 `succeeded` 和 `keyword-engine`。两个壳单元分别属于部件 **7（Left）** 和 **9（Right）**，共用截面 1 和材料 1。节点集 31、35 各有 4 个成员。文件里还有编号同为 31 的壳集和部件集，查询时要同时说明集合类型。

如已安装并初始化 LS-PrePost，可进一步核对原生程序读到的节点数。将路径改成本机可执行文件。

```powershell
$env:LSPP_EXECUTABLE = 'C:\path\to\lsprepost4.13.exe'
uv run --no-sync lspp probe_scl --json $request
```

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
        "LSPP_ALLOWED_ROOTS": "D:/models;D:/results",
        "LSPP_EXECUTABLE": "C:/path/to/lsprepost4.13.exe",
        "LSPP_TOOL_PROFILE": "compact"
      }
    }
  }
}
```

只读 K 文件时可省略 `LSPP_EXECUTABLE`。服务按 `LSPP_WORKSPACE` 解析相对输入路径，绝对路径须位于工作目录或允许的输入根目录内。Windows 用分号分隔多个根目录。Shell 里临时设置的变量未必会传给单独启动的客户端。

**连接后可以直接提出第一个问题。** 将上一步生成的 `panels.k` 复制到配置中的工作目录，或把示例路径换成允许读取的实际文件路径。

> 请用 model_info 查看 D:/lspp-jobs/panels.k。列出每个 Part 的编号、名称、材料号和截面号，再按集合类型列出成员数量。不要修改文件。

- `compact` 只注册 `lspp_find_operations`、`lspp_describe_operation`、`lspp_run_operation` 三个工具，依次查询操作、获取参数、执行请求。
- `full` 是默认模式，直接注册 `model_info`、`run_recipe` 等工具。两种模式使用同一套实现。
- 支持 Agent Skills 的客户端还可安装 [ls-prepost](skills/ls-prepost/SKILL.md)。客户端配置和可选后端见[安装指南](docs/INSTALL.md)。

<details>
<summary>查看 compact 模式下这次模型清点的实际参数</summary>

将以下对象传给 `lspp_run_operation`。`full` 模式直接向 `model_info` 传入 `arguments` 内的对象。

```json
{
  "operation": "model_info",
  "execution": "direct",
  "arguments": {
    "model": "D:/lspp-jobs/panels.k"
  }
}
```

</details>

[↑ 回到顶部](#top)

<a id="impact"></a>

## 🎯 弹丸穿板 · 复算单元时程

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

下载完成后，保持主文件和全部续文件在同一目录。工具会按结果文件的状态顺序读取。

</details>

### 用主分支直接读取 16 个状态

```powershell
$history = @{
    path = $source
    domain = 'solid'
    quantity = 'von_mises'
    entity_ids = @(1722)
    units = 'as_stored'
    time_units = 'as_stored'
} | ConvertTo-Json -Depth 4 -Compress
$curve = uv run --no-sync lspp extract_history --json $history | ConvertFrom-Json
$curve.status
$curve.data.total_samples
$curve.artifacts | Format-Table path, verification
Get-Content -LiteralPath $curve.artifacts[0].path -Tail 2
```

结果应为 `succeeded`、16 个样本和已验证的 CSV。末两行依次记录模型时间、等效应力和存活标志。

```csv
69.97762524694306,0.01781219129349309,1
70.02789652944806,0.01781219129349309,1
```

单元 1722 在这两帧都存活。仅凭这条曲线可以确认该单元的峰值时刻。要找全模型峰值，还须用 `extract_field` 比较同一状态下的所有存活实体，并保留用户单元编号。

<a id="model"></a>

## 🧩 前处理 · 从检查到重开

| 工程问题 | 调用 | 复核重点 |
| --- | --- | --- |
| 模型中有哪些部件和集合？ | `model_info`、`list_nodes` | 部件号、材料号、节点坐标及 Include 树 |
| 是否有重复节点或质量问题？ | `check_model` | 指明距离容差与质量阈值，核对异常实体编号 |
| 如何修改卡片或网格？ | `edit_keywords`、`create_entities`、`mesh_ops` | 先核对[支持的参数](docs/TOOLS.md)，再比较副本和原件 |
| 另存后模型是否完整？ | `save_model` | 核对预期部件号、节点及单元数，检查重开日志 |

> 请检查双壳板模型，按集合类型列出编号 31 的全部定义。列出两个壳单元的节点编号，找出公共边，保留原文件。

<a id="results"></a>

## 📊 后处理 · 选择数据和核对方式

| 工程问题 | 数据与操作 | 复核重点 |
| --- | --- | --- |
| 哪些状态和场量可读？ | `d3plot` → `result_info` | 实际时间轴、单元类型和缺失项 |
| 指定单元的应力是多少？ | `extract_field`、`extract_history` | 用户编号、状态、存储点、删除掩码和单位 |
| 需要导出视图或云图？ | `render_snapshot` | 视图、状态、变量编号和安装版本。图像导出后仍须核对标题和色标 |
| 如何读取数据库中的曲线？ | `extract_database` | 数据库、列名和实体范围。见 [RBDOUT CSV](docs/DEVELOPMENT.md#q06-rbdout-csv-导出读取) 和 [NODOUT 转动分量](docs/DEVELOPMENT.md#q06-nodout-原始转动分量) |
| 如何检查能量？ | `check_energy` | 指定输入格式、整体与部件范围，记录缺失数据和阈值 |

<a id="automation"></a>

## ⚙️ 脚本、配方与工作流

- **运行已有命令。** 用 `prepare_native_program` 查看命令、依赖和预期产物，确认后把准备作业编号和对应摘要交给 `execute_native_program`。
- **复用原生操作。** 用 `find_recipe` 检索已有配方，核对版本和参数后再用 `run_recipe` 执行。可从[原生模型计数](src/ls_prepost_mcp/native/recipes/model_inventory/recipe.yaml)开始。
- **查询工程流程。** 用 `search_workflows` 搜索[工作流示例](examples/workflows/)，用 `search_docs` 查看命令与脚本 API 的出处和适用范围。

<a id="versions"></a>

## 🖥️ 选择本机 LS-PrePost 版本

主分支的主要原生验证环境是 Windows LS-PrePost 4.13.4。4.10 和 4.8 的已验证子集见[兼容性记录](docs/COMPATIBILITY.md)。首页的 4.14 图像是单个算例的实测结果，其他版本和操作仍需分别核对。

设置 `LSPP_EXECUTABLE` 选择默认程序。多版本并存时可用 `LSPP_EXECUTABLES` 登记多个路径，用 `list_installations` 检查配置，再用 `run_on_version` 在指定版本上执行支持的操作。[多版本配置](docs/INSTALL.md) · [历史版本与兼容范围](docs/COMPATIBILITY.md)

<a id="faq"></a>

## 💡 常见问题

<details>
<summary><b>为什么能打开 K 文件，却不能运行应用内 Python？</b></summary>

主机 Python 与 LS-PrePost 内嵌解释器分开管理。`model_info` 直接读取关键字文本，`probe_scl` 走原生 SCL，`uv run --no-sync lspp probe_environment` 会启动独立原生实例并检查应用内 Python。可按这三步定位失败位置。多版本共存时检查 `LSPP_CONFIG_SOURCE` 是否仍指向另一版本的配置副本。若工作目录含中文，可先换用本地短英文目录复查原生路径解析。[环境与路径说明](docs/INSTALL.md)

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

<details>
<summary>弹丸穿板示例所用 Ansys 数据的 MIT 许可</summary>

```text
MIT License

Copyright (c) 2020 - 2026 Synopsys, Inc. and ANSYS, Inc. All rights reserved.

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

</details>

[↑ 回到顶部](#top)
