# Q06 节点 Y 位移与截面 Y 力的对应关系

[section_relation.py](../../../../examples/workflows/section_relation.py) 用本机 MCP 的 `extract_database` 读取同一目录中的 ASCII `nodout` 和 `secforc`。指定一个节点用户 ID、一个截面用户 ID。输出按截面时刻排列，保留加载与卸载的先后次序。支持 full、compact 两种 stdio 入口，均为主机运算，不启动原生程序或求解器。

## 使用

在安装了本项目依赖的环境中，从项目根目录运行。以同一个公开工况的两个原始文件为例，目录 `input/run0` 中只需保存原名 `nodout` 和 `secforc`。每次选择新的输出目录，放在输入目录之外。

```console
python -m examples.workflows.section_relation input/run0 22626 1 out/run0-exact --ac-id 33377
```

默认要求所有记录的时间逐点相等。这个工况有两套不同的输出时刻，预期拒绝生成报告。确认数据来自同一次模拟，核实单位和可接受的插值跨度后，可用下列命令显式启用节点位移插值。

```console
python -m examples.workflows.section_relation input/run0 22626 1 out/run0-linear --ac-id 33377 --alignment section-linear --max-gap 0.101 --profile compact
```

这里的 `0.101` 仅用于复现本例，以文件记录的时间单位计。每个截面力样本保留原值和原时间。若该时刻已有节点读数，直接使用。否则在相邻节点时刻 `a`、`b` 之间，按 `u = (t − a)/(b − a)`、`d = (1 − u)dₐ + u dᵦ` 插值。最大跨度约束作用于实际插值使用的整个区间 `b − a`。不外推、不去重、不按行号合并、不按位移重排。连续时间过近、分母溢出、权重无法分辨、不同端点插值得到端点舍入值时都拒绝。使用提取值的十进制表达式进行分数运算，导出数值采用浮点数。

## 文件和物理解释

- `report/relation.csv` 含节点 ID、截面 ID、截面参考系记录、时间、Y 位移、Y 力、直接读取或线性插值标识、前后节点时刻及位移、右端权重。
- `report/relation.svg` 按时间顺序连线，绿色标起点、橙色标终点。`report/summary.json` 记录两个作业 ID、输入和输出摘要、时间范围、警告、插值点数及使用的最大跨度。
- `work/jobs/` 保留各自的原始提取作业。某项检查失败时不发布 `report`。输入原件保持不变。
- 只读取有匹配标题与版本行的同目录记录。标题一致不足以证明同一工况，用户仍需核对两份文件的来源。特别是本例的两个工况，时间表和实体号相同，不能混放。
- Y 分量均以文件写出时的基底为准。非零 `ac ID` 必须用 `--ac-id` 明确匹配。该选项只确认截面标记，不执行坐标转换，也不证明节点位移与截面力沿同一物理轴。未推断单位、删除掩码、功或刚度。原始 NODOUT 没有存活掩码，SECFORC 的图例存在未关联的行，两条警告保留在报告中。

## 公开工况与核验

以下四个文件取自同一公开提交，重新下载的字节与本地验证输入的 SHA-256 完全相同。仓库不收录第三方文件、完整曲线或衍生图。

| 工况 | 原始输入 | 严格模式 | 允许插值 |
| --- | --- | --- | --- |
| run0 | [NODOUT](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run0/pendulum/nodout)、[SECFORC](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run0/pendulum/secforc) | 两种入口均拒绝 | 1 个直接值，249 个插值 |
| run1 | [NODOUT](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run1/pendulum/nodout)、[SECFORC](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run1/pendulum/secforc) | 两种入口均拒绝 | 1 个直接值，249 个插值 |

两个工况都是节点 22626 的 251 个平动时刻和截面 1 的 250 个截面力时刻。截面标记为 33377，时间表只有起始值相同，最大实际插值区间为 0.10049。另以[合成对照](../a05-cross-plot/report.md)的原始两个输入验证完全对齐的路径，两种入口各有五个直接值。

[observations.json](observations.json) 记录十次调用、二十个主机提取作业、原始表与派生文件摘要。独立核对按原文固定列读取节点数据，区分平动与转动表，并检查截面 ID、力分量和每条参考系记录。用 80 位十进制运算按相邻时刻重算，核对所有时间、左右样本、权重和配对值。两种入口的 CSV、SVG 分别逐字节相同。每种入口各输出 505 对坐标，主机数值与独立结果转成浮点后逐点相同，相对高精度十进制读数的最大位移绝对差小于 6 × 10⁻¹⁵。该差值只衡量数值表示，不衡量物理插值误差。

可用 `python -m pytest tests/test_section_relation.py tests/test_cross_plot_evidence.py -q` 运行离线测试。原生截图转录回放的观测独立存放，不把这里的插值当成 LS-PrePost 操作。
