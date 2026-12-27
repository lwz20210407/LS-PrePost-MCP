# P09 座椅装配中的部件编号与节点刚体编号

公开输入来自 [NHTSA 车辆碰撞仿真模型](https://www.nhtsa.gov/crash-simulation-vehicle-models)中的 2019 Honda Odyssey 第二排座椅。使用 [2023 发布目录的后拉试验](https://www.nhtsa.gov/file-downloads?p=nhtsa%2Fdownloads%2FNRD%2FResearch%2FCrash-Simulation-Vehicle-Models%2FISS_Seat_Simulation_Models%2F2023-Release%2F02_Rearward_Pull_PHASE1%2F)。[输入与回放记录](observations.json)保留了五个文件的官方地址、大小和 SHA-256，模型原件不随仓库分发。

## 复核方法

把五个原件放在同一工作目录，保持文件名大小写，入口为 `Rearward_Pull_explicit.key`。通过 full 和 compact 的标准输入输出分别运行 `model_info` 和 `check_model`，只传入口文件绝对路径作为 `model`。每次调用后核对五份文件的摘要。两个入口对同一操作的完整 JSON 一致。没有启动 LS-PrePost 或求解器。

独立计数按定宽卡片读取。节点行采用 8 列编号和三段 16 列坐标，每组完全相同的坐标按 n(n−1)/2 计算重合对数。普通梁和壳每行一个单元，本例的方向梁和实体均为两行一组。按部件标题后的第一项读取结构 PID，按节点刚体卡的每行第一项读取刚体 PID。分别统计两类编号，再求交集。

| 项目 | 独立读取和 MCP 对照 |
| --- | ---: |
| 文件总数 | 5 |
| 节点 | 34,867 |
| 完全重合的节点对 | 105 |
| 壳单元 | 24,460 |
| 实体单元 | 10,417 |
| 普通梁与方向梁 | 4 + 396 |
| 转动副 | 主体 4 个，试验设置 1 个 |
| 结构部件与节点刚体 | 87 / 758 |
| 两类共用 PID / 同类重复 | 73 / 0 |

## 前后两次检查

原提交 `4e7a4e8b` 将 73 个共用编号作为重复项报告，客观缺陷检查失败。修复提交 `2b639faf` 保留编号冲突的安全拦截，并在 `references.pid_conflicts` 中区分同类重复、跨类型重号与两者并存。错误示例最多显示 50 项，本例可从分类列表查到全部 73 个共用编号。

[Ansys 托管的刚体建模讲义第 6 页](https://lsdyna.ansys.com/wp-content/uploads/2025/11/191119_Webinar_LS-DYNA_Rigid_Bodies.pdf#page=6)建议分配互不重叠的编号。仅凭共用 PID 无法判断具体载荷或约束的指向，也无法断定求解会失败。新版在本例返回 `ok=false`、`complete=false` 和 `objective_defects=missing`。重合节点、未使用定义和质量覆盖不足仍在原始检查中单独列出。本例不能充当干净模型或私有大模型的验收证据。
