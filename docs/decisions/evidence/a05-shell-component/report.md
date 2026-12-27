# A05 按壳网格连通域生成显隐宏

[命令行工具](../../../../examples/workflows/shell_component_macro.py)读取一份可信的独立 keyword 壳网格。用户提供节点、壳或部件编号。工具计算连通域，按[原生 Blank 显隐规则](../../../../src/ls_prepost_mcp/gui_visibility.py)生成 `component.mac` 和预期可见清单 `plan.json`。可在执行前审阅这两个文件。工具不执行用户提供的脚本。

## 运行

从源码根目录运行，所有输出位置都要使用新目录。第一条只做离线预览。后两条分别启动批处理和独立桌面上的自建 4.13 会话。

```powershell
$mesh = 'examples/native/quality/shells.k'
python -m examples.workflows.shell_component_macro --model $mesh --kind shell --seed 607 --output ./preview
python -m examples.workflows.shell_component_macro --model $mesh --kind node --seed 7 --mode c --execute "$env:LSPP_EXECUTABLE" --output ./check
python -m examples.workflows.shell_component_macro --model $mesh --kind shell --seed 607 --mode panel --execute "$env:LSPP_EXECUTABLE" --output ./private
python -m examples.workflows.shell_component_macro --model $mesh --kind part --seed 22 --adjacency edge --complement --mode runc --execute "$env:LSPP_EXECUTABLE" --output ./inverse
```

实机输出目录须位于短的无空格 ASCII Windows 路径中。工具从完整显示的模型开始，先后读取每个壳的用户编号、部件归属、带方向的角点连接、壳显示标志及部件激活标志，检查两次读取的随机回执和节点数。复验时以 `verified.json` 中的实际可见编号为准。在其他模型或显示状态下直接运行独立宏不具备这些校验。

- 默认 `--adjacency node` 按共享角点的编号连接。使用 `edge` 时只认可连续角点构成的公共边，不考虑边方向。坐标重合的不同编号不自动合并。
- 节点作为起点时选取引用该节点的所有壳，部件作为起点时选取该部件的所有壳，可能跨越多个连通域。使用 `--complement` 取剩余壳。
- 仅支持 `macro_panel` 读取器允许的单文件 ASCII 关键字卡片，最多 32 MiB、10 万个普通壳，三角形用第四节点重复第三节点表示。显隐宏上限 64 KiB。拒绝不存在的起点、空集、全集和外部引用。
- 按编号连接不能代替几何质量、接触或物理连接检查。工具不检验坐标修改、节点符号、单元侵蚀、求解结果或原生交互拾取。

## 实测

[公开壳模型](../../../../examples/native/quality/shells.k)包含 17 个节点、10 个普通壳，有三角形、四边形和重复面。[运行记录](runs.json)只保存公开输入的编号、版本、调用方式和摘要。[离线测试](../../../../tests/test_shell_component_macro.py)从夹具重建所有显隐表，按实测 Windows 文件的 CRLF 计算摘要，独立宏按 LF 计算。

| 入口 | 文件版本 | 起点与范围 | 实际可见壳 |
| --- | --- | --- | --- |
| `c= -nographics` | 4.10.0.1、4.11.0.1、4.12.0.1、4.14.0.1 | 节点 7，共享节点 | 607、709、913 |
| `c= -nographics` | 4.13.0.1 | 壳 607，共享节点 | 607、709、913 |
| Macro 面板单块 Exec | 4.13.0.1 | 壳 607，共享节点 | 607、709、913 |
| `runc=` | 4.13.0.1 | 部件 22，共享边，补集 | 607、709、811、913 |

五个版本的无图形入口与 4.13 的 Macro 面板在同一目标集合下，前后两份 CSV 摘要分别相同。两种批处理均由主机展开单块命令。面板路径按实际名称选中独立宏，在自建进程中触发一次 Exec。两条路径均在显隐操作前后运行固定读回脚本，另存的独立宏不含脚本或工作目录路径。

原生执行来自 Git 树 `a0bf6b9d9ead50f63439684f2bfd7d5869852e30`。随后增加了对照原生日志中脚本与所有显隐命令的顺序、缺失及重复检查，离线逐条复验了以上七份原始作业。未对其他版本的面板或 `runc` 做出结论。
