# A07 · 把测距记录转成双参数配方

[录制转换客户端](../../../../examples/workflows/record_to_recipe.py)从一个平坦的 keyword 模型提取全局两节点测距。执行入口为 MCP stdio 的 `create_workflow`、`parameterize_workflow`、`inspect_workflow` 和可选的 `run_workflow`。生成的工作流只有一步，调用 A08 的 `node_distance`。两个可换参数为用户节点 ID `start_id` 和 `end_id`，方向为终点减起点，长度单位沿用模型。原始录制不会传给脚本执行接口。

## 在自己的模型上使用

先用仓库内的[双面板记录](../../../../examples/native/part_sets/panel_distance.cfile)试跑。以下命令从项目根目录运行，需要项目环境和新的输出目录。第一条从记录中取出两次查询，再追加一对节点。第二条把参数表交给 A09。两条默认都只检查，预期三组距离分别为 1、√2、2。

```text
python -m examples.workflows.record_to_recipe --model examples/native/part_sets/panels.k --recording examples/native/part_sets/panel_distance.cfile --pair 11 53 --profile compact --output "<review>"
python -m examples.workflows.recipe_sweep --model examples/native/part_sets/panels.k --recipe node_distance --cases "<review>/cases.csv" --profile full --output "<sweep>"
```

换用自己的 `.cfile` 时，请一起提供对应的 `.k`、`.key` 或 `.dyn` 模型。可追加多个 `--pair 起点ID 终点ID`，总数上限为 50。记录明确设置 `measure axes set 0` 和 `measure scalefactor 1` 后，才能识别 `measure dist N11 N23` 这类非限定节点 ID。若有同目录原生 `lspost.msg`，可加 `--measurement-log "<path>/lspost.msg"`，逐行核对查询顺序、节点 ID、XYZ、三个带符号的分量和距离。记录含 `open keyword "input_data"` 时，同目录必须保留与输入模型内容相同的快照。

需要实际计算时，给任意一条命令指定 `--native-executable "<exe>"` 和新目录。每组用独立的无图形作业串行运行。A09 可读取原参数表，通过 `--resume` 从已有的 A09 输出目录继续。A07 的 `summary.json` 记录生成的工作流路径、两个参数、每条查询的参考值和实跑收据。`distance.cfile` 是含双花括号占位符的模板，逐组展开文件展示原生命令。数值来自工作流中的 SCL 配方。另有 `test_recording_l2.py` 测试骨架，默认跳过，只有显式配置 `A07_L2_EXECUTABLE` 时才运行。

## 实测和边界

本次取 [A08 公共模型清单](../a08-measurements/models.json)中的 `example-14`。Windows 文件版本 4.13.0.1 通过 `c -nographics` 生成真实 `lspost.cfile` 和 `lspost.msg`。full、compact 均预检，compact 实跑三次独立工作流。直接按源文件固定列读取节点，复算分量和欧氏距离。原生消息用 1e-5 相对容差核对显示精度，SCL 表格用 1e-6，零分量要求精确一致。第三组是追加参数，原记录中没有该查询。

| 行或追加组 | 用户 ID | ΔX | ΔY | ΔZ | 原生消息距离 | SCL 距离 |
|---|---|---:|---:|---:|---:|---:|
| 7 | 1 → 4 | 0 | 0 | 1 | 1 | 1 |
| 8 | 44 → 1 | -1.25 | -1.25 | -1 | 2.03101 | 2.031009601 |
| 追加 1 | 1 → 200 | 6.25 | 5 | 1 | — | 8.066132902 |

[观测摘要](observations.json)包含来源行号、复算值、配方与产物哈希。可单独查看[模板](distance.cfile)和[原参数表](cases.csv)。[八个反例](refusals.json)来自同一录制的独立副本。插入变换、改变轴系、比例、完成脚本或模型快照会得到 `needs_review`。改动原生消息中的符号、零分量或节点 ID 会使校验失败。八例均在调用 MCP 前停止。

视图白名单只用于生成去噪文本。`source.txt` 保存原字节，`retained.txt` 仅去掉已知视图行，`review.json` 按行保留未识别指令并标记 `unverified`。未知命令可能改变模型或测量设置，因此阻止自动执行。当前证据限于无图形生成的记录，尚未验证手工 GUI 录制、任意未知命令回放、结果状态、局部坐标系或多模型场景。A07 保持部分完成。
