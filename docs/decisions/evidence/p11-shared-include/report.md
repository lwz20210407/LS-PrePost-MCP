# P11 共享 INCLUDE 修改前的影响范围

工程师准备修改子文件时，先列出哪些主文件会读取它、沿哪条引用链读取、是否重复读取。再按需逐个保存并重开这些模型的副本。本流程不修改源文件。

[客户端](../../../../examples/workflows/include_impact.py)调用现有 Settings.native_keyword_report、Service.model_info 和 Service.save_model。[离线测试](../../../../tests/test_include_impact.py)不启动 LS-PrePost。没有注册新 MCP 工具。

## 运行

在项目根目录用安装了项目的 Python 运行。将 $base 设为本机 plate 输入目录，$preview 和 $run 设为输入目录以外、尚不存在的输出目录，$exe 指向已配置的 LS-PrePost 可执行文件。先运行前三行，检查 plan.json 和可选的 source-context.json。最后一行会实际启动无图形作业。

~~~powershell
$script = "examples/workflows/include_impact.py"
$registry = "docs/decisions/evidence/p11-shared-include/plates.json"
python -B $script --base $base --registry $registry --target includes/plate_properties.k --output $preview --context
python -B $script --base $base --registry $registry --target includes/plate_properties.k --output $run --reviewed "$preview/plan.json" --native-executable $exe
~~~

- 注册表逐项写相对于 base 的主文件路径 path，可选 expected_counts 和 expected_part_ids。使用正斜杠。未声明数量或 Part 集时，save_model 使用原生首次观察作基线。
- 结论只覆盖注册表内所有主文件。其他文件即使在同一目录也不会自动登记，注册范围以外有哪些调用者未知。按路径识别文件，输入应使用独立普通文件和目录，避免大小写别名、硬链接及目录重定向。文件内容一致不等于共享路径。
- 用带目录的相对路径精确选择，单独的文件名须在全部已登记树中唯一。任一已登记树缺文件、路径有歧义、越界或不满足现有预检规则，均中止。paths 中每个数组对应一条从根到目标的路径，line 是关键字行，name_line 是文件名行。搜索目录不计作文件实例。出现次数不能直接换算为网格单元数。
- 预览只说明引用关系。可选 context 按每个根分别列出主机读到的参数与 Part 卡片。它不判定求解器材料语义、实际厚度或实体归属。原生阶段要求与预览的相对路径、树摘要、声明、引用路径一致。仅全部受影响的根通过才生成 verified.json。保留每个根的 result-N.json 供排查。partial、unverified、失败、原始重开被归一化等情况均不得给出整体通过结论。

## 公开案例

[主机复核记录](host.json)保留输入摘要、来源和交叉核对值。路径数组的每个条目依次记录关键字、关键字行、文件名行和相对于 base 的目标路径。原始模型不随仓库分发。

### 共享文件与不同参数

[plate 来源](https://github.com/evtodorov/rfsmodels/tree/HEAD/plate)使用[两个根](plates.json)。按 host.json 中的 SHA-256 核对两个主文件和五个 includes 文件，避免上游 HEAD 变化。两个根第 10 行的同一块 *INCLUDE，分别在第 12、14、16、18、20 行引入相同的配置、边界、曲线、属性和网格文件。逐一查五个文件都命中两个根。

| 案例 | 主文件 | THK1 / THK2 | MAT | 主机读得的 Part 1 / 2 的 MID |
| --- | --- | --- | --- | --- |
| 043 | plate_2_20_20.k | 2 / 2 | 2 | 2 / 2 |
| 072 | plate_1_30_30.k | 3 / 3 | 1 | 1 / 1 |

直接核对了两个主文件第 6 行的参数、属性文件两张 Part 卡的 &mat 和两张壳截面卡的 &thk1、&thk2。独立从 plate_mesh.k 的固定宽度记录核对出 2,546 个不同节点和 2,431 个不同壳单元，引用的节点均存在。Part 1 对应 1,216 个壳，Part 2 对应 1,215 个壳。

[原生记录](native.json)对应目标 includes/plate_properties.k。4.10.11、4.11.3、4.12.0、4.13.4 各执行两棵树的 save_model，共 8 次保存、16 个独立无图形 inspect_model 作业。每次先读只读归一化快照，再从独立副本目录以原名加载主文件。逐份核对复制的 6 个文件、树摘要、原生命令、完成日志与响应。四版两阶段均得到 2,546 个节点、2,431 个单元、Part 集 [1, 2]，原生计数未单独区分单元类型。底层进程层保留 unverified，最终以 inspect_model 回执和 save_model 的四个必需检查共同核验。四版命令日志只要求主文件名和读取完成，4.13 额外核对了各子文件的读取起止记录。

### 同名子件与重复引用

- 使用 [assemblies.json](assemblies.json) 和[原有恢复记录](../i04-transform-batch/recovered-cases.json)中的两个归档，base 设为含 hao_sale__salemerger 和 hao_sale__2bagstrim 的目录。以 mesh_sale.k 查询应拒绝。分别带上目录后只会命中所属根。026 的 hao_sale__2bagstrim/mesh_lag.k 在 mesh.k 第 11 行和第 16 行经不同关键字两次引入。
- 066 的 hao_sale__salemerger/mesh_sale.k 只有一条路径。mesh.k 第 6 行为 *INCLUDE_TRANSFORM，文件名后的四行空白，不据前面的旋转声明推断实际旋转。历史四版读取均为 306 节点、294 单元、Part 3，*SET_NODE_GENERAL 1001 引用的 ALE_STRUCTURED_MESH 2 未解析，保存证据仍为 partial。本次对 066、026 仅复核引用与历史状态。
- 使用 [official.json](official.json) 和 host.json 中各官方来源的归档，按登记路径组织输入。basics-cylinder-flow-fsi、dam5、dam6、slam3、strong-fsi、aerofsi2 的 mesh_struc.k 六份摘要均不同。裸名拒绝，逐项给出完整相对路径（例如 dam5/input/mesh_struc.k）只命中对应主文件，另外五个根未到达该路径。这六例本轮只做主机验证。
