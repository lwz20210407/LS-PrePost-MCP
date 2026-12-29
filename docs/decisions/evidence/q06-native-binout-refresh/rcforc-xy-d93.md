# RCFORC 的接触编号和两侧方向

[原五版实测](recheck-56.md)中，4.10.11 至 4.13 的 8 个接触结果请求因 SCLBinout 的侧标记未复位而被拒绝。四个版本现可用原生 XY 曲线交叉核对 `binout0000` 独立存储的 `y_force` 和 `x_moment`。4.14 沿用 SCLBinout。核对方式在执行前确定，失败不会改用另一种方式。

## 读取接触 2 的两侧反力

把 [Bolt B 的四个原始分片](../q06-native-binout/report.md)放在同一读取目录。下面是 full 入口的 `extract_database` 参数。compact 入口可用同一组参数直接执行。

~~~json
{
  "path": "D:/work/bolt/binout0007",
  "database": "rcforc",
  "component": "y_force",
  "entity_ids": [2],
  "units": "as_stored",
  "time_units": "as_stored",
  "native_check": true
}
~~~

返回的 CSV 使用 `entity_id` 和 `side` 共同标识曲线。`data.native_comparison` 中的 `owner` 应为 `binout0000`，`native_method` 为 `binaski plot`，`contact_columns` 为 `[[2,0],[2,1]]`。将分量改成 `x_moment` 即可核对对应力矩。第 38 个状态存储了以下数据，单位沿用原始文件。

| 接触编号 | side | 原生列标记 | Y 向反力 | X 向力矩 |
|---|---|---|---:|---:|
| 2 | 0 | Slave-2 | −45.1264877 | 0.03878021 |
| 2 | 1 | Master-2 | 45.1264877 | −0.04165649 |

两条力矩曲线并不互为相反数。逐状态读取和核对两侧能保留这个差异。

## 如何识别错误导出

4.13 的独立桌面会话读出了 Binout 面板 Rcforc Branch 的两个列表项，分别以 `S-2` 和 `M-2` 开头。原生命令使用这两个选择器，导出表头则写作 `Slave-2` 和 `Master-2`。旧版本有两种容易误判的输出。

| 选取方式 | 实际输出 | 对照结果 |
|---|---|---|
| 只给编号 2 | Slave-0 | 编号错误且只输出了一侧 |
| 把完整图例当作选择器 | Slave-0、Master-0 | 编号错误，两列均重复 side 0 的数值 |

每条错误曲线都能匹配 side 0 的全部 1,000 个值。仅核对数值无法确认接触侧。正确的选择器在四个版本上均能交换 Y 向力的列顺序，表头和数值同时换序。固定原始编号、侧、列顺序和分量后，还会逐状态核对时间与数值。

## 四版结果

每版分别对两个分量执行独立的 MCP 请求。4.11 使用 compact，其他三个版本使用 full。8 个请求共比对 16,000 个值，每个分量每版均有 1,928 个非零值。最大时间绝对误差小于 4.979e-11，Y 向力最大绝对误差小于 5.001e-10，X 向力矩最大绝对误差小于 4.923e-11。

[回执](rcforc-xy-d93.json)分列了两次错误导出、私有桌面原始记录、12 组命令诊断和 8 次 MCP 实测，并关联各自原先被拒绝的作业。保留历史原始状态。连同 [SPCFORC 复测](spcforc-xy-d90.md)，原先 24 次拒绝中已有 16 个请求通过独立路径验证。梁 ELOUT 仍需单独复测。
