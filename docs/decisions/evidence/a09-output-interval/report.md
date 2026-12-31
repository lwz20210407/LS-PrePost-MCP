# A09 · 扫描 d3plot 写出间隔，生成独立 keyword 模型

[输出间隔客户端](../../../../examples/workflows/output_interval_sweep.py)用 A08 的 `find_recipe` 查找 P10 的 `model:output-d3plot`，核对本机已知的字段和注册表摘要，用带版本哈希的引用调用 `run_recipe`。同一平坦模型可输入 1 到 50 组 `id,dt`。每次从原模型快照开始，只接受一个已有的 `*DATABASE_BINARY_D3PLOT` 卡，首行前十列为正数 DT，其余列留空。另需唯一且 ENDTIM 为正数的 `*CONTROL_TERMINATION`。这条路径只支持标准固定列，不处理 INCLUDE、输出曲线、限定部件或多行设置。

## 使用

需要项目的 `pydyna` 可选依赖。实测用 ansys-dyna-core 0.12.1。获取 [Example 14](https://lsdyna.synopsys.com/example-14/) 的模型，按[公共案例清单](../a08-measurements/models.json)核对压缩包和成员 SHA-256。项目根目录下使用[九组表](../../../../examples/workflows/plate_intervals.csv)执行以下两步。输入单位标签由调用者声明，示例用 `model time` 明确沿用模型原时间单位，不推断物理单位或换算。

```text
python -m examples.workflows.output_interval_sweep --model "<example-14.k>" --cases examples/workflows/plate_intervals.csv --output "<new>" --units "model time" --profile full --stop-after 3
python -m examples.workflows.output_interval_sweep --model "<example-14.k>" --cases examples/workflows/plate_intervals.csv --output "<new>" --units "model time" --profile full --resume
```

`decks` 存放逐组校验通过的独立 `.k`，`summary.csv` 可按组名追溯作业 ID、计划和写回值、ENDTIM/DT、输出位置和哈希。续跑会重新核验输入、配方、作业收据和已导出的模型。相同 DT 或超出 ENDTIM 的值单独标为失败。无效表头、重复 ID 或非正数在处理前拒绝。

## 已验证范围

公共原件共 43799 字节，ENDTIM 为 0.020000，原 DT 为 0.001000。按用户参数明确给出九个 DT，算术比值 ENDTIM/DT 依次是 5、8、10、16、25、40、50、80、100。每次读取输出第 39 行的前十列，按十进制精确比较 DT，并独立检查其余 43789 字节保持原样。

[作业摘要](observations.json)记录 compact 和 full 各九个 MCP 主机作业。两种接口逐组的模型 SHA-256 相同，九种取值各自产生不同文件。full 首次处理三组，恢复后完成余下六组，再次恢复时检查点和 CSV 哈希均未改变。另在合成模型上测试两组成功和两组拒绝，主动改变输入或已导出文件时会拒绝续跑。

本页记录 L1 主机生成结果。后续[四版原生重开与导出](native-readback.md)单独记录。未运行求解器。ENDTIM/DT 仅为算术比值，不预测结果帧数、物理响应、输出文件大小或模型可求解性。
