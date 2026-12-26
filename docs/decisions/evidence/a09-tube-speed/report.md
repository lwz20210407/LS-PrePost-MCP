# A09 · 轴向冲击初速度批量生成

[示例客户端](../../../../examples/workflows/tube_speed_sweep.py)在同一个薄壁管轴向冲击模型上改写一项输入。每一组从相同的原始文件开始，通过 MCP stdio `edit_keywords` 修改 `*INITIAL_VELOCITY_GENERATION` 的 `vz`，写出独立目录中的 `crash.k` 和 `mesh_tube.k`。不给输入文件打补丁，不合并 INCLUDE。

## 模型和单位

来源为 [LLK-LL/K-agent 的 crash 模板](https://github.com/LLK-LL/K-agent/tree/HEAD/skills/lsdyna-kfile/templates/crash)，项目公开语料中的 `extra-keyword-014`。需在同一目录放置[主文件](https://raw.githubusercontent.com/LLK-LL/K-agent/HEAD/skills/lsdyna-kfile/templates/crash/crash.k)和[网格文件](https://raw.githubusercontent.com/LLK-LL/K-agent/HEAD/skills/lsdyna-kfile/templates/crash/mesh_tube.k)。上游 HEAD 可能变化，程序只接受[观测摘要](observations.json)中记录的两份 SHA-256。缓存原件及衍生模型不随仓库分发。

原始 `crash.k` 第 3 行标题声明 mm-ton-s。第 99 行的注释还明确给出部件 1 的初速度 −10000 mm/s，即沿负 Z 的 10 m/s。项目 `KeywordDeck` 读取到唯一初速度卡，`STYP=2`、`ID=1`，`OMEGA`、`VX`、`VY` 和坐标系编号均为零。输入表给出正的速度大小，沿用原始方向，实际写入 `VZ = −1000 × speed_m_s`，以 mm/s 计。

## 两组参数

| 参数表 | 速度大小 | 实际 VZ | 已验证 |
|---|---|---|---|
| [九组高速输入](../../../../examples/workflows/tube_speed_study.csv) | 600 至 1000 m/s，步长 50 | −600000 至 −1000000 mm/s | compact 生成 9 组 |
| [九组低速对照](../../../../examples/workflows/tube_speed_reference.csv) | 6 至 10 m/s，步长 0.5 | −6000 至 −10000 mm/s | full 生成 9 组 |

高速组用于复核 A09 的单位换算和写入边界。原模型是薄壁管撞击刚性壁，原始工况只有 10 m/s。未评估材料、网格、时间步、接触或边界条件在这些速度下的物理适用性。未运行求解器，不提供仿真结果或速度建议。

## 使用

需要项目的 `pydyna` 可选依赖。以下命令在仓库根目录执行，两个结果目录均须位于输入模型目录之外。

```text
python -m examples.workflows.tube_speed_sweep --model "<input>/crash.k" --cases examples/workflows/tube_speed_reference.csv --profile full --output "<new-reference>"
python -m examples.workflows.tube_speed_sweep --model "<input>/crash.k" --cases examples/workflows/tube_speed_study.csv --profile compact --output "<new-study>"
```

每张表支持 1 至 50 项，列名固定为 `id,speed_m_s`。组名唯一，速度值用普通正十进制数，整数部分最多四位，小数部分最多三位，精度至 1 mm/s。可加 `--stop-after 3` 分段生成，然后用原命令去掉该选项并加 `--resume` 续跑。完成组会复核收据和两份文件的哈希。

`summary.csv` 逐组给出 m/s、写入的带符号 VZ、作业 ID、两份输出的路径和哈希。比如 `decks/01_reference_01/crash.k` 的 VZ 为 −6000 mm/s。打开模型时保留同目录下的 `mesh_tube.k`。原注释中的 10 m/s 说明原始值，批量生成时保留不变，以每份模型中的实际字段和汇总表为准。

## 核验范围

两张表共 18 个独立作业。项目的命名字段接口按部件 ID 和 STYP 定位并重新读出 VZ。除第 102 行第 51 到 60 列以外，主文件与原始版本逐字节一致。网格哈希、相对文件名、INCLUDE 层级和其他所有速度字段均保持不变。低速组的最后一项与原始速度数值相同，字段排版可能改变。

本页记录 L1 主机写入和回读。生成器不启动 LS-PrePost 或 LS-DYNA。`python -m pytest -q tests/test_tube_speed_sweep.py` 可在没有原模型的环境中检查两张表、单位换算、保存的收据摘要、异常输入和输出目录变更。

## 4.13 原生重开

两组共 18 个输入均经 `save_model` 另存并重新打开，详见[重开记录](reopen.json)。每组分别启动两个无图形的 `inspect_model` 进程。第一个打开参数化模型，第二个直接打开保存目录下的根文件。逐组核对部件 1、1,968 个节点、1,968 个单元、根文件及相对引用的网格文件。重开时未展开 INCLUDE，原生程序也未重新导出模型。

主机通过命名字段读取保存件 VZ。LS-PrePost 在这里验证模型可读性与实体清单。两项检查均未运行求解器，不能据此推断载荷适用性或冲击响应。
