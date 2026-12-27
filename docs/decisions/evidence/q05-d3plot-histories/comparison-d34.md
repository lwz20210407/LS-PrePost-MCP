# Q05 节点、实体和壳单元的时程复验

[本轮结果](observations-d34.json)重新执行了[上轮原生测例](observations.json)。五个版本分别检查六种时程请求。25 项通过，独立检查了 50 份主机 CSV 和 530 个样点。每个版本把第三存储点与中层错误配对均产生 12 个冲突值，五次都按预期拒绝且未交付主机曲线。复核两轮 120 个不同作业，数值、采样口径、时序及拒绝原因一致。

使用干净提交 c7e5663c553718f81328e42108cf388ac7cf07bf。绑定的代码中，本次变化涉及 core/contracts.py、domain/results/lasso_backend.py、domain/results/mpp_shards.py、server.py。所有作业按版本逐一运行，原生进程状态原样保留。先前结果和原始对照记录继续独立存档，未运行求解器。
