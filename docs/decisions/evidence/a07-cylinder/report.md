# A07/A08 从 LS-OPT 教学记录生成圆柱壳网格

[客户端](../../../../examples/workflows/cylinder_recipe.py) 将固定边界的圆柱建模记录转换成可重复运行的参数化操作。MCP 使用已有 `prepare_native_program` 和 `run_script`，无需注册工具。脚本不启动求解器、LS-OPT 或图形会话。这里的输入记录来自批处理。手工 GUI 录制、一般命令转换和配方库检索仍需另行验证。

## 原始材料

[Synopsys 教程](https://lsdyna.synopsys.com/ls-prepost-5/) 演示冲击算例的预处理。[配套下载](https://lsdyna.synopsys.com/wp-content/uploads/2025/03/lsprepost.tar.gz) 是 10,986 字节的压缩包，SHA-256 为 `74c157c60000515e93966ab6f38d26e7d5b149f26f856d6561155d6ebe1c3299`。请按来源许可自行取得，保留原始压缩包。客户端不联网，先核对包的长度和哈希，只在内存读取两份已审查的普通成员。归档内容和第三方命令正文未收入本仓库。

- `cylinder.cfile` 是 LS-PrePost 4.0 生成的记录。原程序读入参数、沿 X 轴建立开放圆柱壳并在当前目录写出 `lsppout`。
- `para01.cfile` 提供半径、长度、环向和轴向分段数。文件通过 MCP 的显式依赖传入。原值不变时两份文件均保留原始字节。参数化时只重写四个数值。
- `CYLINDER.key` 引用 `lsppout`，还单独引用经变换的墙体模型 `Wall.key`。主文件对长度另有参数表达式。此工作流不改动、装配或运行这些文件，也不执行包中的 `cylinder.lsopt`。导出的 `cylinder.k` 只包含壳单元和节点，缺少材料、截面和边界条件，不适合作为独立冲击求解输入。所有长度沿用原数值单位。

## 用法

在完整依赖的源码环境中，从项目根目录执行。每次使用新输出目录。以下 PowerShell 示例将下载文件及输出放入已选的工作目录。

```powershell
$archive = Join-Path $work "lsprepost.tar.gz"
python -m examples.workflows.cylinder_recipe --archive "$archive" --output "$work/preview"
python -m examples.workflows.cylinder_recipe --archive "$archive" --output "$work/base" --native-executable "$env:LSPP_EXECUTABLE"
```

第一步仅预览。第二步用原参数运行专用无图形进程并生成记录。保留生成的 `lspost.cfile` 与同目录的 `complete.scl`。从该记录恢复参数，只修改半径和长度。

```powershell
$record = Get-Content "$work/base/summary.json" -Raw | ConvertFrom-Json
$log = Join-Path $work "base/work/jobs/$($record.job_id)/lspost.cfile"
python -m examples.workflows.cylinder_recipe --archive "$archive" --recording "$log" --radius 70 --length 180 --profile full --output "$work/resized" --native-executable "$env:LSPP_EXECUTABLE"
```

需要同时改网格密度时增加 `--around 32 --along 16`。半径和长度均限 0.001 至 100000，环向分段从 3 至 4096，轴向至少 1，总壳数不超过 100000。参数不得为负数、非有限数或表达式。通过输入检查仍须核验原生网格。

录制转换仅接受已核验的建模顺序。它从展开过的记录恢复四个原值，核对建模命令里的实际数值，再用已审查的程序和依赖重建步骤，剔除视图命令。记录本身不作为执行入口。未知或顺序不符的命令标为 `unverified`，原文留在本地 `recording.txt`，`summary.json` 标为 `needs_review`，停止自动执行。

成功预览产生 `recipe.json` 和可自愿运行的 `test_replay.py`。原生复验还产生 `cylinder.k` 和包含作业编号与校验指标的 `summary.json`。L2 骨架从配方读取四个参数以及是否剔除视图，按新目录重新构建程序，检查程序包身份、单元数、节点数和法向。运行骨架需同时设置 `LSPP_CYLINDER_ARCHIVE` 和 `LSPP_EXECUTABLE`。它也会启动一个无图形进程，应与其他原生验证串行执行。

## 实机核验

服务源码为 `6101b1989e563b864760452e253db94e09db0b39`，客户端是与之搭配的独立示例。核验使用各版本独立的无图形进程和工作目录，四版均由 Windows 文件版本字符串辨识。4.10 和 4.11 可执行文件中的固定版本字段显示 4.9.0.1，记录保留该差异及完整程序摘要。

| 运行方式 | 版本 | 半径 / 长度 | 环向 / 轴向 | 节点 / 壳 | 开口边 | 网格侧面积 |
|---|---|---|---|---|---:|---:|
| 原参数，compact | 4.10、4.11、4.12、4.13 | 75 / 200 | 190 / 80 | 15390 / 15200 | 380 | 94243.4845 |
| 记录改四参数，full | 4.10、4.11、4.12、4.13 | 62.5 / 150 | 32 / 16 | 544 / 512 | 64 | 58810.2843 |
| 记录仅改半径和长度，full | 4.13 | 70 / 180 | 190 / 80 | 15390 / 15200 | 380 | 79164.5273 |

[实测摘要](verified.json) 包含九次客户端运行和一项单列的 L2 复验。每版使用同版前期原参数作业的 17 行 `lspost.cfile` 作为已知输入，核对实际展开的四个参数、建模和输出命令，识别并去掉一条自动居中命令。每组四版网格的 SHA-256 一致，改四个参数的结果还与同版本直接改写参数文件的独立对照逐字节相同。只改两个尺寸时，节点坐标随尺寸变化，壳单元连接数据逐字节不变。另从一份 4.13 录制回放生成的 L2 测试在 4.13 重新执行，程序包和网格哈希均与来源相符，未计入上述九组。

设环向分段为 n、轴向分段为 m，预期节点数为 n(m+1)，壳单元数为 nm。按用户编号和空间位置重建每个环及每个扇区，拒绝丢格、重复、断缝、跨层连接和反向单元。独立复核再检查弦长、轴向边长、内部边的反向配对及两端开口边共 2n 条。壳法向均向外。侧面积按三角化求和，与正多边柱侧面积 2nRL sin(π/n) 的相对偏差小于 10⁻⁵。面积单位为输入长度单位的平方。

[离线测试](../../../../tests/test_cylinder_recipe.py) 使用自编替身数据和手工可核算的四边形壳网格。未识别命令、篡改归档、隐藏脚本、重复单元、扭曲连接和输出覆盖都包含反例。离线测试不启动 LS-PrePost。
