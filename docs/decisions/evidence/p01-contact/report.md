# P01　按材料和截面追查螺栓所在的部件与集合

[公开 Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip) 是已登记的 `include_contact`。它包含四个文件、三条 INCLUDE 边。`model_info` 的引用统计识别了三个部件，部件表只列出两个普通 `*PART`。第三个是 `*PART_CONTACT`，在这里定义螺栓。默认几何查询现在支持这个部件和普通梁端点，详见文末复验。

[清单示例](../../../../examples/workflows/model_inventory.py) 增加显式 `--links-only`。它先通过 stdio MCP 调用一次 `model_info`，再用同一个关键字引擎在原目录范围内复读源树，核对文件摘要、INCLUDE 边和原始响应，借助 `KeywordDeck.get` 补读接触部件。两路共享解析引擎。报告逐项注明来源，保留整模声明表，并单列过滤后的部件、关联材料与截面、所属显式部件集和单元数。此模式没有调用 `query_entities`，所以相应计时和作业收据均为空。原清单的 `mesh_checked=false` 保持原义，客户端另外执行了含网格的引用检查。

## 原文与运行结果

[脱敏记录](observations.json) 列出了源树、逐文件摘要、字段所在行、命令参数、实际返回的摘要与时间。单独按 `bolted_connection_a.k` 固定列核验了第 153、167、185 行的 PID、SECID、MID，材料和截面定义首字段，部件集清单第 54、62、70 行，以及下表范围内全部单元的 EID 和 PID。行号从 1 起算。三类 ID 在此例碰巧相同。[合成用例](../../../../tests/test_model_inventory.py) 另以 PID 37、MID 46 和 SECID 81 检查串号。

| 部件 | 材料 | 截面 | 部件集 | 源文件单元数据行及数量 |
|---|---|---|---|---|
| 10 | 10 PLASTIC_KINEMATIC | 10 SOLID | 10001 | 243–1026，784 个实体 |
| 20 | 20 PLASTIC_KINEMATIC | 20 SHELL | 10001 | 1029–1584，556 个壳 |
| 100 | 100 SPOTWELD | 100 BEAM | 10013、10100 | 1587，1 个梁，EID 1000000 |

- compact 无过滤返回三部件共 1,341 个单元。full 三个条件取交集只返回螺栓。两个进程的原始清单摘要一致，`model_info` 耗时分别为 11.22 和 17.03 秒。摘要含本地绝对路径，完整报告还含计时，换机复核应比较输入摘要与业务字段。
- 指定 PID 100 且 MID 10 得到空交集，退出码 1，未发布 `inventory.json`。重复、缺失及无法核实的引用，未覆盖的部件或单元类型，跨类型截面，超出八列的部件集均拒绝。选区外的错误同样阻止发布。
- [既有 P11 四版结果](../p11-cp936/report.md) 对同一树的部件号和单元总数提供原生旁证。它没有给出逐部件的材料、截面、集合或单元归属。本次为 L1 主机验证，未启动 LS-PrePost，未完成 Keyword Manager 对照，也不判断接触行为、几何范围或物理有效性。P01 保持部分完成。

## 复核

采集时使用 Windows、Python 3.11.15、mcp 1.30.0、ansys-dyna-core 0.12.1。服务端从有暂存更改的工作树启动，独立客户端从临时目录导入。记录中列出实际 HEAD、相对于 `755d6a7` 的三个 src 模块差异和客户端文件摘要。这批数据不属于干净提交的验收。前一版[大模型计时](../p01-scale/report.md)保留原测量对象。

在项目根目录将 `LSPP_CORPUS_DIR` 指向已核对的语料根目录，`$work` 指向临时输出目录。每项使用全新目录。若已设置 `LSPP_ALLOWED_ROOTS`，应包括输入目录。仅支持普通、不重复、无变换的相对 INCLUDE，标准壳、实体、梁和显式部件列表。输出的部件集号不包括接触消费者的反向追踪。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
$deck = Join-Path $env:LSPP_CORPUS_DIR "public-keyword/lsdyna-ansys-com/2022_12__Bolt_A_Explicit/Bolt_A_Explicit/mainboltaexpl.k"
python -B -m examples.workflows.model_inventory --model $deck --links-only --profile compact --output "$work/all"
python -B -m examples.workflows.model_inventory --model $deck --links-only --profile full --pid 100 --mid 100 --secid 100 --output "$work/bolt"
python -B -m examples.workflows.model_inventory --model $deck --links-only --profile compact --pid 100 --mid 10 --output "$work/empty"
python -B -m pytest -q tests/test_model_inventory.py tests/test_contact_inventory_evidence.py
```

[证据测试](../../../../tests/test_contact_inventory_evidence.py)只核对脱敏记录与既有原生总数。输入模型、运行日志、机器标识和绝对路径均不入库。

## 含梁几何查询复验

省略 `--links-only` 后，清单示例调用 `query_entities` 查询部件。该入口在同一份已加载的模型上读取 `*PART_CONTACT`，将普通 `*ELEMENT_BEAM` 的 N1 和 N2 计入几何范围。N3 方向节点、截面厚度和非标准梁选项不在该范围内。报告把几何查询与集合归属分别保存为 `selection.parts` 和 `selection.source_links`。后者没有执行几何验证。直接调用 `model_info` 仍有上述部件表限制。

[两种入口的复验记录](geometry.json)使用与前述验证完全相同的四份输入。两个过程都未过滤部件，返回相同的部件、材料、截面、单元数和包围盒。部件 10 使用 1,326 个节点，部件 20 使用 617 个节点，部件 100 使用两个梁端点。部件节点数不可直接相加推断整模节点数。本次通过主机复查源文件和两个 MCP 操作，未启动 LS-PrePost，未比对 Keyword Manager。

```powershell
foreach ($profile in 'compact','full') {
    python -B -m examples.workflows.model_inventory --model $deck --profile $profile --output "$work/geometry-$profile"
}
```
