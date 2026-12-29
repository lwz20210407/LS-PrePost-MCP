# Q06 冲孔翻边刚体的全局 Y 位移

[Data4Collar V1.0.0](https://doi.org/10.5281/zenodo.18400421) 的 V01-01 模型在每个状态分别记录刚体 2、3、4 的编号。沿用[原始成员和校验记录](../q06-data4collar/report.md)，从 `simulation.7z` 的内层归档读取 `V01-XX/V01-01/binout`。本次核对该成员的 CRC32、SHA-256 和 104,315,871 字节长度，未校验完整外层归档。

## 调用方法

将 `path` 指向单个未分片的 `binout`。完整入口调用 `extract_database`，精简入口通过 `lspp_run_operation` 传入 `operation=extract_database`、`execution=direct` 和下列 `arguments`。

~~~json
{
  "path": "D:/work/V01-01/binout",
  "database": "rbdout",
  "component": "global_dy",
  "entity_ids": [3],
  "units": "model_length",
  "time_units": "model_time",
  "native_check": true
}
~~~

刚体 3 位于原始表的第二列，回执中从零起算的 `stored_column` 为 1。共 10,001 个时刻，其中 10,000 个位移值非零。末态时间为 0.0021980160000058782，位移为 11.100000021092827。刚体 2、4 的同方向位移始终为零。时间和位移均沿用模型单位，无插值或换算。

## 按版本核对

| LS-PrePost | MCP 入口 | D99 | D100 | 原生 CSV 首行 |
|---|---|---|---|---|
| 4.10.11 | full | 通过 | 通过 | `,global_dy` |
| 4.11 | compact | 通过 | 通过 | `,global_dy` |
| 4.12 | full | 通过 | 通过 | `,global_dy` |
| 4.13 | full | 通过 | 通过 | `,global_dy` |
| 4.14 | compact | 未纳入 | 通过 | `global_dy` |

两批各自冻结源文件和可执行文件。[逐次回执](rbdout-xy-d100.json)保留每次读取和原生作业的标识、配置、命令、原生录制及两份 CSV 摘要。独立审计逐状态读取 LSDA 的 `ids`、`time`、`global_dy`，核对固定列身份。每次 MCP 导出的时间和位移均与原值逐点相等，原生数据与原值转为单精度后逐点相等。最大时间绝对差为 1.164e-10 以内，最大位移绝对差为 4.765e-7 以内。时间容差为原时刻绝对值的 1e-6 倍，位移容差为该点绝对值的 2e-5 倍加全程最大绝对值的 1e-6 倍。

4.10.11 和 4.11 的固定版本资源都为 4.9.0.1，记录中保留资源冲突标记。4.14 的文件、产品和固定版本资源必须同时为 4.14.0.1，两项冲突标记均须为假，录制头也要匹配本次构建。其余数据库沿用各自的版本策略。

## 保留两次首行拒绝

第一次在 4.13 上预期原生首行带有 60 字符模型标题，实际标题栏为空。第二次在 4.14 上按四个旧版的格式验证，原生首行省略了标题栏和开头的逗号。两次拒绝分别保留为 `rbda` 和 `rbdb`，均未计入两批 MCP 通过记录。

五版都未在 CSV 中写入模型标题。回执的 `source_title` 来自原件和隔离副本的 LSDA 元数据，`native_title_present` 为假。两行表头、逐行录制的命令、刚体编号、列号和时程共同限定曲线身份。[回归测试](../../../../tests/test_native_rbdout_xy.py)覆盖错号、换列、标题或命令变化、版式混用、时刻偏移和非数值等拒绝路径。

本次范围限于单一刚体的 `global_dy`。Q06 全部数据库的原生一致性和同工况 SMP、MPP 对比仍需独立证据。
