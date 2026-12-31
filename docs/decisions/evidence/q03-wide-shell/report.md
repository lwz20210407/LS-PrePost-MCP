# Q03 分批核对大组壳单元的应力

[wide_shell 客户端](../../../../examples/workflows/wide_shell.py)针对指定的一个状态和一个原生层，检查整个模型或一个用户 Part 中的全部存活壳。每个存储点用 `extract_field` 一次性导出该选择的 CSV、NPZ，沿用共享的删除掩码和 `read_field` 回读。若指定可执行文件，再按原始存储顺序将存活用户 ID 分组，逐组串行调用 `extract_native_fields`。单次原生请求仍最多 1,000 个 ID，最后一组允许不足 1,000 个。

## 使用

在仓库根目录运行，安装项目的 results 依赖，将源码根目录和 src 加入 PYTHONPATH。按[输入和验证记录](observations.json)准备两个独立的结果族目录，核对 d3plot 和全部数字续卷的 SHA-256。每次指定新的结果族外部输出目录。

~~~powershell
python -B -m examples.workflows.wide_shell "$honey/d3plot" --state 7 --part-id 1 --layer mid --output "$out/plan"
python -B -m examples.workflows.wide_shell "$honey/d3plot" --state 7 --part-id 1 --layer mid --output "$out/honey" --native-executable "$exe"
python -B -m examples.workflows.wide_shell "$qd/d3plot" --state 1 --layer mid --output "$out/qd" --native-executable "$exe"
~~~

第一条命令只核对主机导出，`reader_verified` 同时提供分组计划和暂存输入所需字节数。后两条需可用的 LS-PrePost 与独立版本配置，按顺序执行。每个原生作业另存一份完整输入，日志和结果额外占用空间。可用 `--batch-size` 指定 1 至 1,000 的整数，缩小分组会增加作业量，还可能产生无法单独区分层号的小组。

只有 `comparison.json` 中 `status=matched` 时才读取 `verified`，其中的相对路径指向该存储点覆盖全部存活 ID 的 CSV 和 NPZ。其数值来自读取器，原生作业作为对照。分量顺序为 xx、yy、zz、xy、yz、zx，保留模型应力单位。按原样存储坐标输出，未解释 CMPFLG。遇到多解、无解或各组不能一致认定唯一点时，退出码为 2，保留 `rejected` 和各候选差异。任何作业、输入身份或导出校验中断后均不能以散落的单批文件认定整组通过。

## 判定条件

- 状态和存储点均从 1 开始。要求显式的删除标记、普通非自适应结果族及全部存活 ID 的六个有限分量。未指定 Part 时按全体壳处理。指定 Part 必须有可确认的用户 Part ID 表。目标时刻与其他状态各自的相对容差区间不能重叠，半宽为该状态时刻绝对值的百万分之一。
- 使用 [tensor_sampling](../../../../examples/workflows/tensor_sampling.py) 校验 SCL、输入副本、无图形进程、命令回显和原始与发布 CSV。按用户 ID 对齐，所有行均要符合指定状态、时间和存活策略。最终检查各组作业 ID 唯一、文件版本一致，并复核工件、输入及用户 ID 的有序摘要。
- 对每个带符号分量，允许差值为存储值绝对值的 2 × 10⁻⁵ 加上对应原生分量最大绝对值的 10⁻⁶。每个小组单独定标，合并后全体再定标。每组和全体都必须只匹配同一存储点。这一要求会拒绝单组全零、其他组可区分的情形，也能避免另一组的高量级数值掩盖局部误差。

## 公开输入及复验

服务端使用 `b017fa74d917a125c60bd52605eeee14b0807165`，客户端和[测试](../../../../tests/test_wide_shell.py)单独按 SHA-256 固定。只调用项目 Service，不据此声明 stdio 路由或通用层号映射。未更改工具单次上限。用独立脚本直接从同一 LASSO 2.0.4 解码的数组检查每行六分量及 ID，分别读取 CSV 和 NPZ，主机两场共 12 件逐值相同。这两次主机检查共用同一底层解码器。

| 样本 | 状态 | 活壳 | 存储点 | 每种导出格式核对分量数 | 原生分组计划 |
| --- | ---: | ---: | ---: | ---: | --- |
| [蜂窝压溃](https://github.com/trailblazingfive/honeycomb-crushing/tree/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/ls-dyna-model) Part 1 | 7 | 10,200 | 3 | 183,600 | 10 × 1,000 + 200 |
| [qd-cae 拉伸样本](https://github.com/qd-cae/qd-cae-python/tree/805e19645c2acaf8725194a0803e2e86fda7201d/test) 全部 | 1 | 4,696 | 3 | 84,528 | 4 × 1,000 + 696 |

蜂窝第 7 态与第 6 态时间相隔约 4.75 × 10⁻⁸，两个时间区间可区分。标题解码警告 `UnicodeDecodeError` 已保留，选择按数值 ID 完成。qd 只有 t=0 一态，所有点的三个正应力和三个剪应力均为零，无法区分存储点。该结果含标题编号，缺少可确认的 Part ID，实际尝试 `--part-id 1` 或 `--state 2` 均在生成作业前被拒绝。两例均未包含真实删除行，删除、缺失标记、稀疏逆序 ID、时刻混淆、跨组混入和作业中断另有合成测试。

使用者须自行遵守 [trailblazingfive 蜂窝模型授权](https://github.com/trailblazingfive/honeycomb-crushing/blob/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/license.txt)及 [qd-cae 仓库许可](https://github.com/qd-cae/qd-cae-python/blob/805e19645c2acaf8725194a0803e2e86fda7201d/LICENSE.txt)。仅保留来源、摘要和复核结果，原件、场数据与命令日志不随项目分发。

## LS-PrePost 4.13.0.1 串行对照

按上述两个原生命令实测，另各执行了一次无原生的主机核对。独立脚本从磁盘复读原始输入、全部 12 个读取器作业的 CSV 和 NPZ、16 个无图形 SCL 作业的暂存副本、各作业的命令与删除状态、原始和发布的两个 CSV。逐行核对状态、时刻、层、ID 和全部候选点。两个原生命令的结果如下。

| 选择 | 批数 | 活壳行数 | 原生分量数 | 结论 |
| --- | ---: | ---: | ---: | --- |
| 蜂窝第 7 态，Part 1，mid | 11 | 10,200 | 61,200 | 每批和全体仅匹配点 1，退出码 0 |
| qd 第 1 态，全部壳，mid | 5 | 4,696 | 28,176 | 每批和全体同时匹配点 1、2、3，退出码 2 |

蜂窝的 61,200 个原生分量与存储点 1 的差值均非零。最大绝对差约 7.96105 个模型应力单位，在单元 10259 的 yy 分量，读取器为 −95,755,215.96105，原生为 −95,755,208。全体分量的最大相对误差约 1.1856 × 10⁻⁷，误差与允许值的最大比值在分批计算时约为 0.552%，整体计算时约为 0.548%。有 30,607 个原生值与把读取器值直接转换成 float32 的结果不同，本例不能证明具体舍入规则。另两个存储点分别有 10,200 行及 61,134 个分量超出整体容差。

qd 的 5 个原生作业均成功导出，三点全部为零，无法从这次数据确认层号。拒绝结果中不提供通过核验的输出路径。两组对照均只涵盖给定版本、选择器 mid、状态和输入。
