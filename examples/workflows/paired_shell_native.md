# Q01 壳单元部件清单的原生试验

先阅读[壳网格配对条件](paired_shell_inventory.md)。这个独立入口只比较一份关键字和与其匹配的 d3plot 文件族。原来的配对入口保持只读壳流程。以下命令从项目根目录执行，使用已装好项目依赖、PyDYNA 和 LASSO 2.0.4 的 Python。每次使用输入目录之外的新输出目录。

~~~powershell
$env:PYTHONPATH="$PWD\src;$PWD"
python -B -m examples.workflows.paired_shell_native D:\case\mesh.k D:\case\d3plot D:\checks\dry01 --profile compact --dry-run
~~~

预检成功后，`summary.json` 中 status 为 `reader_only`，`native_run` 为 false。检查节点、参考坐标、壳 EID、有序角点、顺序部件归属、标题文本集合及末态存活 EID。结果侧的标题编号仍未确认，`reader_status` 保留 `partial`。预检不会启动 LS-PrePost。

仅供验收人员按顺序执行的试验命令如下。提前准备该安装的临时初始化配置副本，将 EXE413 指向经过核对的 4.13.0.1 可执行文件。可选择 full 或 compact。不要并行执行。

~~~powershell
$env:LSPP_CONFIG_SOURCE='D:\checks\conf413\lsppconf'
python -B -m examples.workflows.paired_shell_native D:\case\mesh.k D:\case\d3plot D:\checks\trial01 --profile compact --native-executable $env:EXE413
~~~

仅接受指定摘要的 Windows 4.13.0.1、嵌入式 Python 3.10、单一壳网格、最多各 2 万个节点和壳、8 位以内的正整数编号和不超过 32 MiB 的关键字。保留[预检](paired_shell_inventory.md)的全部限制。混合网格、梁、实体、厚壳、其他版本、已有图形会话和求解器不在范围内。

先单独读取关键字登记表，核对每个部件的标题、单元集合及全部参考几何。通过后再以独立的无图形进程读取 d3plot，另核对全时轴及末态活动单元。原生编号和顺序均来自当前模型。三角形允许返回三个角点，或第四项为零或第三个角点的四项形式。角点次序不得旋转或翻转。存活数量相同但 EID 不同也会拒绝。标题编号不替代用户 PID，材料与截面只保留关键字声明来源。

两次核验均成功才生成 status 为 `compared` 的 `summary.json`。失败时查看终端错误和 `work/jobs` 中的命令、日志及登记表，保留原始目录，停止后续试验。不要用旧数据补齐缺失的字段。该组合目前仅做过离线开发测试，尚无原生验收结论。
