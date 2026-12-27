# P03 固定配方引用和五版模型重开

在干净提交 `b946e7b515ffe656b47f4b25f36d8f148b241640` 上，使用 [material_bindings.py](../../../../examples/workflows/material_bindings.py) 和[自有冲击输入](../../../../tests/l3/fixtures/impact.k)重放 full 和 compact 主机流程。单位为 `mm-t-s`。对比[前轮五版回执](../p03-five-builds/report.md)，9 个配方的固定引用均已改变。按定义、模式和提供方逐个重算后，与[本轮实际调用](evidence.json)逐一相符。每一步生成的模型与对应旧输出的 SHA-256 一致。

原生操作按 4.13、4.14、4.10.11、4.11、4.12 顺序串行执行。每版独立读入，保存后从输出目录原样重开，再从 LS-PrePost 导出关键字。总计 15 个进程。保存树、网格和材料字段由主机读回校对，去掉含日期的两行文件头后，导出内容也与同版本旧记录一致。原始进程记录保留 `engine_status=unverified`。

| PID | SECID | MID | EOSID |
| ---: | ---: | ---: | ---: |
| 1 | 1 | 1 | 0 |
| 2 | 41 | 31 | 51 |

共 77 个节点、24 个实体单元。截面 1 和 41 的 ELFORM 均为 1。本项记录只覆盖主机及批处理导出，没有执行求解器或材料物性验证。Part Data 面板读回需独立记录。

复核命令为 `python -m pytest -q tests/test_material_binding_matrix.py tests/test_parameter_binding_replay.py`。
