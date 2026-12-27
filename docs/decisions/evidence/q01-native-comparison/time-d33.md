# Q01 默认时间核对

[本轮结果](time-d33.json)使用当前 test_result_overview_native.py 中的默认入口，调用 result_info(path, native_check=True)，省略 native_scope。4.10.11、4.11、4.12、4.13、4.14 每版分别运行五个无图形作业。

| 样本 | 来源 | 每版状态数 | 每版判定 |
|---|---|---:|---|
| 穿板 | Ansys example-data | 16 | partial，缺失用户部件编号 |
| 弯曲壳 | lasso-python | 7 | succeeded |
| Bolt B | editOpeniGame | 102 | succeeded，标题按内部次序对应 |
| 长时序 | 测试自建，有用户编号 | 2,001 | succeeded |
| 长时序 | 测试自建，仅有标题序号 | 2,001 | partial，缺失用户部件编号 |

对输入、原生工作副本和独立的 LASSO 读取逐项复核，再将 inspect_model 原始回复中的时钟与主机完整时间向量比较。20,635 对时间全部落在各自容差内。允许绝对误差为最大状态时间绝对值的百万分之一。原始进程 unverified 只表示引擎未自行认证，最终依据为两份向量的独立比较。五版共 15 次 succeeded，10 次 partial。缺少用户编号的模型保留 part_identity=missing 与空标题，时钟吻合不会使编号得到确认。

[旧记录](evidence.json)保留其原始版本和旧判定，包含早期将穿板判为成功的反例。当前默认时间核对记录与可选的完整清点独立存放。
