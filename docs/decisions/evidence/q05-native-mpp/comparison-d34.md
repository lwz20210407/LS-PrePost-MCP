# Q05 部件和全局时程的复验

[本轮结果](observations-d34.json)对[前一轮](observations-d33.json)在五版程序上重新执行 24 个 MCP 时程请求，包含 26 个原生进程。独立重读 LSDA 的时间、分量、编号和分片归属，核实 46 条曲线的 40,828 个点。最大时间及数值误差均为零。两轮的主机和原生 CSV 摘要逐份相同，140 个作业编号互不重复。单文件和分片输入不是同工况配对。

使用干净提交 c7e5663c553718f81328e42108cf388ac7cf07bf。绑定的代码中，本次变化涉及 core/contracts.py、domain/results/lasso_backend.py、domain/results/mpp_shards.py、server.py。所有作业按版本逐一运行，原生进程状态原样保留。先前结果和原始对照记录继续独立存档，未运行求解器。
