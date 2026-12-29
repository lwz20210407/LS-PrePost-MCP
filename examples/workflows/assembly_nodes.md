# 从变换装配中选节点并另存集合

[示例装配](../native/include_transform/main.k)把同一份 [plate.k](../native/include_transform/plate.k) 加载两次。若在子文件里选 1 到 4 号节点，无法指定其中一次装配。这个流程先让 LS-PrePost 读出装配后的用户编号和坐标，再把同一个选择条件交给 MCP 的 `query_entities` 和 `create_entities`。

在仓库根目录使用已安装完整依赖的 Python，准备支持内嵌 Python 的 LS-PrePost 可执行文件。每次使用新的工作目录，命令会串行启动五次无图形界面的原生读取。

```powershell
python -B -m examples.workflows.assembly_nodes --run-native --executable "$env:LSPP_EXECUTABLE" --work "$env:TEMP\instance-box"
```

默认的空间盒选中平移实例的节点 101 至 104。改用 compact 入口可以直接给出旋转实例中的两个节点。

```powershell
python -B -m examples.workflows.assembly_nodes --run-native --executable "$env:LSPP_EXECUTABLE" --profile compact --work "$env:TEMP\instance-ids" --selector '{"entity_type":"node","predicate":{"kind":"ids","ids":[204,202]}}' --sid 901
```

## 检查结果

成功后打开工作目录中的 `selection.json`。其中 `main` 指向带新集合的装配副本，`include` 指向可单独使用的 `assembly-nodes.k`。后者只含一张 `*SET_NODE_LIST` 卡。使用完整副本时请保留同目录的子文件。源文件和共享模板保持原样。

1. `save_model` 另存并原生重开原装配。用 `list_nodes` 读取完整节点页，按原生顺序核对编号和坐标摘要。
2. 在独立的节点投影中按原条件查询和建集，再将写出的每个成员与原生实例逐个比对。
3. 只在工作副本的主文件末尾增加普通 `*INCLUDE`。另存并重开副本，比较节点编号、坐标、单元连接和部件归属四组原生摘要。用重开副本中的集合文件和原生节点表按集合编号回查，核对成员及坐标。

原生读取负责验证装配网格。集合成员来自对重开副本关键字的回读。若没有生成 `selection.json`，工作目录中的中间文件只用于定位失败原因。

## 适用范围

可用 `--model` 指定自有装配。当前支持短字段的 `*KEYWORD` 主文件和同目录下直接引用的 `*INCLUDE_TRANSFORM` 子文件。文件名仅使用英文字母、数字、点、下划线和连字符，扩展名为 `.k`。为避免集合编号冲突，已含集合的模型暂不接收。原生装配检查只覆盖壳与实体单元。仅支持参考坐标下的节点编号或空间盒，整模最多 10000 个节点，每次选取 1 到 1000 个节点。节点投影只用于选区验证，不能作为分析模型。
