# Q06 接触两侧的 NCFORC 节点时程

[原始 binout](https://github.com/saudbinayed/binout/blob/345d6997514059baf0c4e1f0608dafef9c43ee7d/LS-DYNA-sample/binout) 含接触 1 的两条独立分支。主侧 60 个节点中选 4172，从侧 280 个节点中选 240。存储列从零计数，分别为 30 和 239。[三次实测记录](observations.json) 包含来源、输入摘要、执行树、六次读取及三次原生作业的标识和产物摘要。

| LS-PrePost | MCP 入口 | 原始列 | 主侧极值 | 从侧极值 | 对照点数 | 时间和值的最大绝对差 |
|---|---|---|---:|---:|---:|---:|
| 4.13.0.1 | compact | y_force | 33,794,516 | −33,614,620 | 276 | 0 |
| 4.14.0.1 | compact | y_force | 33,794,516 | −33,614,620 | 276 | 0 |
| 4.14.0.1 | full | pressure | 3,379,444,224 | 3,375,703,808 | 276 | 0 |

每次实测都用 MCP 的 `extract_database` 分别指定分支和节点，再由 `run_script` 在独立进程内调用 SCLBinout。客户端核对完整的两侧登记表，对每个选中节点检查 138 个状态的 ID、接触侧、序号、时刻和值。三次实测的程序都使用独立配置目录。两版 y_force 的原生样本 CSV 逐字节相同。实测执行树为 `13213cf9d79c264e5c8cc51e02b189b3e8c662db`。后续将共用检查移至 `registered_readback.py`，已用这些留存作业复核。原生实测版本仍按原树登记。

在仓库根目录将 src 和仓库根加入 PYTHONPATH，安装结果读取依赖。先把上述源码库中的 binout 单独放进输入目录。每次选择新的输出目录。去掉原生程序选项可以只做 MCP 读取与 LASSO 列对照。

```text
python -m examples.workflows.nodal_contact input/binout 1 y_force output-y --master 4172 --slave 240 --native-executable <exe>
python -m examples.workflows.nodal_contact input/binout 1 pressure output-p --profile full --master 4172 --slave 240 --native-executable <exe>
```

单位沿用文件原值。每对极值分别取自两个节点，不能据此判定整组接触力平衡。客户端拒绝两侧共用节点号、两侧时轴不一致、分支分散在多份分片或重复节点的输入。这里没有验证其余 338 个节点的原生数值、同一模型的 MPP 与 SMP 等价性或全部 Q06 数据库。
