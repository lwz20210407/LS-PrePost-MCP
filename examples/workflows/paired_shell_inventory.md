# Q01 显式配对壳网格与末态清单

把单文件壳模型与对应的 d3plot 主文件显式传给已有的配对流程。输出目录必须是两个输入目录以外的新目录。下例在项目根目录运行，使用已安装 PyDYNA、LASSO 2.0.4 和 MCP 依赖的 Python 环境。

~~~powershell
$env:PYTHONPATH="$PWD\src;$PWD"
python -B -m examples.workflows.paired_part_inventory D:\case\mesh.k D:\case\d3plot D:\out\shell01 --profile compact
~~~

可将配置切换到 full。壳流程只读文件，拒绝 `--native-executable`。已支持的实体流程保留原调用方式。

在 `summary.json` 中先看 `reader_status` 和 `reader_part_id_scope`。结果缺少用户部件号时，读取状态保持 partial。`unconfirmed_title_labels` 只记录未确认的标题编号。核验全部节点、参考坐标、壳单元编号、有序角点及顺序部件归属后，`last_state.parts` 才按关键字 PID 列出 `active_eids` 和 `deleted_eids`。state 从 1 开始，时间单位沿用结果文件。`declarations` 保留关键字文件摘要、卡片起始行和显式材料、截面参数，无法据此确认求解时实际采用的材料。流程不会修改结果文件或启用结果侧的 PID 筛选。

支持标准单文件、单网格、纯壳模型，采用 `*MAT_ELASTIC` 的 MID、RO、E、PR 四项及 `*SECTION_SHELL` 的 SECID、ELFORM=2 和四个正厚度。每个部件都要有单元，PID 从 1 连续编号。四边形要求四个不同角点。三角形的关键字 N4 必须显式为 0 或 N3，结果中须重复第三个角点。标题文本按集合及出现次数核对，标题编号和排列不参与归属判定。

仅接受经典小端三维顺序编号布局，需有正 NSORT、完整标题、末态单元删除记录及 1 至 100 个壳积分层。节点、壳单元分别不超过 20 万，部件不超过 1 万，状态不超过 10 万。拒绝混合单元、包含文件、参数化网格、自适应网格、额外卡片和缺失的声明。末态以两种索引方式读取，对照存活单元编号。任一核验失败时不生成 `summary.json`。

开发示例可运行 `python -B -m pytest -q tests/test_paired_shell_inventory.py`。合成样例含一个四边形和一个三角形，末态 PID 1 的 501 存活，PID 2 的 305 删除，标题编号 17 和 83 保持未确认。
