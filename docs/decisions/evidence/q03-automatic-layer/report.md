# Q03 用原生六分量应力识别壳层

[五版复测及原生脚本核对](../q03-serial-tensors/d34b.md)列出新作业和采样位置。以下保留前次记录。

`extract_field` 的 `stored_point="auto"` 会在指定状态与活动壳单元范围内，将 LS-PrePost 给出的命名层应力同 d3plot 的每个存储点逐项核对。必须恰有一个候选点在所有活动单元、全部六个分量上通过。匹配只对当前输入、状态和选择范围有效。

## 调用

将 [UQPy 公开算例](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles) 的三卷 d3plot 放在工作区的 `uqpy` 目录，或替换为许可目录中的实际绝对路径。[输入清单](../q02-fringe-display/titles.json)列出本次对照的文件族。配置原生 LS-PrePost 和结果读取依赖后，使用 full 配置调用 `extract_field`。

~~~json
{
  "path": "uqpy/d3plot",
  "family": "shell",
  "quantity": "stress",
  "state": 40,
  "mask": "alive",
  "units": "as_stored",
  "output_format": "both",
  "stored_point": "auto",
  "native_sampling": "mid",
  "native_check": true
}
~~~

使用 compact 配置时，调用 `lspp_run_operation`。以下示例选择外层。

~~~json
{
  "operation": "extract_field",
  "execution": "direct",
  "arguments": {
    "path": "uqpy/d3plot",
    "family": "shell",
    "quantity": "stress",
    "state": 40,
    "mask": "alive",
    "units": "as_stored",
    "output_format": "both",
    "stored_point": "auto",
    "native_sampling": "outer",
    "native_check": true
  }
}
~~~

命名层可指定 `inner`、`mid` 或 `outer`。自动匹配要求多存储点、明确的删除标记和至少一个活动壳单元。默认全模型，也可用 `part_ids` 指定一个有可靠编号的零件。原始分量顺序为 `sxx, syy, szz, sxy, syz, szx`，保留原有坐标系和数值。先检查 `JobResult.status`、核对记录及 `artifacts`，再使用返回的 CSV 和 NPZ。不要将下表的点号作为其他模型或时刻的通用层序。

超过 1,000 个活动壳时，一次直接调用按原始用户 ID 顺序串行处理，每批最多 1,000 个。每批及整体必须唯一匹配同一存储点。每次请求上限为 100,000 个 ID，所有批次输入副本合计上限为 1,000 个文件和 2 GiB。任一批次失败时，可在 `error.native_batches` 查看批次、起止行和已有的原生作业编号。父作业保留诊断，不发布未通过完整检查的预览或数据文件。详见[大组张量实测与调用示例](../q03-serial-tensors/report.md)。

## 五版实测

在状态 40、存储时间 38.0006103515625，各次均核对 75 个活动壳单元，每个单元 6 个分量。表中版本取可执行文件的版本资源。

| LS-PrePost 文件版本 | MCP 配置 | 层 | 唯一匹配点（从 1 开始） | 最大绝对误差 |
| --- | --- | --- | ---: | ---: |
| 4.10.0.1 | full | INNER | 2 | 0 |
| 4.11.0.1 | compact | MID | 1 | 0 |
| 4.12.0.1 | compact | OUTER | 3 | 0 |
| 4.13.0.1 | full | MID | 1 | 0 |
| 4.14.0.1 | compact | OUTER | 3 | 0 |

共 2,250 个分量值。独立读回原生 CSV、导出 CSV 与禁用 pickle 的 NPZ，按用户单元编号与 d3plot 张量核对。每次另两个存储点均有 75 个单元存在分量差异。重复测过的 MID 与 OUTER 各自在两版上的导出散列一致。实测误差为零，匹配规则仍按每分量 `2e-5 × |存储值| + 1e-6 × 该分量原生绝对值最大值` 判定。

**歧义对照**使用 [open-lasso 的 50 percent rund 算例](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) 的 23 卷文件。4.14 full 选 `state=1`、`part_ids=[3000]`、`native_sampling="mid"`。八个活动壳单元的五个候选点全为零，五点同时匹配。请求失败，未交付 CSV 或 NPZ。

[本轮脱敏记录](observations-d23.json)来自干净提交 `76a39ca33175919c4687caa6ad59f5d7af8fdf6f`。六次调用的父作业和原生子作业均重新执行。逐项对照[原始记录](observations.json)，除作业编号外，输入与输出散列、各点不一致单元数、误差和歧义信息全部一致。[记录回归](../../../../tests/test_automatic_layer_receipts.py)与[自动匹配测试](../../../../tests/test_tensor_auto.py)可离线运行。
