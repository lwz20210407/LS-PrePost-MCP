# A08 迁移旧手册的单宽度盒体网格

[旧手册](../../../archive/2026-10/NATIVE_PROGRAMS.md)的 JSON 请求指定宽度 5，命令中固定高度 3、深度 4，原点为零，输出 `mesh.k`。已有 [legacy_recipe_check](../a08-legacy-recipe-check/report.md) 要求程序和输出合同完全相同，因此会拒绝这份请求。新客户端只接受此处逐行核对过的旧格式，保留原文件和默认宽度。

## 使用

从源码仓库根目录运行。先用手册请求在新工作目录生成一份旧 `macro.json`，再把它作为已有模板读取。已有相同格式文件可直接使用第二条 Python 命令。下列两次操作只发现、校验和准备，不启动 LS-PrePost。

```powershell
python -B -m examples.workflows.legacy_box --archive-example --profile compact --output old-example
$old = (Get-ChildItem -LiteralPath old-example\work\jobs -Recurse -File -Filter macro.json).FullName
python -B -m examples.workflows.legacy_box --legacy "$old" --width 7.25 --profile full --output checked
```

安装项目的 `pydyna` 扩展并将 `$exe` 设为本机获准使用的 LS-PrePost 可执行文件路径后，可在新目录生成网格。

```powershell
python -B -m examples.workflows.legacy_box --legacy "$old" --width 7.25 --profile full --native-executable "$exe" --output built
```

- `run_recipe.json` 可以直接作为 MCP 的 `run_recipe` 参数对象，含 `recipe="box_mesh"`、宽高深三个实参。单独调用会得到 `box.k`。它只保存调用参数，不固定未来安装版本，也不负责复制文件。
- `migration.json` 在检查通过后写出，包含输入和内置配方的身份、默认值与实参、两次准备的作业 ID 和程序摘要、文件名映射及是否执行。未指定 `--native-executable` 时两个准备作业不会生成网格。
- 显式执行时，客户端复用 `engineering_request.mesh`，只调用一次已登记的 `box_mesh`，检查返回的配方身份、文件摘要、八个角点和一个实体的节点连接。它保留作业中的 `box.k`，在新输出目录另存完全相同的 `mesh.k`。原模板和已有输出文件均不会被覆盖。

## 迁移边界

旧手册记录的是程序请求。演示用 `create_native_macro` 将其参数保存为旧模板的默认值。旧版 `macro.json` 是本项目生成的 `schema_version=1`、`kind=native_macro` 数值模板。旧工具别名及 `run_recipe` 按授权 JSON 路径执行的接口保持原状。本机四套安装目录中只找到 IDE 设置 JSON。4.13 的七个安装模板和 41 个过滤器见[安装清单](../a08-installation-audit/report.md)，属于另一套合同。

- 仅接受手册中的三行 cfile 原文，含末尾换行。固定高深必须为 3、4，唯一占位参数为 `width`，唯一输出为关键词文件 `mesh.k`，预期八个节点、一个单元。旧默认值和覆盖值分别按内置配方验证，宽度范围为 0.001 至 1000000，沿用原模型单位。不会根据文件名、相似命令或参数顺序推测用途。
- 两个准备作业分别使用 `mesh.k` 和 `box.k`。除保存文件名和换行表示外，渲染后的命令必须逐行相同。附加命令、其他固定尺寸、改名的占位符、重复键、额外依赖、非法数值或不同输出合同都会被拒绝。其他 SCL、Python、多文件模板及 LS-PrePost 原生 `.mac` 不在本例范围内。

## 实测复核

[精简回执](observations.json)来自 `2a14d590cf132060ef9278d535a6fa5f024a17b4` 的干净服务端和单独记录 SHA-256 的客户端。每版先以 compact 和 `--archive-example` 显式运行一次，再将本版保存的 JSON 用 full 和 `--width 7.25` 显式运行一次。启动方式均为 `c= -nographics`。版本取可执行文件的版本资源，安装包名称和路径提示不参与判定。

| LS-PrePost 文件版本 | compact，5 × 3 × 4 | full，7.25 × 3 × 4 |
| --- | --- | --- |
| 4.10.0.1 | 通过 | 通过 |
| 4.11.0.1 | 通过 | 通过 |
| 4.12.0.1 | 通过 | 通过 |
| 4.13.0.1 | 通过 | 通过 |

八组共 16 个准备作业和 8 个内置配方原生作业。复核时逐一比对新旧准备源码、执行程序、原生回显、完成标记、计数、实际产物及同字节副本。底层进程记录为 `unverified`，上层 `run_script` 与 `run_recipe` 均在完成标记和输出合同核查后报告成功。独立读取每份 `mesh.k` 的八个角点并按单元连接顺序核对三组正交边及其余角点，三个边向量的行列式分别为 60、87 个模型体积单位。未执行旧模板、未求解，未验证其他启动方式、交互会话或全部旧模板。
