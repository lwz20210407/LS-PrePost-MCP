# P01　Bolt A 的 Keyword Manager 原生计数

Windows 版 LS-PrePost 的窗口横幅为 4.13.4，可执行文件版本为 4.13.0.1。在 [Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip) 原始四文件树上，Keyword Manager 的五类计数及明细与[主机清单](../p01-contact/geometry.json)一致。DataCenter 另行确认节点、单元总数、三种单元数量及有效部件号 10、20、100。

| 类别 | 窗口总数 | Keyword Manager 展开行 |
|---|---|---|
| PART | 3 | PART 2，CONTACT 1 |
| MAT | 3 | 003-PLASTIC_KINEMATIC 2，100-SPOTWELD 1 |
| SECTION | 3 | BEAM 1，SHELL 1，SOLID 1 |
| SET | 8 | BEAM 1，NODE_LIST 4，PART_LIST 3 |
| ELEMENT | 1,341 | BEAM 1，SHELL 556，SOLID 784 |
| NODE | 1,946 | NODE 1,946 |
| INCLUDE | 3 | INCLUDE 3 |

比较使用[清单客户端](../../../../examples/workflows/model_inventory.py)原有 compact 作业的 `global_inventory` 与 `query_entities` 结果。这份清单用 `KeywordDeck.get` 补充 `*PART_CONTACT`，原来的 `model_info` 部件表仅列两个普通部件。集合中的四个 `*SET_NODE_LIST_TITLE` 在窗口中计入 NODE_LIST。三个 INCLUDE 引用对应四份输入文件，两级相对路径和文件摘要见[记录](observations.json)。未把物理部件数当成关键字标题数。

## 现场读回和复核

1. 按清单中的文件摘要检查源文件，逐字节复制到独立目录。保留归档内的原版权声明。用私有配置和未切换到前台的独立 Windows 桌面启动新进程。原生脚本先核对进程、模型路径和计数。
2. 通过 [FEM → Model and Part → Keyword Manager](https://ansyshelp.ansys.com/public/Views/Secured/corp/v252/en/lsdyna_prepost/lspp_ug_gentools_keyword_edit.html) 打开面板。在 Model 范围内先看折叠列表，再选 ExpandAll。只读取该进程的对话框。UI Automation 能确认所属窗口和树控件，不能读取 wx 自绘表格中的行内容。逐页查看对话框截图并手工转录 17 个分组和 46 条子项，检查各组求和及表中类别。其余分组保留原始转录，未逐项与主机比较。
3. 首次探查确认树控件。第二次在折叠视图记录 2 页，在展开视图记录 6 页，相邻页重叠。前两次由退出命令文件关闭，均记录设置当前目录失败的 267 诊断，退出码为零。第三次直接发送 `exit`，未见这条诊断，8 页截图的 SHA-256 与第二次逐页相等。每次都核对四份输入文件及配置源未变。探查与两次正式读取均为独立进程。
4. 主机与窗口分别来自记录中的不同源码快照。旧主机记录保留了采集时的范围声明。此处只补充同一四文件模型的原生窗口读回。私有大模型耗时、其他构建、原生材料参数、求解和配置目录的全量监控均未覆盖。原图、界面脚本及本机日志保存在仓库外。

无图形环境可运行 `python -B -m pytest -q tests/test_keyword_manager_evidence.py` 核对转录一致性和历史清单。该测试不会打开 LS-PrePost。

## 直接从 MCP 读取螺栓部件

在干净提交 `187dbbd` 上，`model_info` 已能直接列出 10、20、100 三个部件。螺栓是 `bolted_connection_a.k` 第 181 行的 `*PART_CONTACT`，其材料号和截面号均为 100。若模型中还含普通部件，清单会按源文件顺序分别列出，客户端无需重复补读。历史结果仍保留原始来源。

[双配置实测](direct-parts.json)使用与上方窗口记录逐文件摘要相同的四个输入。full 和 compact 分别发出一次 stdio MCP 查询，返回的模型数据相同。两次均核对了五类计数、三条 INCLUDE 引用的父文件与行号、层级和读取前后的输入摘要。此次沿用了 4.13 的窗口转录，未重开窗口。私有大模型的性能验证仍待完成。
