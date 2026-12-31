# A09 壳厚与密度联动改参

按零件用户 ID 追踪截面和材料，为每行参数从同一原始平坦 K 文件生成一个独立变体。名义面密度为材料密度乘截面厚度，单位取自命令行的质量和长度标签。结果只是输入参数的算术比较，未计入附加质量、局部厚度覆盖、侵蚀或变形，也未求解。

## 调用

在项目根目录配置完整依赖和 PYTHONPATH。将公开 [Generalized](https://lsdyna.synopsys.com/generalized/) 源模型放在单独目录。将 --output 指向源模型目录以外的新路径，重复调用时沿用原来的所有输入并增加 --resume。

~~~powershell
python -m examples.workflows.shell_design_sweep --model input/generalized.k --parts 1 --mass-unit ton --length-unit mm --cases examples/workflows/shell_design.csv --output study --stop-after 2
python -m examples.workflows.shell_design_sweep --model input/generalized.k --parts 1 --mass-unit ton --length-unit mm --cases examples/workflows/shell_design.csv --output study --resume
~~~

参数表使用 id、thickness、density 三列。ID 以字母开头且不区分大小写，采用十进制数值。输出包括 decks 目录中的模型、summary.csv、comparison.svg、summary.json 和用于恢复的 state.json。程序不会换算单位。--profile full 和默认的 compact 均走 stdio MCP 的 edit_keywords 操作。多组按 CSV 原序串行执行，无并发或求解器调用。

## 适用范围

- 只接受一个平坦文件、普通线性壳、*PART 和 *SECTION_SHELL。目标材料限 *MAT_ELASTIC、*MAT_PLASTIC_KINEMATIC 和 *MAT_PIECEWISE_LINEAR_PLASTICITY 及对应的 TITLE 形式。T1 至 T4 须为统一的正厚度，RO 须为正数，五项都是直接填写的 10 列字段。
- 零件共用同一截面和同一材料时须列全受影响的用户 ID，例如 --parts 1 2。若还有其他零件仅共享其中一个卡片，拒绝整批操作，避免连带改动。
- 对数值不为正、无法精确写回 10 列或两项都未变化的行，保存拒绝原因并继续其他行。表头不符、非法语法或重复案例 ID 在派发前拒绝整张表。任一行失败时命令最终返回非零状态。
- 每个成功作业逐字节检查允许修改的字段以外的区域，包括注释和换行。不会更新旧注释中的尺寸或材料名称。恢复前重新核对源模型、参数表、客户端摘要、作业回执和已发布模型。中断中的作业必须有唯一且匹配的完成回执。输出被改动、作业归属不明或回执不匹配时停止，避免重复派发。

## 真实核查

| 公开模型 | 模式 | 参数行 | 成功 | 预检拒绝 | 恢复时保留 |
|---|---|---:|---:|---:|---:|
| [Generalized](https://lsdyna.synopsys.com/generalized/) | compact | 5 | 5 | 0 | 2 |
| Generalized | full | 5 | 5 | 0 | 无暂停 |
| [Beam](https://lsdyna.synopsys.com/beam-d4/) | compact | 50 | 47 | 3 | 16 |
| [Spotweld III](https://lsdyna.synopsys.com/spotweld-iii/) | full | 5 | 5 | 0 | 无暂停 |

共 62 个不同 MCP 作业。Generalized 两种模式下同一行的 K 文件逐字节相同。Beam 使用 [50 行参数表](matrix50.csv)，第 17 行后暂停。第 13、25、33 行分别为零厚度、负密度和写入时会舍入的厚度，三项在派发前被拒绝。其余行完成且保留已完成的作业 ID 和摘要。全部完成后再次恢复，四批结果均未新增作业。Spotweld III 同时指定共享卡片的零件 1 和 2。Generalized 的单位来自模型注释；另两个模型使用测试指定的 ton 和 mm 标签，仅验证数值和文件一致性。

![50 组名义面密度，缺口为拒绝行](matrix50.svg)

首次原生核对在 4.13 上使用 Generalized 的 compact 五组结果。每组先打开，再保存副本并重开，合计 10 个串行无图形检查进程。前后均观测到 6 个节点和零件 1。核验保存副本与输入逐字节相同，并在主机重读卡片数值。此项未验证重新导出时的字段格式或独立的原生物性数值查询。

[观测摘要](observations.json) 记录来源、输入哈希、字段位置、作业 ID、输出哈希、暂停与重开记录。原始公开模型和本机工作路径不随证据分发。

[扩展重开记录](reopen.json)包含上面的五组，未重复计数。Generalized 五组分别在 4.10、4.11、4.12、4.13 读回。4.13 另核对 Spotweld III 的五组共享卡，以及 Beam 的 g01、g18、g50，覆盖暂停前、恢复后和末行。共 28 组保存重开、56 次独立原生读取。三种模型每次打开的节点数应分别为 6、70、22。原生结果中的部件列表及两次读取的作业身份与参数表、编辑作业、文件和原始回执绑定。
