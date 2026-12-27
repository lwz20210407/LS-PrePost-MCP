# G03 部件选择与网格容差修正后的变形选区编辑复验

从干净提交 e2d2d955d80acf9cccbd96d9871aa30ef209c9cc 重新读取[壳单元选区](../g03-pid-scope/states.json)。在 full 与 compact 两个配置下，分别建立节点集 90011 和壳单元集 90012，沿参考坐标的 X 方向把节点集平移 0.0001。复核 256 行坐标变化，误差控制在 1e-10 内。未选节点和其余卡片保持不变，另存后未发现新增的悬空引用。两次空选区都在写入前拒绝。

[新记录](observations.json)保留 HAT 最初的生成式集合失败。10 次重新识别均返回 partial，10 次单壳宏预览只到 prepared。未启动 LS-PrePost 或求解器。

40 个新作业与此前九轮 360 个作业和 3 个失败探针作业没有重复。与[上一轮](../g03-paired-replay-edit/report.md)相比，18 个受检文件中，operations.py 与 selectors.py 发生变化。本次重放使用显式壳单元 ID，配对集合的请求另见[独立检查](../g03-paired-sets/report.md)。
