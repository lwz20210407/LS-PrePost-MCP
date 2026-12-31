# Q02 在 MCP 请求中自动确定壳应力存储点

用 `render_fringe` 出图时，只知道 LS-PrePost 的壳层名称，可以指定 `stored_point="auto"`。在 compact 配置中用 `lspp_run_operation` 调用，full 配置中给 `render_fringe` 传入同样的 arguments。路径换成允许读取的 d3plot 主文件。

~~~json
{
  "operation": "presentation.render_fringe",
  "execution": "direct",
  "arguments": {
    "path": "uqpy/d3plot",
    "family": "shell",
    "quantity": "von_mises",
    "time": 38,
    "layer": "inner",
    "stored_point": "auto",
    "averaging": "none",
    "units": "as_stored",
    "time_units": "as_stored"
  }
}
~~~

[UQPy 壳片](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles) 该请求选到第 39 态，模型时间 37.99950408935547。返回的 `data.stored_point` 为 2，`data.requested_stored_point` 为 `auto`。检查 `data.point_resolution` 中的候选点数、逐点不一致单元数、参与核对的用户 ID 摘要和六个分量的误差。PNG 只在图例、图名、群体以及数值复核通过后交付。

## 比较方法

从同一状态、指定部件内全部存活壳或全模型存活壳中取原生应力张量。按用户 ID 对照读取器的每个存储点。每个分量允许差为该分量全组原生绝对最大值乘 1e−6，再加当前存储值绝对值乘 2e−5。只有全部实体六个分量都符合且仅一个存储点满足时继续。全零有多个候选点时返回失败，不交付图。随后又单独核对读取器标量场与原生出图标量场。层序只针对这次请求，不会复用到另一部件、状态或模型。

支持 2 至 99 个存储点、1 至 1,000 个存活壳、单一网格及有效删除标志。壳应力分量和等效应力可用此选项。有效塑性应变仍须指定整数位置。指定部件时用 `averaging="none"`。默认 MinMax 的可见范围和等轴测限制见[使用指南](../q02-render-fringe/guide.md)。自动查找每次增加一个原生六分量核对作业。

## 四版无图形实测

4.10.0.1、4.12.0.1、4.13.0.1 通过 compact 发起，4.11.0.1 通过 full 发起。以下为每版相同的六组请求。第二个模型是 [solid-int](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) 的壳部件 3000。

| 样本与状态 | 分量和层 | 唯一匹配位置 | 原生最小值 / 最大值单元 ID |
|---|---|---|---|
| UQPy 40 | 等效应力 mid | 1 / 3 | 5 / 65 |
| UQPy 39 | 等效应力 inner | 2 / 3 | 4 / 74 |
| UQPy 40 | 等效应力 outer | 3 / 3 | 4 / 73 |
| UQPy 40 | Y 应力 mid，MinMax | 1 / 3 | 71 / 56 |
| solid-int 22 | X 应力 outer | 5 / 5 | 24 / 26 |
| solid-int 1 | X 应力 mid | 五个候选均为零 | 拒绝出图 |

[原生记录](observations.json)保留调用时的 Git 树、三个产品模块摘要、版本、请求和每批作业标识。20 张图共 1,232 行，按法向分量差与剪切项独立计算等效应力，分量请求直接取对应列，和原生出图输入相比最大绝对差 3.848805e−8 以下。20 组的所选张量均逐分量完全相同。每版 MinMax 有 1,294 至 1,298 个内部采样区域，MinMax 预测不一致为零，另两种方式均有不一致。极值比较按未平均场与用户 ID，仅核对可辨识的内部色带，不能解释所有像素的物理位置。首次 4.13 检查的三个请求是试跑，未重复计入四版统计。

如需逐壳对照 CSV，另见[壳层选择客户端](../q02-shell-layer/report.md)。

## 加入 4.14 图形入口后的旧版回归

[独立复验](observations-window.json)在树 `77523e46723e4dce1ffa8ff347dd44c5b782a51d` 执行相同的 24 个请求。批处理仍使用 `-nographics`。88 个列出的作业编号全新。20 张图的原生场量、导出值、图例与极值和原始记录一致，4 次五点同值均拒绝。4.11 的 5 张 PNG 摘要有变化，逐像素对照差异均在左下角 x=6…108、y=2517…2543 范围内，分别有 1,208、863、1,025、661、1,106 个不同像素。保留两次图像的摘要。另见[4.14 独立桌面](../q02-window-fringe/report.md)。

## 四版自动选点复测

[本轮记录](observations-d14.json)来自提交 `96193f8e751803798e18cda395880a4608af084b`。4.11 使用 full，其余三版使用 compact。按 24 个原请求分别走 MCP 会话，20 次成功出图，4 次在全零态发现 5 个完全匹配的存储点并拒绝出图。重读原始数据、张量 CSV、标量 CSV 及图例后，除新作业号和图像哈希外，所有字段均与上一轮相同。

逐像素比较保留了原始 PNG。15 份与上一轮逐字节相同，4.11 的 5 份仅左下角的 FPS 数字发生变化。记录中的差异矩形使用左上角为原点的闭区间坐标。
