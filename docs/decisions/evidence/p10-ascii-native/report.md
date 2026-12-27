# P10　34 类 ASCII 数据库选项的原生往返

[工作流](../../../../examples/workflows/output_databases.py)用 [PyDYNA 的公开实体频响模型](https://github.com/ansys/pydyna/blob/3286c93226b37541105d5cf385aca45f7ab67f29/tests/testfiles/standard/nvh/frf_solid.k)测试已有卡的更新和新卡的插入。该模型有 440 个节点、252 个实体单元、部件 4 和 5。用户必须显式传入 `mm-t-s` 作为本示例的单位约定，不根据模型数值自动判断或换算。

从本地配方声明取得带版本摘要的 `model:control-output`，通过一次 MCP `run_recipe` 提交六组显式参数。写入 39 张卡，逐一检查调用者给出的 74 个字段。原始文件中的终止、能量、d3plot、GLSTAT 和 MATSUM 在原位更新，另插入其余 34 张卡。未执行 LS-DYNA，也未用本次测试判断此频响模型是否适合下列时间步和控制参数。

| 卡或卡组 | 显式输入 | 字段数 |
|---|---|---|
| CONTROL_TERMINATION | ENDTIM 5 × 10⁻⁵ s | 1 |
| CONTROL_TIMESTEP | TSSFAC 0.9 | 1 |
| CONTROL_HOURGLASS | IHQ 1，QH 0.03 | 2 |
| CONTROL_ENERGY | HGEN 1 | 1 |
| DATABASE_BINARY_D3PLOT | DT 10⁻⁶ s | 1 |
| 34 个 DATABASE 选项 | 每项 DT 10⁻⁷ s，BINARY 1 | 68 |

各类数据库都按完整关键字名独立回读，未依赖文件排列顺序。具体清单见[记录](observations.json)的 `parameters.ascii.names`。测试覆盖库卡的参数传递，不代表所有选项都会在该模型中生成相应求解输出。

## 导出差异和独立核验

4.13.0.1 full 与 4.14.0.1 compact 的首轮原样保存字节一致。另行原生导出时，通用引用检查指出两个待确认的截面引用及两个未检查块。两版均按初始严格条件拒绝，记录保留。后续对固定模型补充独立核验，原始 AST 的诊断仍保存在报告中。

* 两个 SECTION_SOLID 标题在导出时合并为一个标题下的两条完整记录。按 10 列定宽读取每个字段，SECID 仍为 1 和 2，ELFORM 都为 18。部件 4 指向截面和材料 1，部件 5 指向截面和材料 2。
* CONTROL_IMPLICIT_SOLUTION 的第四行末尾多出 KSSIZE 10。原本四行的 29 个既有字段全部保持。附加值仅作为本次观察记录，未推断求解器默认语义。
* 74 个显式字段完全相符。单元与节点 ID、部件号和有序连接都保持。940 个坐标分量的文本数值有变化，最大绝对差约 5.86 × 10⁻⁵。按该输入坐标范围，先转 binary32 再写为七位有效数字可以逐项重现。归档时用固定列读取、标准库 `struct` 和 `Decimal` 独立核验。

两轮每版均执行三个无图形作业。原生先读取编辑后的模型，再从原样保存目录重开，最后独立导出新文件。两版第二轮返回 `native_export_with_precision_change`。需要完整保留原文时使用保存目录中的原始文件。

## 复现

从安装了 pydyna 的项目根目录执行。指定原件及新输出目录，为每个版本准备对应的配置源。

```powershell
python -B -m examples.workflows.output_databases "$source" --units mm-t-s --output .\database-host
python -B -m examples.workflows.output_databases "$source" --units mm-t-s --profile full --output .\database-413 --native-executable "$exe413"
python -B -m examples.workflows.output_databases "$source" --units mm-t-s --profile compact --output .\database-414 --native-executable "$exe414"
```
