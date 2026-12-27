# G03 变形选区驱动的建集和平移复验

在干净提交 `b946e7b515ffe656b47f4b25f36d8f148b241640` 上，按[本轮重新读取的壳片选区](../g03-segment-scope/states.json)逐案执行 full 和 compact。P04 建立节点集 90011 和壳集 90012，P08 按节点集将参考 X 坐标增加 0.0001。复核 256 行变化，绝对误差上限为 1e-10，未选节点和其余卡片不变。另存后读回没有发现新增悬空引用。两次空选区均在编辑前拒绝。

[本轮记录](observations.json)保留 HAT 生成式集合的原始失败和 10 项识别的部分返回。10 次 A05 单壳预览均止于 prepared。本次没有启动 LS-PrePost 或求解器。

40 个新作业与此前七轮的 280 个作业及 3 个失败探针作业无重复。18 项绑定源码中，`selector_states.py`、`domain/model/operations.py`、`domain/model/selectors.py` 和 `model_target_tools.py` 相对[上轮实测](../g03-feature-predicate-edit/report.md)有变动。复核命令为 `python -m pytest -q tests/test_feature_angle_edit_receipts.py`。
