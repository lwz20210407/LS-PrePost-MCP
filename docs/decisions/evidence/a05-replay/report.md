# A05 · 单块宏回放与选择核验

[示例程序](../../../../examples/workflows/native_macro_replay.py)从[三个已审阅的块](../../../../examples/native/macro_pick/pick.mac)中按名选一个。主机只改参数默认值，完整保留块边界、拾取后缀、参数引用及导出文件名。LS-PrePost 通过 `openc command "replay.mac" nodialog` 读取它。这个入口按命令文件执行。宏面板的按名 Exec、会话、暂停和交互拾取均未验收。

## 先预览，再执行

```text
python -m examples.workflows.native_macro_replay --model examples/native/macro_pick/plate.k --macro pick_node --entity-id 79 --output <new-preview>
python -m examples.workflows.native_macro_replay --model examples/native/macro_pick/plate.k --macro pick_node --entity-id 79 --output <new-run> --native-executable <exe> --launch-mode c
```

第一步生成单块和准备作业。第二步在新目录中重新准备并执行。可用 `pick_shell` 选一个壳，或用 `shells_of_part` 选指定部件的壳。需要对应的扁平 keyword，禁止 INCLUDE。壳和部件复查需要可选 PyDyna。程序先核对模板摘要、依赖、命令与输入快照。启动后核实初始选择为空、返回码、作业身份、选择文件和用户 ID。最后独立重读 `picked.k`，比较节点集合、坐标及待选对象。导出文件包含模型，选择结果另看 `selection.txt`。不声称其他关键字逐卡等价。仅运行可信模型和这里固定的模板。

## 为什么保留两条路径

[Ansys 的命令行说明](https://ansyshelp.ansys.com/public/Views/Secured/corp/v271/en/lsdyna_prepost/lspp_ug_cmd_index_cmd_line.html)把 `m=` 列为加载入口。[LSTC 的宏示例](https://lsdyna.ansys.com/wp-content/uploads/attachments/Wynn.pdf#page=19)把装载、选择与执行分为多个操作。对照既有 `run_script(channel="macro")` 的展开回放，新增示例保留原参数给引擎解释。两个结果都不能证明触发了面板的 Exec。

[4.13 的 20 项对照](controls.json)在四节点小板上记录了执行前后回执。单独 `m=` 只有起止回执，既没有选中目标也没有导出。命令文件回放双块时按文件顺序产生两份导出，正序最后选 137，反序最后选 79。删去块标记的普通命令也能产生相同末选。单块中把参数从 79 改为 137 后读回选择也相应改变。因此拒绝盲目回放原始多块文件。参数化节点导出、曲线与力等公开材料只能用作任务线索，需另有可合法运行的原件及配套模型才能计入五个真实教程宏。

## 复查六个公开输入

使用[模型清单](../a08-measurements/models.json)逐一核对下载与解压 SHA-256。对六例执行节点选择，对含壳的 contact-friction-i、example-01、example-26 另核对指定壳和部件内所有壳。节点 ID、壳 ID 与部件 ID 分别取 node.id、part_element.id、chosen_part。每版 12 组输入，分别使用 `c= -nographics`、`runc=` 串行执行。[96 项回放](runs.csv)全部通过，三个部件分别读回 72、16、4000 个壳。用户 ID 排序后以英文逗号连接为十进制 ASCII，无末尾换行，计算选集 SHA-256。保留提交给引擎的单块与导出模型摘要、原生作业编号。4.10 与 4.11 以文件版本字符串标识，固定资源版本均为 4.9.0.1。这里统计真实输入的回放次数，教程宏通过数没有增加。

[离线回归](../../../../tests/test_native_macro_replay.py)还会替换输入、依赖、实体列表、导出内容和进程结果。任何一项不符均须中止。
