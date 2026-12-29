# Bolt A 修改材料后能否保留单面接触定义

在干净提交 `426616d8770b2c9db0ccd2f9e13104891230b436` 上使用 [include_card_edits.py](../../../../examples/workflows/include_card_edits.py) 处理[公开的四文件模型](../p02-five-builds/report.md)。屈服强度从 0.18 改为 0.19 GPa。插入材料 901 再删除它，删除后的模型与仅修改屈服强度时逐字节相同。对仍被引用的材料 10 请求删除，系统拒绝生成有悬空引用的模型。

## 逐项检查源文件

[上一轮完整回放](../p02-parameter-persistence/report.md)只有单面接触的来源、关键字和 CID。本轮 `model_info` 返回更多字段，原先对完整响应的摘要比较失败，见[变化原因和列位置](../p02-p03-material-routing/contact-report.md)。在 full、compact 以及下列五版实际请求中，逐次对照编辑前后的 `control_explicit.k`。第 92 行为单面接触关键字，第 94 行定义 CID 10001，第 96 行标明列名。第 97 行按每列 10 个字符读取，`ssid=10001`、`sstyp=2`，`msid` 与 `mstyp` 两个空字段保持为空。结束时间仍为 5 ms，输出间隔仍由原表达式得到 0.05 ms。

| 可执行文件版本 | 入口 | 原生作业编号前八位 |
| --- | --- | --- |
| 4.13.0.1 | full | `28f2a8cf`、`e0359c20`、`6237ac39`、`af6cd142` |
| 4.14.0.1 | compact | `4ff72fe3`、`2ee90417`、`d734dca5`、`58208f9a` |
| 4.10.0.1 | full | `2d70180b`、`064d15b7`、`92b21cca`、`432cf283` |
| 4.11.0.1 | compact | `3d1dd823`、`e2e11319`、`19ac70d1`、`b0441aee` |
| 4.12.0.1 | full | `814e7b08`、`091af394`、`3b50cdbd`、`e3af595d` |

每版分别保存插入、删除后的模型，保存前后各读取一次。20 个原生作业均读出 1,946 个节点、1,341 个单元和部件 10、20、100。加上主机编辑与保存，共 58 个不同的作业编号。4.10.11 的文件资源记为 4.10.0.1。原生引擎保留 `unverified` 状态，结论限于上述读回与文件对照。未运行求解器。

在有完整 Git 历史的工作区运行 `python -m pytest -q tests/test_material_host_routes.py tests/test_parameter_binding_replay.py`，逐项对照[本轮证据](evidence.json)与[测试逻辑](../../../../tests/test_parameter_binding_replay.py)。
