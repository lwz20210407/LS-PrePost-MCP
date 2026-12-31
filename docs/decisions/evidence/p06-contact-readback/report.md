# P06　用原生 Contact Check 对照初始穿透

[操作脚本](../../../../examples/workflows/contact_readback.py)读入仓内两份固定修订的 impact 教学文件。它通过 MCP 创建两种接触并平移部件 2，得到四个输入。在每次只读 `check_model` 后，可选择调用独立的无图形 LS-PrePost 进程，读取原生 Contact Check 摘要以及逐节点的穿透向量。程序只处理四种已核对摘要的输入。未运行求解器，未移动任何节点来修复穿透。

## 对照方法

单位由仓内模型声明为 mm。板顶面 z=4，块体底面 z=5，初始间距 1。按部件选择块体全部节点并沿 Z 平移 −1.4 后，几何交叠 0.4。两个接触均指定 B 面为部件 1，并显式给定 FS 0.15 和 FD 0.12。面对面的 A 面为部件 2，点对面的 A 面为新建节点集 1。

| 输入 | 主机 A 到 B 候选 | 4.13.0.1 原生 | 4.14.0.1 原生 | 最大原生穿透量 mm |
|---|---|---|---|---|
| 面对面，有间隙 | 0 | 0 | 0 | 0 |
| 面对面，交叠 | 101 至 109 | 10 | 10 | 0.399997 |
| 点对面，有间隙 | 0 | 0 | 0 | 0 |
| 点对面，交叠 | 101 至 109 | 9 | 9 | 0.399997 |

面对面交叠的原生报告还包含节点 38。它位于板顶面中心，是该面落在块体内部的唯一节点，Z 分量 +0.399994。块体底部九个节点在两类原生报告中的 Z 分量均为负，绝对值介于 0.399990 和 0.399997 之间，X 和 Y 分量均为零。归档时对两部件的坐标包围盒独立做严格内部点检查，并按输入几何复核所有向量和正负方向。原生逐节点误差上限按本组样例取 0.000011 mm。主机几何检查的判定容差另为 0.0001 mm。

主机估计只考虑 A 到 B。面对面交叠保留 `exact_node_set_agreement=false` 和额外节点列表。间隙案要求日志明确显示接触 1 的零命中，不以缺少文件判断为零。作业还检查原生 DataCenter 计数、部件 ID、主文件、进程 PID、退出状态和日志。每次检查后比对源文件摘要。

## 原生命令来历及退出异常

先在 4.13.4 独立桌面用 Application → Model Checking → General Checking → Contact Check，只选择一个接触，开启 Penet，关闭 CE，点 Check。按进程 PID 读取面板状态并记录各配方对应的 `inipene check contact`。用户指南见 [Penetration Check](https://ansyshelp.ansys.com/public/Views/Secured/corp/v261/en/pdf/Ansys_LS-PrePost_Users_Guide.pdf#page=949)。具体命令和数值来自该模型的实测回放，不能直接套在其他接触编号、卡片形式或模型上。

绝对路径的 Write 试验把向量写出了，随后有一次 Done 超时，一次面板仍在，一次进程提前结束。绝对路径的无图形试验同样在文件写出后超时，回收时的退出码 0 未作成功认定。保留这些拒绝记录。复验仅在正例执行 `inipene dump`，使用独立作业目录内固定的相对文件名 `nodal-penetrations.txt`，随后直接 exit。这两处改变同时实施，无法据此认定某一处是唯一原因。

[脱敏记录](observations.json)保留三次正常面板检查、退出异常和八次成功的原生批处理。两版的正例向量分别与对应的 4.13 面板文件逐字节一致，核验所用作业本身全部正常退出。BatchEngine 的基础进程状态仍是 `unverified`。上层对比状态为 `native_compared`。未验证自接触、侵蚀、绑定、壳厚效应或多接触模型，也未把原生结果写回主机几何候选。

## 复现

在项目根目录使用含 pydyna 的主机环境，准备各版独立配置源。每次使用新目录。

```powershell
python -B -m examples.workflows.contact_readback --output .\contact-host
python -B -m examples.workflows.contact_readback --profile full --output .\contact-413 --native-executable "$exe413"
python -B -m examples.workflows.contact_readback --profile compact --output .\contact-414 --native-executable "$exe414"
```
