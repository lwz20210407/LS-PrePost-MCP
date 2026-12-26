# Q03 对照相邻壳应力状态

[客户端](../../../../examples/workflows/shell_state_pair.py)按用户 Part ID 和存储点提取两个指定状态的壳应力，在每个状态分别检查存活单元，再对指定的单元用户 ID 计算等效应力变化。按状态号读取，保留原始时间精度。适用于已知 Part ID、明确存储点、含删除标志的普通多层壳结果族。命令仅使用主机读取器。

## 用法

从源码仓库根目录运行，需安装项目的 LASSO 读取器依赖。`$plot` 指向单独结果目录里的 `d3plot`，同目录包含配套续卷。为每次运行指定一个新输出目录，位置在结果族外。

~~~powershell
python -B -m examples.workflows.shell_state_pair "$plot" --states 6 7 --part-id 1 --point 3 --entity-ids 14757 5851 16050 --profile compact --output shell-p1
python -B -m examples.workflows.shell_state_pair "$plot" --states 6 7 --part-id 3 --point 3 --entity-ids 16051 17493 --profile full --output shell-p3
~~~

`change.csv` 给出指定单元在前后两态的等效应力和后减前的差值。`summary.json` 记录源文件摘要、两态时间、删除标志、零张量数量与作业。每次通过 stdio MCP 调用四次 `extract_field`，对当前部件的全部存活壳分别导出六分量张量和 von Mises 的 CSV、NPZ。指定的 1 至 1000 个单元必须在两帧均存活。缺行、重复 ID、混入其他部件、相同时间或未确认删除标志会拒绝对照。存储点与状态均从 1 计数。没有推断物理层名、模型单位或失效原因。

## 公开输入和复核范围

输入来自 trailblazingfive 的 [honeycomb-crushing 固定版本](https://github.com/trailblazingfive/honeycomb-crushing/tree/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/ls-dyna-model)。仓库附 [CC BY-NC-SA 4.0 许可](https://github.com/trailblazingfive/honeycomb-crushing/blob/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/license.txt)。仅在适用许可范围内本地复验，使用者需留意[署名、非商业及相同方式共享条款](https://creativecommons.org/licenses/by-nc-sa/4.0/)。本例只记录复验方法、输入身份与检查摘要。原始模型、结果卷、场值、导出件和原始日志均不随仓库分发。使用原名 `d3plot`、`d3plot01`、`d3plot02`，核对[摘要记录](observations.json)中的 SHA-256。

服务端版本 `2a14d59`，读取器 LASSO 2.0.4，双精度共 7 态。第 6、7 态时间差为 4.745712138196079 × 10⁻⁸ 个模型时间单位。主标题包含非 UTF-8 字节，读取器报告 `UnicodeDecodeError`。保留警告并按数值 ID 识别实体，无标题匹配或标题修复。

| 配置与部件 | 每态存活壳 | 原始非零标志 | 每态第三点零张量 | 指定单元中发生变化 |
| --- | ---: | ---: | ---: | ---: |
| compact，Part 1 | 10,200 | 1 | 0 | 3 / 3 |
| full，Part 3 | 1,443 | 2 | 1,443 | 0 / 2 |

两部件的所有状态中，原始非零标志恰与部件内部序号加一相等。标志 2 对应用户 Part 3。若按等于 1 判活，就会错误遗漏 1,443 个零应力壳。此组没有删除样本，删除与错误归属另用自建反例测试。

共 8 个主机作业和 16 份导出件。客户端调用共享 `read_field` 后按用户 ID 重排并对照存储数据，另用正应力两两之差及三项剪应力计算 von Mises。独立脚本不导入项目代码，直接读 CSV 和 NPZ，按原始六分量构造对称矩阵，经特征值差复算等效应力。张量逐值一致，标量 CSV 与 NPZ 分别用相对容差 5.1 × 10⁻⁹ 和 2 × 10⁻¹²，绝对容差为零。两条主机核对途径共用 LASSO 解码，不能据此声称原生 LS-PrePost 数值一致。

## LS-PrePost 4.13 单独对照

使用已有的 [tensor_sampling](../../../../examples/workflows/tensor_sampling.py) 对同一结果族的第 7 态发起独立对照。需要可用的 LS-PrePost、对应的独立配置和新的输出目录。仅以下两条命令启动原生程序。

~~~powershell
python -B examples/workflows/tensor_sampling.py "$plot" --family shell --state 7 --part-id 1 --entity-ids 14757 5851 16050 --output native-p1 --native-executable "$exe"
python -B examples/workflows/tensor_sampling.py "$plot" --family shell --state 7 --part-id 3 --entity-ids 16051 17493 --selectors mid --output native-p3 --native-executable "$exe"
~~~

[原生对照记录](native.json)对应同一提交和文件版本 4.13.0.1，含六个额外的主机存储点读取作业和四个无图形 SCL 作业。核对了三卷输入、原生原始 CSV 和服务端 CSV。每一行的状态和时间均匹配第 7 态，并确认在时间容差内不会误认第 6 态。两组均记录标题解码警告。

- Part 1 的三个指定 ID 按六个分量匹配，`mid → 1`、`inner → 2`、`outer → 3`。相对容差 2 × 10⁻⁵，每个分量另加本次所选 ID 中该分量原生绝对值最大值的百万分之一。匹配处最大绝对差依次约 2.592、3.387、7.938 个模型应力单位。只能推断这一状态和这组 ID 在所给容差内的对应关系。
- Part 3 的两个指定 ID 在 `mid` 得到全零六分量。同时匹配三个存储点，无法分辨唯一层号。第二条命令应返回退出码 2，`comparison.json` 的状态为 `rejected`，四个原生提取作业本身均成功。
