# Q02 按场量选择出图与独立回读

[统一客户端](../../../../examples/workflows/render_field.py)会选帧、读取原生数据、核对数值、检查图像标题和刻度。仅验证通过时才写 `delivery.json`。其中的 `image` 是相对于本次输出目录的 PNG 路径，`summary_sha256` 对应详细记录 `summary.json`。原始作业保留在该目录的 `work/jobs` 下。原始文件存在只表示已经运行到相应阶段。

## 使用

从项目根目录运行。指定完整结果族的主文件和实际 LS-PrePost 可执行文件。每次使用一个新的外部输出目录。时间、坐标和应力沿用模型的原始单位。状态从 1 开始。按时间查询只允许在严格递增的存储时间区间内就近匹配，等距取较早的一帧。下列例子分别检查完整壳片的中层和某个部件的外层。

```powershell
python -m examples.workflows.render_field --source "$uqpy/d3plot" --family shell --layer mid --stored-point 1 --quantity stress_y --state 40 --native-executable "$exe" --output "$folder/mid"
python -m examples.workflows.render_field --source "$solidInt/d3plot" --family shell --part-id 3000 --layer outer --stored-point 5 --quantity stress_x --time 0.1 --zoom 1.2 --native-executable "$exe" --output "$folder/outer"
```

第二条命令的复验使用 `--state 22` 替代时间选项。完整壳片应力默认 MinMax，可显式指定 `--averaging nodal` 或 `--averaging none`。平均显示要求可识别的正投影四节点壳片、所有单元存活、自动缩放的等轴测视角和足够区分三种模式的色阶。对实体、指定零件、壳厚及节点量只检验未平均值。指定不支持的模式直接报错。图例仍表示原始数据范围。

## 实机对照

[运行摘要](receipts.json)含 15 个独立成功出图作业的摘要和两类失败对照。共检查 1,920 个实体、壳或节点数值，包含不同状态、版本和入口的重复 ID。来源及模型使用范围见[分层壳与节点](../q02-shell-fringe/report.md)、[实体](../q02-solid-fringe/report.md)与[板厚](../q02-shell-thickness/report.md)。

| 数据与请求 | 实际覆盖 | 核验结果 |
|---|---|---|
| UQPy，40 态 y 向应力，中层与第 1 点 | 4.10 至 4.13，每次 75 个壳、104 个节点 | 共同核对 5,188 个内部色块，均唯一匹配默认 MinMax |
| solid-int，22 态，零件 3000，外层与第 5 点 | 四版，每次 8 个壳 | x 向应力、层号、原生 ID、图例和非空标题通过 |
| 另七个 4.13 客户端请求 | UQPy 的默认平均、节点平均与内层；solid-int 外层与节点 z 向速度；Bolt B 实体等效应力与板厚 | 38 匹配到第 39 态 37.9995041；5 匹配到第 102 态 5.0000663。784 个实体的最大绝对误差约 1.79×10⁻⁸，其余场量最大绝对误差为 0 |

最后一行的七次运行先于层号联查。接入[六分量证据](../q03-tensor-sampling/report.md)后，首两行八次新运行的 `tensor_match` 记录匹配的原生张量作业、点位、证据摘要与实体数。仅对完整结果族摘要、LS-PrePost 文件版本、状态时间、部件及用户编号范围吻合的同一量测适用。未登记的请求仍需独立实测标量，返回空匹配。历史记录不替代当前原生值校验。

4.13 的旧入口将外层与第 3 点错误配对时，在单元 17 发现差异，未生成交付记录。联查后四版均在提交作业前明确拒绝相同请求。无法唯一匹配的实测层也会拒绝。尚未验证任意遮挡、任意标题字体、材料坐标变换或通用层序。该客户端复用已有工具，统一的 MCP `render_fringe` 仍待接入。
