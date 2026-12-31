# A05 · 用自己的 .mac 文件拾取并核对模型

在仓库根目录使用[客户端](../../../../examples/workflows/mcp_macro_replay.py)，通过本地 MCP stdio 调用 `query_entities`、`prepare_native_program` 和 `execute_native_program`。预览无需安装 LS-PrePost。输出必须是新目录。使用自己信任的模型和脚本。

```text
python -m examples.workflows.mcp_macro_replay --model examples/native/macro_pick/plate.k --source examples/native/macro_pick/verify.mac --macro check_joint --selector examples/native/macro_pick/node.json --profile compact --output "<preview>"
python -m examples.workflows.mcp_macro_replay --model examples/native/macro_pick/plate.k --source examples/native/macro_pick/verify.mac --macro check_joint --selector examples/native/macro_pick/node.json --profile full --native-executable "<exe>" --launch-mode c --output "<new-dir>"
```

[样例宏](../../../../examples/native/macro_pick/verify.mac)的 `check_joint` 接受一个节点。小板的选择器预期命中节点 79。可以用 `--parameters-file params.json` 指定节点及文件名，例如 `{"joint":137,"target":"corner.k"}`，此时去掉选择器。另两个块按单个壳或指定部件中的全部壳选择。

输入限定为独立、无 INCLUDE 的 keyword 模型和不超过 1 MiB 的 UTF-8 宏文件。允许所选块声明字面量参数，依次清空选择、设置目标、按单个参数选择和保存本地 .k。最多读取一万个被选中的 ID。禁止将模糊选择、未知命令、嵌套、交互拾取或非法文件名带入执行。选择器必须恰好命中一个相同类型的参考实体。

主机负责按名提取块。第一次准备核对源文本、参数、拾取作业及绑定块，第二次准备核对入口和依赖摘要。确认执行时由 LS-PrePost 按命令文件解释单块参数。先验空选择和节点数，再对照真实被选用户 ID、文件摘要、导出模型全部节点与坐标以及目标壳 ID。导出是整份模型。没有验证全部关键字的语义等价性。此路径未覆盖原生 Macro 面板按名 Exec、会话及教程宏。

## 公开网格复验

[运行记录](runs.json)按请求保存实际参数、可执行文件版本、三个阶段的作业编号、输入与输出摘要。模型对应[来源表](../a08-part-sets/models.json)同名 case，用户 ID 升序以单个空格连接成 ASCII 后计算 SHA-256。公开网格和手写宏分别计数。

| 请求 | 模型 | 读回 | MCP 与启动方式 |
|---|---|---|---|
| joint | spotweld-iii | 部件 1 与原点小球求交得到节点 101 | compact、c |
| panel | preload | 参数覆盖到部件 5，共 670 个壳 | full、runc |
| facet | example-20 | 按 ID 选择壳 1 | compact、runc |
| spot | spotweld-iii | 默认部件 1，共 24 个壳 | full、c |
| brace | beam-d4 | 节点 1，另存 beam-check.k | full、c |
| big | honeycomb | 89,999 个节点中的 573667，另存 honeycomb.k | compact、runc |

前四种请求覆盖 4.10、4.11、4.12 和 4.13，后两种仅 4.13。c 始终加 `-nographics`。每个请求均核对执行回执、导出节点与选择，单独标明版本，未上传用户模型、安装包、导出文件或原始日志。
