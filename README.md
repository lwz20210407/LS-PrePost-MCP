# LS-PrePost-MCP

让支持 MCP 的 AI Agent 通过自然语言操作 LS-PrePost，完成 LS-DYNA 模型检查、有限范围的编辑、结果提取和出图，并返回可核查的产物与日志。

**当前为公开开发仓库，版本 v0.4，v0.5 尚未完成。** 各版本的验证范围见[兼容性](docs/COMPATIBILITY.md)。

- [从中英文问题找到操作](examples/workflows/engineering_request.md)覆盖宏选点、盒体网格、接触力、截面力和存活实体峰值。先查看所需输入和验收条件，指定方案 ID 后再执行。专用峰值客户端还可按已确认的用户 Part ID 筛选。
- [按位置选节点并执行宏](docs/decisions/evidence/a05-macro-picks/report.md)让 AI 先按部件、平面和坐标查询唯一实体，再把查询作业绑定到宏参数。支持命令预览和无图形执行后读回实际选择。
- [接触力与截面力分析](docs/decisions/evidence/q06-force-history/report.md)按接触侧或截面输出三向力、合力峰值、峰值时刻与有符号冲量。可生成离线交互报告、CSV 和作业摘要，支持用 LS-PrePost 核对 ASCII 三向力。
- [冲击结果分析](docs/decisions/evidence/i04-public-matrix/report.md)从 d3plot 排除末态已删除的实体单元，找出三轴度峰值，再导出该单元的 von Mises 应力时程。支持 MCP 完整和精简入口。
- [双实例壳板示例](docs/decisions/evidence/i04-transform-batch/report.md)在 Windows 4.10.11、4.11、4.12 和 4.13 的无图形批处理中验证带变换的 INCLUDE 模型另存、重开和几何比对。

## 能做什么

现有入口可处理独立 keyword 模型、集合和部分载荷、网格编辑、节点/实体结果、曲线及图像。带 Include 的保真编辑、接触定义、RCFORC/SECFORC 完整流程仍是缺口。下表按完整任务验收记录状态；“部分实现”应先核对 [任务目录](docs/TASKS.md) 中的限制。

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

## 工作原理

自然语言 → AI Agent → MCP → 原生命令、cfile、SCL、应用内 Python 或读取器 → LS-PrePost 模型与结果。

工具提供执行、观察、验证、知识检索和工程计算。每次作业保留输入身份、命令、日志和产物检查；数值结果标明实际后端。v0.5 将统一为批处理默认、常驻会话可选的执行引擎，当前仍使用各工具既有的执行方式。

## 快速开始

需要仓库访问权限、Python 3.11+、uv，以及合法安装的 LS-PrePost。Windows 4.13 是当前主要验收环境。

```shell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
cd LS-PrePost-MCP
uv sync --extra results --extra pydyna
```

配置安装、输入和产物目录：

```powershell
$env:LSPP_EXECUTABLE = 'C:\path\to\lsprepost.exe'
$env:LSPP_WORKSPACE = 'D:\lspp-jobs'
$env:LSPP_ALLOWED_ROOTS = 'D:\models;D:\results'
uv run lspp probe_environment
```

在 Agent 中添加 stdio MCP 服务 `uv --directory C:/path/LS-PrePost-MCP run ls-prepost-mcp`，传入上述环境变量；安装配套 [Skill](skills/ls-prepost/SKILL.md)。完整配置、多版本与精简工具模式见 [安装指南](docs/INSTALL.md)。

## 示例

在仓库根目录运行 `python -m examples.workflows.engineering_request "提取接触力时程并计算峰值和冲量"` 可先预览，默认不会运行 LS-PrePost。见[公开案例和四版验证范围](docs/decisions/evidence/a10-engineering-workflows/report.md)。

- “建立 10×10 mm 的板，划分为 5×5 壳单元，单位 mm-ms-g，保存并重开核对。”
- “列出这个模型前一百个节点，保留真实节点 ID 和原始坐标。”
- “用 LASSO 提取指定节点在第 1、2 状态的位移，保留模型单位，并注明读取后端。”
- “读取已有 LS-PrePost RBDOUT CSV 导出的位移列，显式选择 CSV 格式，保留未知编号和单位声明。”（[格式与边界](docs/DEVELOPMENT.md#q06-rbdout-csv-导出读取)）
- “读取 NODOUT 中指定节点的原始角速度，保留我声明的单位，不换算角度或坐标系。”（[转动分量与边界](docs/DEVELOPMENT.md#q06-nodout-原始转动分量)）
- “查找 Shell Drag 的官方命令和前置条件。”

可复用输入示例见 [examples](examples/)。执行前应确认模型类型、单位、实体、状态以及工具已验证范围。返回 `failed` 时查看作业日志和检查结果。

## 文档

- [任务与验收](docs/TASKS.md) · [当前工具与参数](docs/TOOLS.md)
- [安装](docs/INSTALL.md) · [兼容性](docs/COMPATIBILITY.md) · [已知问题](docs/KNOWN_ISSUES.md)
- [架构](docs/ARCHITECTURE.md) · [路线图](docs/ROADMAP.md) · [开发指南](docs/DEVELOPMENT.md)
- [变更记录](CHANGELOG.md) · [待评估需求](backlog.md)

## 测试

```shell
uv run pytest
uv run --extra dev --extra results --extra pydyna pytest
```

第一条在未装可选后端时跳过相关测试；第二条覆盖这些后端。以上为逻辑测试，原生验证需要 LS-PrePost 安装与专门语料。

## 使用边界与许可

脚本通道会执行指定代码，**不是沙箱**；应用层文件范围检查不隔离任意 Python/SCL 的副作用。单位和工程阈值由调用者声明。项目不包含求解器提交，不分发厂商软件、手册和私有模型。

项目代码采用 MIT；第三方命令目录及其条款见 [NOTICE](NOTICE.md)。LS-PrePost / LS-DYNA 及相关文档权利归各自所有者。
