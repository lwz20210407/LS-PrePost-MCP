<a id="top"></a>

<div align="center">

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP · 从关键字模型到仿真结果，线框与着色网格示意">

# LS-PrePost-MCP · LS-DYNA 通用前后处理

### LS-DYNA Preprocessing · Postprocessing · Automation

**让 AI 助手直接操作本机的 LS-PrePost，检查模型、编辑关键字、读取仿真结果、导出曲线和云图。**

*Build and inspect models, automate LS-PrePost, and trace simulation results back to the source files.*

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
![Native](https://img.shields.io/badge/LS--PrePost-Windows-24589C)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

**[🚀 快速开始](#quick)　·　[🤖 接入 AI 助手](#mcp)　·　[📖 工具与参数](docs/TOOLS.md)　·　[🧩 配套 Skill](skills/ls-prepost/SKILL.md)**

[🖼️ 原生图集](#gallery)　·　[前处理](#pre)　·　[后处理](#post)　·　[原生自动化](#native)　·　[操作演示](#demo)　·　[版本兼容](#versions)　·　[开发进度](#docs)

</div>

<a id="gallery"></a>

## 🖼️ LS-PrePost 原生图集

**[网格与装配](#mesh)　·　[变形与场量](#contours)　·　[部件筛选](#parts)　·　[时程曲线](#xyplot)**

点击任意图片查看原始 PNG。以下 16 张图均由本机 LS-PrePost 导出，保留原始像素和画幅。

<a id="mesh"></a>

### 网格与装配

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="离心叶轮 · 叶片与轮毂，12 片弯叶，19,248 个六面体单元"></a><br><b>离心叶轮 · 叶片与轮毂</b><br><sub>12 片弯叶，19,248 个六面体单元</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/coilover.png"><img src="docs/images/gallery/coilover.png" width="100%" alt="弹簧减振器 · 多部件装配，螺旋弹簧、活塞杆、筒体与端座"></a><br><b>弹簧减振器 · 多部件装配</b><br><sub>螺旋弹簧、活塞杆、筒体与端座</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/flanged-elbow.png"><img src="docs/images/gallery/flanged-elbow.png" width="100%" alt="法兰弯管 · 扫掠网格，沿 90° 弯头检查管壁分层和两端法兰"></a><br><b>法兰弯管 · 扫掠网格</b><br><sub>沿 90° 弯头检查管壁分层和两端法兰</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="蜂窝夹层板 · 壳网格，局部保留上面板，露出蜂窝芯和底板"></a><br><b>蜂窝夹层板 · 壳网格</b><br><sub>局部保留上面板，露出蜂窝芯和底板</sub></td>
</tr>
</table>

> **试着这样问助手**　打开我的 K 文件，列出各 Part 的名称和单元类型。先导出整体装配图，再放大叶轮入口或蜂窝芯交界处，保留网格线和坐标轴。

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/hub-detail.png"><img src="docs/images/gallery/hub-detail.png" width="100%" alt="叶轮入口放大，沿叶根查看网格如何过渡到轮毂附近"></a><br><b>叶轮入口放大</b><br><sub>沿叶根查看网格如何过渡到轮毂附近</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/core-detail.png"><img src="docs/images/gallery/core-detail.png" width="100%" alt="蜂窝芯局部放大，查看胞壁交汇处与上面板边缘的网格"></a><br><b>蜂窝芯局部放大</b><br><sub>查看胞壁交汇处与上面板边缘的网格</sub></td>
</tr>
</table>

这四套自建 K 模型用于展示网格和视图操作。颜色区分部件。两张局部图由 LS-PrePost 调整相机后重新导出。

<a id="contours"></a>

### 从装配到变形，从变形到场量

下列三组来自公开的 LS-DYNA 算例。左列查看几何和网格，右列按指定状态读取 `d3plot`，在变形构形上显示物理量。各图色标独立，单位沿用算例原值。

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/hat-profile.png"><img src="docs/images/gallery/hat-profile.png" width="100%" alt="三点弯曲 · 初始装配，帽形梁、上压辊与两个支承辊"></a><br><b>三点弯曲 · 初始装配</b><br><sub>帽形梁、上压辊与两个支承辊</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bending-displacement.png"><img src="docs/images/gallery/bending-displacement.png" width="100%" alt="三点弯曲 · 合位移，第 3 态，观察压辊下方的挠曲和两端翘起"></a><br><b>三点弯曲 · 合位移</b><br><sub>第 3 态，观察压辊下方的挠曲和两端翘起</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bolt-assembly.png"><img src="docs/images/gallery/bolt-assembly.png" width="100%" alt="螺栓搭接 · 变形构形，第 102 态，查看两块板的相对位置"></a><br><b>螺栓搭接 · 变形构形</b><br><sub>第 102 态，查看两块板的相对位置</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bolt-plastic-strain.png"><img src="docs/images/gallery/bolt-plastic-strain.png" width="100%" alt="螺栓搭接 · 等效塑性应变，同一状态，查看孔边的局部分布"></a><br><b>螺栓搭接 · 等效塑性应变</b><br><sub>同一状态，查看孔边的局部分布</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/shell-solid.png"><img src="docs/images/gallery/shell-solid.png" width="100%" alt="壳与实体 · 变形构形，第 22 态，并排显示四组网格"></a><br><b>壳与实体 · 变形构形</b><br><sub>第 22 态，并排显示四组网格</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/shell-solid-uz.png"><img src="docs/images/gallery/shell-solid-uz.png" width="100%" alt="壳与实体 · Z 向位移，保留分量正负号，对照两端的位移方向"></a><br><b>壳与实体 · Z 向位移</b><br><sub>保留分量正负号，对照两端的位移方向</sub></td>
</tr>
</table>

<a id="parts"></a>

### 只看指定的 Part

> **试着这样问助手**　打开螺栓搭接算例的第 102 态。只看 Part 10 的节点合位移，再切换到 Part 20 的壳厚度。导出两张图，告诉我最大位移和最小厚度各在哪里。

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/part10-displacement.png"><img src="docs/images/gallery/part10-displacement.png" width="100%" alt="Part 10 · 节点合位移，1,326 个节点，最大值位于节点 101316"></a><br><b>Part 10 · 节点合位移</b><br><sub>1,326 个节点，最大值位于节点 101316</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/part20-thickness.png"><img src="docs/images/gallery/part20-thickness.png" width="100%" alt="Part 20 · 壳厚度，556 个壳单元，最薄处为单元 200018"></a><br><b>Part 20 · 壳厚度</b><br><sub>556 个壳单元，最薄处为单元 200018</sub></td>
</tr>
</table>

这两张图来自开发版 `render_fringe` 在 LS-PrePost 4.14 的实测。对照原始场数据，节点 **101316** 的合位移约为 **4.02621**，壳单元 **200018** 的厚度约为 **0.877755**。两者分别按节点号和单元号查找。

<a id="xyplot"></a>

### 用 XYPlot 比较能量和载荷

双层结构压溃算例 FE01 同时记录了能量和两面刚性墙的法向力。左图可以看到动能下降、内能上升，右图可以对照两面墙受力的起止时刻。

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bilayer-energy.png"><img src="docs/images/gallery/bilayer-energy.png" width="100%" alt="GLSTAT · 能量时程，动能、内能与总能，每条曲线 401 点"></a><br><b>GLSTAT · 能量时程</b><br><sub>动能、内能与总能，每条曲线 401 点</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/wall-forces.png"><img src="docs/images/gallery/wall-forces.png" width="100%" alt="RWFORC · 刚性墙法向力，两面刚性墙，每条曲线 401 点，保留原始符号"></a><br><b>RWFORC · 刚性墙法向力</b><br><sub>两面刚性墙，每条曲线 401 点，保留原始符号</sub></td>
</tr>
</table>

两图使用同一段原始时间轴。能量由 `check_energy` 提取，法向力按 `rwforc` 的时间和墙号整理成 CSV，再交给 `render_xyplot`。共核对 **2,005 个曲线采样点**，未插值、滤波或换算单位。

<details>
<summary><b>查看图集的输入文件、来源与导出方式</b></summary>

| 图组 | 模型或数据来源 | 原生操作 |
|---|---|---|
| 叶轮、减振器、弯管、夹层板 | 为本页编写的四套几何与网格示例，未求解 | 4.13 · 读取 K 文件，旋转、缩放和导出 PNG |
| 帽形梁三点弯曲 | [Renumics / mesh2vec · Hatprofile.k 与 HAT.d3plot](https://github.com/Renumics/mesh2vec/tree/4b4b95ea465ea33a853728947fb34d374f5181e9/data/hat) · [MIT](https://github.com/Renumics/mesh2vec/blob/4b4b95ea465ea33a853728947fb34d374f5181e9/LICENSE) © 2023 Renumics | 4.13 · 初始装配、合位移 |
| 螺栓搭接与部件筛选 | [editOpeniGame · Bolt_B_Explicit](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) · [许可](https://github.com/9AE52/editOpeniGame/blob/8e89e01394267a2b18dc314cc3b01461c5735839/LICENSE) | 4.13 · 装配和塑性应变，4.14 · 分部件场图 |
| 壳与实体对照 | [lasso-python · d3plot_solid_int](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) · [许可](https://github.com/open-lasso-python/lasso-python/blob/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/LICENSE.md) © 2022 lasso-open-source | 4.13 · 变形和 Z 向位移 |
| 双层结构压溃 | [DenyW / bilayer-crush-wave · FE01 / AB_s1](https://github.com/DenyW/bilayer-crush-wave/tree/a6571b6fdef7707a38af09ce5654e6d07d072480/data/raw/fe/FE01/AB_s1) · [数据许可](https://github.com/DenyW/bilayer-crush-wave/blob/a6571b6fdef7707a38af09ce5654e6d07d072480/LICENSE-DATA) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 4.14 · 从原始 GLSTAT、RWFORC 选列并重绘为原生 XYPlot |

图集只收录原生输出图片。模型、求解结果和各自的许可说明请从源项目获取。图片展示对应输入和版本下的实际输出，完整功能的验收状态见[任务目录](docs/TASKS.md)。

</details>

[↑ 回到顶部](#top)　·　[用自己的文件试一试](#mcp)

**求解前，检查模型里的定义和引用。求解后，把云图上的位置、数据表里的编号和曲线上的时刻对应起来。**

LS-PrePost-MCP 是一套面向 LS-DYNA 的本地前后处理工具。通过 [MCP](https://modelcontextprotocol.io/) 接入 AI 助手后，可以用自然语言描述任务，由助手调用关键字工具、结果读取器或本机 LS-PrePost。你可以直接打开生成的 K 文件、CSV、曲线和图像，也可以从命令行重复执行同一操作。

> [!TIP]
> **只有 K 文件？** 从[双壳板示例](#quick)开始，不安装 LS-PrePost 也能完成第一次模型检查和编辑。
>
> **已经有结果文件？** 直接看[结果提取](#post)。需要原生视图、脚本或会话时，再[配置 LS-PrePost](#native)。

<a id="features"></a>

## ✨ 能帮你完成哪些工作？

| 工程任务 | 可以直接交给助手的问题 | 主要输出 |
|:--|:--|:--|
| 🗂️ **模型清点** | 装配引用了哪些子文件？哪些 Part 共用一种材料？ | Include 树、部件清单 |
| 🧱 **模型编辑** | 把端面节点建成集合，保留原编号，另存模型。 | K 文件副本、修改记录 |
| 🔎 **质量检查** | 约束引用的集合存在吗？哪些单元超过给定阈值？ | 异常编号、检查报告 |
| 🎨 **场量与云图** | 指定状态的等效应力分布如何？峰值在哪里？ | 场数据、极值编号、图像 |
| 📈 **时程与曲线** | 导出测点位移，放在一张图上对比。 | 多条时程、CSV、曲线图 |
| ⚖️ **能量分析** | 比较整体动能与内能，再看各部件的贡献。 | 能量时程、缺失项 |
| ⚙️ **原生自动化** | 重放已核对的命令流，保存每次的执行结果。 | 命令、日志、产物 |

**v0.4.0** 提供两种接入方式。完整模式直接公开 [163 个工具](docs/TOOLS.md)，精简模式通过 **3 个入口**按需查询并执行相同操作。v0.5 的任务及完成情况见[开发进度](#docs)。

<a id="demo"></a>

## 🎬 从一句工程需求到可核对的结果

[从 K 文件按几何位置建集](#pre)　·　[从结果文件定位单元和导出曲线](#post)　·　[把命令整理成配方](#native)

<a id="pre"></a>

### 1️⃣ 前处理 · 按几何位置建立节点集

> **给 AI 助手的任务**　检查这份 K 文件，找到两块壳板在 X = 0 平面上的公共边。把这条边的节点建成 61 号节点集，另存模型，检查集合成员和引用。原文件不要改动。

<p align="center">
  <a href="docs/images/panel-sets.svg"><img src="docs/images/panel-sets.svg" width="92%" alt="部件 7 和 9 共用节点 23 和 37，节点集 31 和 35 分布在公共边两侧"></a><br>
  <sub>图 1　按示例 K 文件的原始坐标和连接关系绘制。左右两块板共用一条边。</sub>
</p>

**为什么要同时说明实体类型和编号？** 这份模型中，节点集、壳单元集和部件集都用到了编号 31。只说“查看集合 31”，就会得到三个不同的答案。

| 步骤 | MCP 调用 | 这次实际读到的结果 |
|:--:|:--|:--|
| ① | `model_info` 清点原模型 | 6 个节点，2 个壳单元，Part 7 和 9 共用截面 1、材料 1 |
| ② | `create_entities` 按平面选点建集 | 新建 `*SET_NODE_LIST`，SID 为 61，写入作业目录 |
| ③ | `model_info` 再读副本 | 节点集从 2 个增至 3 个，新集合有 2 个成员 |
| ④ | `check_model` 核对引用 | 悬空引用 0，重复定义 0，原文件 SHA-256 未变 |

打开副本，可以直接找到这三行。`compact` 和 `full` 两种 MCP 入口得到了相同的节点编号。

```text
*SET_NODE_LIST
        61
        23        37
```

[生成示例并动手操作](#quick)　·　[关键字编辑参数](docs/TOOLS.md)　·　[模型检查的适用范围](docs/TASKS.md)

<a id="post"></a>

### 2️⃣ 后处理 · 从结果文件到曲线与云图

日常后处理常遇到三种输入。`d3plot` 保存各状态的模型与场量，`binout` 和 ASCII 文件保存已请求输出的数据库记录。拿到结果目录时，先确认实际写出了哪些量，再选取实体和分量。

| 想得到的结果 | 先查看 | 再提取或处理 |
|---|---|---|
| 节点位移、速度或加速度 | `result_info` 查看状态和可用变量 | `extract_history` 指定节点编号、分量和单位 |
| 单元应力、塑性应变和极值 | 确认实体类型、状态、层或积分点 | `extract_field` 读取场数据，保留存活标记 |
| 数据库曲线 | `inspect_binout` 查看库与分支 | `extract_database` 指定库和分量。ASCII 文件按实际格式选取读取器 |
| 整体及部件能量 | 核对 GLSTAT 和 MATSUM 的时间轴 | `check_energy` 读入能量项，按给定条件检查 |
| 曲线计算、绘图和动画 | 检查横坐标、单位与帧范围 | `curve_ops`、`render_xyplot`，或在原生会话中导出图像和动画 |

> **给 AI 助手的任务**　列出结果文件包含的状态、变量和可用数据库。把我关心的节点位移和单元应力分别导出为 CSV，保留实体编号、原始时刻、单位和删除标记。缺少的数据请单列。

<details>
<summary><b>查看一个后处理实例 · 从原生云图定位单元，导出同一单元的时程</b></summary>

这次只关心末态的存活实体。从公开的弹丸穿板算例读出第 16 态，5,664 个实体中有 614 个已删除。在剩下的 5,050 个单元中查找最大值，就能把图上的极值标注与 CSV 中的用户单元编号对应起来。

<p align="center">
  <a href="docs/images/impact-fringe.png"><img src="docs/images/impact-fringe.png" width="100%" alt="LS-PrePost 4.14 输出的弹丸穿板第 16 态实体等效应力云图，最大值位于单元 1722"></a>
  <br>
  <sub>图 2　Ansys Projectile Penetrating Plate · LS-PrePost 4.14 原生云图。点击查看标题、色标和极值编号。</sub>
</p>

**末态的最高应力出现在单元 1722。** 把这个单元的 16 个状态连成一条曲线，可以看到它在第 15 态就达到了峰值，第 16 态保持不变。

<p align="center">
  <a href="docs/images/impact-history.svg"><img src="docs/images/impact-history.svg" width="94%" alt="单元 1722 的 16 个等效应力样本，最后两个状态同为最大值"></a>
  <br>
  <sub>图 3　固定单元 1722，按 d3plot 原始状态顺序绘制。时间和应力均保留模型数值，未指定物理单位。</sub>
</p>

程序用原始应力的六个分量复算了单元 1722 的全部 16 个状态，和时程读取结果的最大绝对差约为 `1.73 × 10⁻¹⁸`。图 2 来自开发版在 LS-PrePost 4.14 上的实测。主分支可用 `extract_field` 和 `extract_history` 独立复核这些数值。

</details>

[复算这个公开算例](#impact)　·　[读取 RBDOUT CSV](docs/DEVELOPMENT.md#q06-rbdout-csv-导出读取)　·　[NODOUT 转动分量](docs/DEVELOPMENT.md#q06-nodout-原始转动分量)

<a id="native"></a>

### 3️⃣ 原生自动化 · 把已有的操作交给 LS-PrePost

如果工程里已经积累了 cfile、SCL 和脚本，可以先把一段操作跑通，明确每次哪些参数会变、需要哪些输入、应该生成哪些文件，再把它整理成配方。

> **给 AI 助手的任务**　先列出这个脚本需要的模型、参数和输出文件。确认后在独立进程执行，检查导出的文件能否读回。保留命令、日志和失败原因。

| 已有的工作方式 | 可使用的入口 | 适合的任务 |
|---|---|---|
| 命令栏、cfile | `prepare_native_program` → `execute_native_program` | 重放经过检查的操作步骤 |
| SCL、应用内 Python | `probe_scl`、`probe_environment`、`run_script` | 查询原生数据，执行脚本并导出结果 |
| 原生宏与录制命令 | `create_native_macro`、`import_command_recording` | 整理可复用命令，检查模型编号、参数和依赖 |
| 配方库 | `find_recipe` → `run_recipe` | 复用[模型计数](src/ls_prepost_mcp/native/recipes/model_inventory/recipe.yaml)、节点坐标、快照等操作 |
| 图形会话 | `inspect_gui_mesh`、`set_view`、`export_gui_curve_plot` | 在指定会话中查看模型、定位实体、调整视图和导图 |

<details>
<summary><b>展开查看本机原生环境检查命令</b></summary>

完成[快速开始](#quick)后，在同一终端把可执行文件路径换成本机安装路径。`probe_environment` 和 `probe_scl` 都会调用本机程序。

```powershell
$env:LSPP_EXECUTABLE = 'C:\path\to\lsprepost4.13.exe'
uv run --no-sync lspp probe_environment
uv run --no-sync lspp probe_scl --json $request
```

节点计数应与模型中的 6 个节点一致。若内嵌 Python 不可用，先核查安装版本、解释器和配置文件。[安装与排错](docs/INSTALL.md)

</details>

[↑ 回到顶部](#top)

<a id="quick"></a>

## 🚀 快速开始

**最短流程**　安装依赖 → 生成双壳板 → 查看 Part 和集合 → 新建节点集 → 读回副本

只需 Git、Python 3.11+ 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。以下命令在同一个 PowerShell 7.3 或更高版本终端中执行。使用自己的 K 文件时，请按模型实际位置和已有集合编号调整选区与 SID。

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

`results` 提供 LASSO 结果读取器，`pydyna` 提供关键字相关能力。只运行下面的双壳板示例时，安装基础依赖即可。

<details>
<summary><b>① 没有现成模型？展开生成示例 panels.k</b></summary>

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

</details>

### ② 清点模型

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

### ③ 按平面选择节点，另存并验证

```powershell
$before = (Get-FileHash -LiteralPath $model).Hash
$edit = @{
    model = $model
    entities = @(
        @{
            op = 'create_set'
            kind = 'node'
            sid = 61
            select = @{ plane = @{ point = @(0,0,0); normal = @(1,0,0) } }
        }
    )
} | ConvertTo-Json -Depth 8 -Compress
$copy = uv run --no-sync lspp create_entities --json $edit | ConvertFrom-Json
if ($copy.status -ne 'succeeded') { throw ($copy.error | ConvertTo-Json) }
$next = @{ model = $copy.data.main } | ConvertTo-Json -Compress
$after = uv run --no-sync lspp model_info --json $next | ConvertFrom-Json
$after.data.sets | Format-Table keyword, sid, members
$check = uv run --no-sync lspp check_model --json $next | ConvertFrom-Json
$check.data.references | Select-Object dangling, duplicates
$before -eq (Get-FileHash -LiteralPath $model).Hash
```

最后一行应为 `True`。查看 `$copy.data.main` 指向的新文件，核对集合 61 中的节点 23、37。[对照操作结果](#pre)

<a id="mcp"></a>

## 🤖 接入 AI 助手

以“建一个端面节点集”为例，助手需要先找到对应操作，再看参数中如何指定选区和集合编号，最后提交请求。精简模式把这三步分别交给下面三个工具。

| 查找 | 查看参数 | 执行 |
|:--|:--|:--|
| `lspp_find_operations` | `lspp_describe_operation` | `lspp_run_operation` |
| 按需求找到 `create_entities` | 核对模型路径、实体类型和选区 | 返回副本路径、变更及检查结果 |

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

**连接后可以直接提出第一个问题。** 将快速开始中生成的 `panels.k` 复制到配置中的工作目录，或把示例路径换成允许读取的实际文件路径。

> 请用 model_info 查看 D:/lspp-jobs/panels.k。列出每个 Part 的编号、名称、材料号和截面号，再按集合类型列出成员数量。不要修改文件。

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

## 📂 可选算例 · 用真实 d3plot 复核场量和时程

<details>
<summary><b>下载公开样本，运行场数据与时程提取命令</b></summary>

使用 Ansys 公开的 [Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)。同一目录下需保留主文件 `d3plot` 和续文件 `d3plot01` 至 `d3plot16`，共 **17 个文件、16 个状态**。工具只接收主文件路径。

| 要回答的问题 | 固定的量 | 比较的范围 | 核对结果 |
| --- | --- | --- | --- |
| 末态哪里应力最大？ | 第 16 态 | 5,664 个实体中排除已删除的 614 个，比较其余 5,050 个 | 用户单元 **1722**，von Mises 应力约 **0.01781219** |
| 该单元何时达到最大值？ | 单元 1722 | 16 个原始状态，逐态核对存活标记 | 第 15 态首次达到最大值，模型时刻约 **69.977625**，第 16 态同值 |

请求时刻为 `70.02`，最近的实存时刻是 `70.02789652944806`，对应第 16 态。两图都使用 `as_stored`。模型时间和应力的单位要由原模型说明确定，无法据此标成 ms 或 MPa。

<details>
<summary>从固定版本下载这 17 个公开结果文件</summary>

在完成[快速开始](#quick)的 PowerShell 终端内运行。文件将保存到工作目录的新子目录中。也可自行准备完整结果目录，将 `$source` 设为主文件绝对路径。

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

### 找到末态应力最大的存活单元

```powershell
$field = @{
    path = $source
    family = 'solid'
    quantity = 'von_mises'
    state = 16
    mask = 'alive'
    units = 'as_stored'
} | ConvertTo-Json -Compress
$result = uv run --no-sync lspp extract_field --json $field | ConvertFrom-Json
$result.data.extrema.max
$result.data.row_count
```

### 根据单元号读取 16 个状态

```powershell
$history = @{
    path = $source
    domain = 'solid'
    quantity = 'von_mises'
    entity_ids = @($result.data.extrema.max.id)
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

</details>

<a id="versions"></a>

## 🖥️ 选择本机 LS-PrePost 版本

主要原生验证环境是 Windows LS-PrePost 4.13.4。4.10 和 4.8 的已验证子集见[兼容性记录](docs/COMPATIBILITY.md)。图集中的 4.14 图像来自对应算例的实测，其他版本和操作仍需分别核对。

设置 `LSPP_EXECUTABLE` 选择默认程序。多版本并存时可用 `LSPP_EXECUTABLES` 登记多个路径，用 `list_installations` 检查配置，再用 `run_on_version` 在指定版本上执行支持的操作。[多版本配置](docs/INSTALL.md) · [历史版本与兼容范围](docs/COMPATIBILITY.md)

<a id="faq"></a>

## 💡 常见问题

<details>
<summary><b>哪些任务可以不安装 LS-PrePost？</b></summary>

模型清点、受支持的关键字编辑和文件级结果提取都可以在主机上运行。读取 d3plot 或 binout 时需要相应读取器。原生脚本、图形会话、原生重开和 LS-PrePost 出图需要本机安装。

</details>

<details>
<summary><b>能直接提交 LS-DYNA 求解吗？</b></summary>

当前范围是前处理和后处理。可以准备并检查模型、读取已有结果，求解作业沿用你的计算环境和提交流程。

</details>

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
