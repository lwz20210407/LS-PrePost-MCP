# P02 在 Bolt A 上逐字节验证 INCLUDE 编辑

[操作脚本](../../../../examples/workflows/include_card_edits.py) 使用 [Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip) 的四个原文件。脚本核对文件摘要后在新目录里逐步编辑，每次都读取上一步的产物。源文件和各步快照保留原样。[脱敏记录](observations.json) 列出输入、输出、作业清单摘要及两版原生进程。

| 操作 | 独立核对 |
|---|---|
| 改字段 | `bolted_connection_a.k` 第 159 行第 41 至 50 列，MID 10 的 SIGY 从 0.18 改到 0.19 GPa。其余字节和另外三份文件完全相同 |
| 插卡 | 在第 157 行原塑性材料前插入 `*MAT_ELASTIC`，包含标题、字段注释和四个宽度为 10 的固定字段。新 MID 为 901，保留相邻空行和注释 |
| 删卡 | 删掉刚加的 MID 901，四个文件逐字节恢复为第一步的版本 |
| 删被引用材料 | 申请强制删除 MID 10。服务端报告第 153 行 `*PART` 的 MID 悬空，PID 为 10。两次请求均失败，均未发布 deck 或产物 |
| 参数 | 读取第 82 行终止时刻 `&tEnd` 和第 135 行结果间隔 `&dtPlot`。原定义分别为 `5.0` 与 `TEnd/100.0`，主机求值为 5 和 0.05 ms |

插入和删除各触发一次 `save_model`，先检查编辑副本，再从新目录用原始主文件名重开保存树。两个版本的插入树摘要相同，删除后的树摘要也相同。删除后的树与单改 SIGY 的副本相同。

| 文件版本 | stdio 入口 | 已验证保存 | 无图形进程 | 每次重开 |
|---|---|---|---|---|
| 4.13.0.1 | full | 2 | 4 | 1,946 节点、1,341 单元、部件 10 / 20 / 100 |
| 4.14.0.1 | compact | 2 | 4 | 1,946 节点、1,341 单元、部件 10 / 20 / 100 |

所有进程均返回零，未触发超时或原生诊断。底层通用执行结果保留 `unverified`。上层用作业身份、输入树、四个产物、两次计数及 PID 验收。字段值和参数定义来自主机，原生核对范围为读入和计数。没有进行求解、物理标定、绝对路径迁移或覆盖其他格式的验证。

运行时工作树 HEAD 为 `99be7d8c3f0c8c6f92f9a45b98e92de5b81505f9`，有暂存修改。`src`、`examples` 和 `tests` 与树对象 `7280885c8a717fd87163cb4a24fe0af33bbd11b9` 一致。可执行文件摘要在复核时读取，大小和修改时间与实际作业清单一致。原始日志、配置、模型、截图及机器路径均在仓库外。

## 复现

在仓库根目录使用已安装 pydyna 扩展的环境。将 `$main` 指向上述归档中的 `mainboltaexpl.k`，三个输出目录应尚未创建。原生两行需分别使用对应版本已初始化的配置源。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
python -B -m examples.workflows.include_card_edits "$main" --output "$out/host" --yield-gpa 0.19
python -B -m examples.workflows.include_card_edits "$main" --output "$out/full413" --profile full --yield-gpa 0.19 --native-executable "$exe413"
python -B -m examples.workflows.include_card_edits "$main" --output "$out/compact414" --profile compact --yield-gpa 0.19 --native-executable "$exe414"
python -B -m pytest -q tests/test_include_card_edits.py tests/test_include_card_evidence.py
```
