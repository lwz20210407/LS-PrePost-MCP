# Q01 默认时间核对的复验

[新记录](time-d34.json)沿用[上轮五组样本和判据](time-d33.json)。在五个版本的默认入口调用 result_info，启用 native_check，省略 native_scope。逐项重读 20,635 对时间，原生输出与主机均满足既有容差，时间向量、部件清单和身份判据与上轮一致。15 项完整成功。穿板及仅保留标题序号的长时序仍缺部件号，十项保留为部分成功。两次共 100 个作业编号互不重复。

使用干净提交 c7e5663c553718f81328e42108cf388ac7cf07bf。绑定的代码中，本次变化涉及 core/contracts.py、domain/results/lasso_backend.py、domain/results/mpp_shards.py、result_overview.py。所有作业按版本逐一运行，原生进程状态原样保留。先前结果和原始对照记录继续独立存档，未运行求解器。
