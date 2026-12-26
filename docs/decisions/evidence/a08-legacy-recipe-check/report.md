# A08 旧 JSON 与内置配方的准备结果对照

用户已有旧版数值模板时，可以检查仓库内是否有源文本及输出合同相同的已登记配方。以下命令在项目根目录运行，输出目录须为新目录。示例通过兼容名 `create_native_macro` 在自己的工作区创建 JSON 文件，宽度默认值 5 与内置 `box_mesh` 的默认值 2 不同。

```powershell
python -B -m examples.workflows.legacy_recipe_check --demo --profile compact --output legacy-box
$old = (Get-ChildItem -LiteralPath legacy-box -Recurse -File -Filter macro.json).FullName
python -B -m examples.workflows.legacy_recipe_check --legacy "$old" --recipe box_mesh --profile full --output checked-box
```

也可将 `--legacy` 指向自己信任的旧 `macro.json`，通过 `--parameters` 提供 JSON 数值覆盖项。输出 `comparison.json` 中的 `parameters` 是需传给目标配方的全部实参。直接省略参数可能改变模型尺寸。旧文件保持原样。

- 仅接受可精确匹配自带配方源码的独立 cfile 或 SCL 模板。拒绝附带依赖、重复键、非数值、未声明参数、源文本差异、输出文件与期望计数差异。还须满足目标配方的完整参数约束。其他旧文件仍可使用原有兼容入口，不自动转换。
- 真实 stdio MCP 通过 `find_recipe` 核对目标。演示分支还检查旧 JSON 仅在候选列表出现且未获得已验证身份。两次 `prepare_native_program` 分别采用旧参数插值和新配方渲染，检查两个不同作业的程序文件、SHA-256 及输出合同。
- [精简记录](observations.json) 包含 full 和 compact 下的三次对照，共 12 份准备作业。盒体 5 × 3 × 4 与 5 × 7.5 × 4 的程序散列不同。节点测距模板将旧默认起终点 1、2 覆盖为 1、3。该项只比对程序，未读取模型或测量实际距离。旧测距 JSON 由仓库 `node_distance` 模板源、其输出合同及上述默认参数经 `create_native_macro` 生成。
- 另用离线单测分别进入 `run_native_macro`、`run_recipe(JSON)`、`run_recipe(ID)` 三条真实准备路径，在执行边界停止并比较结果。不授予旧模板 T2 身份，不推断本机原生支持。未启动 LS-PrePost。兼容期见 [ADR 0007](../../0007-recipes.md)。

```powershell
python -B -m pytest -q tests/test_legacy_recipe_check.py
```
