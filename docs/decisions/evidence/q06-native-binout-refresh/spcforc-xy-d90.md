# SPCFORC 约束反力与力矩的原生核验

`extract_database` 读取 binout 时，使用 `spcforc` 和分量名 `x_force` 或 `x_moment`。开启 `native_check` 后，4.10.11、4.11、4.12、4.13 对 `binout` 或 `binout0000` 单独存储的 SPCFORC 分支使用 LS-PrePost 原生 XY 导出。4.14 继续使用 SCLBinout。程序在执行前根据版本和数据选择核验方式，失败时保留原始诊断。

## 使用示例

将 [Bolt B](../q06-native-binout/report.md) 的四份原始分片放在允许读取的同一目录内。即使指定 `binout0007`，程序仍会从实际存储该分支的 `binout0000` 读取数据。下面是 full 入口的 `extract_database` 参数。省略 `entity_ids` 可读取全部力节点。

~~~json
{
  "path": "D:/work/bolt/binout0007",
  "database": "spcforc",
  "component": "x_moment",
  "entity_ids": [100062, 100093],
  "units": "as_stored",
  "time_units": "as_stored",
  "native_check": true
}
~~~

这两个节点在 Bolt B 中的约束力矩都为零。核对真实非零力矩时，使用 [QD-CAE](nonzero-moment-d88.md) 的节点 34635、32040、34054、32044。对无编号文件 `binout`，四个节点对应的存储列按零起点依次是 113、0、80、2。请求顺序与存储顺序不同。

## 如何核对结果

- 核对 `data.native_comparison` 中的 `native_method`、`node_registry`、`owner`、`file_version` 和 `job_id`。XY 路径的 `native_method` 是 `binaski plot`。原生子作业目录保存原始的 `database-native.csv`。
- 力与力矩分别从 `force_ids` 与 `moment_ids` 匹配节点。首行核对原文标题的 60 字符字段及分量，次行逐列核对 `Time`、完整列名、节点编号及顺序。力列标记为 `T-`，力矩列为 `R-`。缺列、重排、重复时间、错误数值和多余数据均拒绝。
- 每个状态分别与 LSDA 存储时刻和主机读数比对，不插值。时间误差上限是该点参考时间绝对值的 1e-6 倍。每个值的误差上限是该点参考值绝对值的 2e-5 倍加该条曲线绝对峰值的 1e-6 倍。

[公开的 SPCFORC 提取脚本](https://www.diva-portal.org/smash/get/diva2%3A1029663/FULLTEXT02.pdf#page=47)列出了按编号选择节点和力、力矩分量的用法。[VTTI THOR](../q06-vtti-binout/external-curves.md) 的原始命令记录提供了 XY 表导出流程。4.13 初次诊断的两份导出因表头与早期 THOR 记录不同而被拒绝。[本轮回执](spcforc-xy-d90.json)保留原失败、后续诊断和正式接口运行的独立摘要。

## 四版复测

每版执行下面三个 MCP 请求。4.11 使用 compact 的直接调用，另外三版使用 full。时刻和数值均按文件原单位核对。

| 数据 | 节点数 | 状态数 | 每版比对点数 | 每版非零值 | 最大数值误差上界 |
|---|---:|---:|---:|---:|---:|
| Bolt B 约束力 X | 45 | 1,000 | 45,000 | 43,470 | 5.001e-12 |
| Bolt B 约束力矩 X | 2 | 1,000 | 2,000 | 0 | 0 |
| QD-CAE 约束力矩 X | 4 | 3,200 | 12,800 | 12,679 | 5.945e-8 |

四版共 12 次 MCP 调用、239,200 个核对点，时间误差均小于 9.53e-7。四版对同一请求的原始 XY 表逐字节一致。前两项对应[原五版矩阵](recheck-56.md)中的 8 次 SPCFORC 拒绝。保留原 24 次拒绝，其中 16 次 RCFORC 和梁 ELOUT 仍没有旧版本的原生验证路径。QD-CAE 的四次调用不属于原矩阵。
