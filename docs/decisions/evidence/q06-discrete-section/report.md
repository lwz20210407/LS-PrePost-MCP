# Q06 离散单元与截面时程

[原生作业与来源](observations.json)记录两份公开 LSDA 文件族、原始列名、单位声明、用户单元号与截面号，以及每个作业的摘要。每个文件族独占一个输入目录。首次运行和修复后复测均在 LS-PrePost 4.14.0.1 关闭图形的独立进程中执行。

- [PallavME 的六个 binout 分片](https://github.com/PallavME/binout-extraction-lassodyna/tree/f419f2541d6e5a046807bb8230c7b1c57fc3b427)中，DEFORC 仅属于 `binout0005`。本例 `irot` 对每个存储 ID 给出整数 0 或 1065353216。SCLBinout 独立返回两组登记表，分别与这两类标志对应的 12 个平移、15 个转动单元一致。其他标志布局会被拒绝。
- [qd-cae 的 binout 与 binout0001](https://github.com/qd-cae/qd-cae-python/tree/805e19645c2acaf8725194a0803e2e86fda7201d/qd/cae/dyna_cpp/dyna/binout/lsda)中，SECFORC 仅属于 `binout`。这里提取截面 1 的 Z 向力。第一条记录的时间非零，保留原始时刻。

| 入口与请求 | 原始列 | 实体数 | 状态数 | 样本数 | 非零样本 | 最大时间差 | 最大数值差 |
|---|---|---:|---:|---:|---:|---:|---:|
| compact DEFORC resultant_moment | resultant_force | 15 | 1501 | 22515 | 21000 | 0 | 0 |
| full DEFORC resultant_force | resultant_force | 12 | 1501 | 18012 | 18010 | 0 | 0 |
| compact SECFORC z_force | z_force | 1 | 3200 | 3200 | 3171 | 9.53115e−7 | 4.75990e−7 |

客户端先按选定实体类型解析列位置，再由 MCP `extract_database` 提取对应 ID 的原始列。平移合力与转动合矩共用存储列名，原始正负号保留。原生核对通过 MCP `run_script` 分别指定 `RESULTANT_FORCE`、`RESULTANT_MOMENT` 或 `FORCE_Z`。每个状态逐项检查实体、分组、时间与值。主机端 CSV 与 LSDA 原始列完全相同。三组的原生时间和值均与原始列转成 float32 的结果逐项相等，并满足既有的时间和数值容差。

## 保留的首轮失败

首轮生成的登记表把平移、转动或截面写成英文标签。原生进程返回 0，但脚本输出契约要求 CSV 数据行全部为有限数字，因此三次任务都失败。修复后在登记表用 1、2、3 区分三类，并在摘要中返回含义。调用者仍按名称选择。检查器、输入、读取器 CSV 和原生时程 CSV 不变。三次失败与三次复测分开记录，仅复测列入上表。

## 复现

在仓库根目录使用含结果依赖的 Python，把 src 和仓库根加入 PYTHONPATH。按来源下载原始文件至不同输入目录，保持文件名。每条命令使用新输出目录。省略原生程序参数时只执行主机端检查。

```text
python -m examples.workflows.discrete_section discrete/binout0005 deforc resultant_moment output-r --profile compact --native-executable <exe>
python -m examples.workflows.discrete_section discrete/binout0005 deforc resultant_force output-t --profile full --native-executable <exe>
python -m examples.workflows.discrete_section section/binout secforc z_force output-z --ids 1 --native-executable <exe>
```

用 `--ids` 指定一个或多个登记 ID。用 `--units` 和 `--time-units` 声明已有单位。客户端不进行单位或坐标系换算，不从三分量重算模长，也不把转动未知量按平移量解释。此项对照限于表中分量、样本和版本。目标库跨片合并、同工况 SMP 与 MPP 对照及其他数据库仍需单独验证。
