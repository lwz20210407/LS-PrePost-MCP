# Q06 核对非零约束反力矩

使用 [qd-cae 原始 binout](https://github.com/qd-cae/qd-cae-python/blob/805e19645c2acaf8725194a0803e2e86fda7201d/qd/cae/dyna_cpp/dyna/binout/lsda/binout) 与[同目录的 binout0001](https://github.com/qd-cae/qd-cae-python/blob/805e19645c2acaf8725194a0803e2e86fda7201d/qd/cae/dyna_cpp/dyna/binout/lsda/binout0001)。只有前者存储 SPCFORC，后者没有此分支。两份文件均核对了公开提交中的 Git blob、字节数和 SHA-256。

在 LS-PrePost 4.14 上执行 `extract_database`，选择 `spcforc` 的 `x_moment`，指定 `native_check=true`。读取单位与时间单位均为 `as_stored`。曲线按原始 `moment_ids` 定位。

| MCP 入口 | 节点选择 | 状态数 | 逐点核对 | 非零样本 | 最大绝对误差 |
|---|---|---:|---:|---:|---:|
| full | 34635、32040、34054、32044，按此顺序 | 3,200 | 12,800 | 12,679 | 5.943e-8 以内 |
| compact | 全部 114 个节点 | 3,200 | 364,800 | 361,373 | 5.960e-8 以内 |

独立复核逐个打开 LSDA 状态目录，按节点编号核对主机 CSV、原生表的状态序号、时间和数值。两次请求共有的四个节点在原始数组、原生读数和时刻上逐位一致。共覆盖 114 条不同的曲线，其中包含这四条。两次对照最大时间差均为 9.532e-7 以内。沿用[五版实测的逐点容差](report.md)。

绝对值最大的力矩出现在第 2,624 个状态，节点 34054，时刻 26.230188645790285。文件值为 -1.325509465875094，两个入口的原生结果均为 -1.3255094289779663。

[原生回执](nonzero-moment-d88.json)绑定两个 MCP 作业及各自的原生子作业、配置和结果摘要。本次补充 4.14 的非零力矩实测，保留其他四版原有 SCL 拒绝。此处没有同工况 SMP 对照。
