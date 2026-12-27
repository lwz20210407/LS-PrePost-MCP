# G03 变形选区的建集和平移复验

在干净提交 `8efc07c5290709cfabffbe11b0b29e7fccf75ac0` 上，使用 [D33 重读的壳片查询](../g03-feature-predicate/states.json) 对照[上次主机回执](../g03-feature-angle-edit-part-scope/observations.json)。输入来自 Bolt B、PILLARS 和 HAT。full 和 compact 各读取六组变形区，先核对选区摘要、实体号、部件、场量、时程和上游作业编号，再操作副本。这里沿用显式 ID 工作流，独立的[类型化特征角查询](../g03-feature-predicate/direct.json)用来核对选区的一致性。

每种模式有五组非空选区。P04 写入节点集 90011 和壳集 90012，P08 按节点集把参考 X 坐标增加 0.0001。两种模式共对照 256 行节点变化，绝对误差上限 1e-10，所有未选节点与其余卡片保持不变。重读校对没有发现新增悬空引用。两份空选区都被拒绝，没有产生编辑作业。10 次实体识别保留缺失材料或截面的部分返回，10 次 A05 单壳预览只达到 prepared。另见[单独版本的 4.13 原生拾取](../g03-native-shell-pick/report.md)。

[本轮记录](observations.json)保留 HAT 生成式集合的原始失败。40 个新作业编号与此前六轮 240 个作业和 3 个失败探针作业互不重复。对照 1,143 份执行源码，18 项绑定来源中有变更的是 `domain/model/selectors.py` 和 `result_entities.py`。本轮没有启动 LS-PrePost 或求解器。
