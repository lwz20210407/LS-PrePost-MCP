# A05.3 从实体集和部件选择中绑定宏参数

在提交 `fa95be45cdcd25868549bc2e7f4ec1ce3fc82162` 的同一套程序上，LS-PrePost 4.10、4.11、4.12、4.13、4.14 各运行以下四组批处理。20 次的原生选择编号全部符合预期。4.13 的两次 Bolt B 运行来自原始记录，其余 18 次为补测。[核查记录](observations.json)分列两批，另有四次只准备程序的主机对照。

| 模型 | stdio 入口 | 传给宏的查询 | 读回的实体单元用户编号 |
| --- | --- | --- | --- |
| [混合模型](../../../../examples/native/macro_pick/core.k) | full | 集合 8703 的唯一实体 106，绑定 `Cell(e)` | 106 |
| 混合模型 | compact | 部件 10，绑定 `Core(p)` | 101、106 |
| [Bolt B 展开副本](../a05-mixed-picks/report.md) | full | 集合 8703 的唯一实体 100000，绑定 `Cell(e)` | 100000 |
| Bolt B 展开副本 | compact | 部件 10，绑定 `Core(p)` | 100000 至 100783，共 784 个 |

## 从查询到选中编号

[工作流](../../../../examples/workflows/mcp_macro_replay.py)先运行 `query_entities`，要求恰有一个参考构形实体且无警告。随后把作业号交给 `prepare_native_program`，在[双块宏](../../../../examples/native/macro_pick/solid.mac)中按名选出 `check_solid` 或 `check_core`。核对绑定模型的路径、摘要、参数用户编号和类型后，将产出的单块宏逐字节作为命令文件依赖再次准备。最后由 `execute_native_program` 以 `c= -nographics` 执行。原生引擎状态为 `unverified`，只有输出与计数校验通过后，程序执行作业才返回 `succeeded`。

每次都在选择前确认选择数为零，导出后直接读取 SCL 的选择数和用户编号。实体参数在原生回显中保留了 `(e)`，部件参数的回显只含编号 10。每份回显都与实际选中编号交叉核对。混合模型中，实体 106 和相邻部件 15 的实体 117 共用四个节点。按部件选取时，117 和壳 201 都未入选。输入文件的两行实体次序为 106、101，实测选择回执次序为 101、106。

## 导出核查与限制

- 独立从输入和导出读取节点坐标、单元编号、部件编号、连接顺序及部件关联的截面号和材料号。混合模型的 16 个节点、3 个实体和 1 个壳全部一致。Bolt B 的 2,126 个节点、784 个实体、648 个壳、70 根梁和 7 个部件也全部一致。梁检查包括方向节点。两组坐标分量最大绝对误差均为零。每个版本的同一模型去掉导出文件头两行并统一换行后，两次导出正文的摘要相同。
- 集合 8703 在输入中使用 `*SET_SOLID_LIST`，原生另存时可写成 `*SET_SOLID`。按编号与成员复核。Bolt B 也核对了另三个新增集合。该展开副本每次均有两条缺字段警告，分别指向第 3789 行的 `*CONTACT_FORCE_TRANSDUCER_PENALTY` 和第 3799 行的 `*CONTROL_TIMESTEP`。本次未验证模型的求解等价性。混合模型没有这两条警告。
- 4.10 和 4.11 的文件版本字符串分别为 4.10.0.1、4.11.0.1，固定字段均为 4.9.0.1。所有作业使用独立进程工作目录和临时配置，进程时间无交叠。92 个作业、136 个已验证产物和 1,056 份文件的摘要可追溯到各次运行。没有启动求解器，未在此路径验证原生 Macro 面板或交互拾取。项目自编宏不计入真实教程宏数量。

## 本地复核

以下两条命令分别预览混合模型的两个块。使用新目录并显式加上 `--native-executable` 和可执行文件路径才会启动原生回放。

```powershell
$f = 'examples/native/macro_pick'
python -B -m examples.workflows.mcp_macro_replay --model "$f/core.k" --source "$f/solid.mac" --macro check_solid --profile full --selector "$f/solid.json" --output "$outSolid"
python -B -m examples.workflows.mcp_macro_replay --model "$f/core.k" --source "$f/solid.mac" --macro check_core --profile compact --selector "$f/core.json" --output "$outCore"
```

[离线测试](../../../../tests/test_macro_solid_receipts.py)根据样例和预期用户编号重建选择、计数、部件状态及命令轨迹的摘要。运行 `python -B -m pytest -q tests/test_macro_solid_receipts.py tests/test_mcp_solid_macro_replay.py`。原始日志、配置与第三方模型保留在仓库外。
