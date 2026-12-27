# 穿板结果与关键字的部件归属核对

仅有 d3plot 时，`result_info` 仍返回 `partial`。Ansys 发布的文件包含标题记录，缺少独立的用户 PID 数组。后续进行部件选择时，需要明确提供相配的关键字和结果文件。此例中的部件归属只对该文件组合有效。

## 可重复输入

[Ansys 示例说明](https://github.com/ansys/example-data/blob/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile/README.md)标明该数据来自 LSTC 的 Projectile Penetrating Plate 案例。[结果目录](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)提供一个主文件和 16 个状态文件，逐个核对发布版本的 Git 对象和本机输入 SHA256。该发布仓库采用 MIT 许可。另从 [LS-DYNA Eroding 案例](https://lsdyna.synopsys.com/eroding/)取得[原始关键字压缩包](https://lsdyna.synopsys.com/wp-content/uploads/2023/01/contact.projectile.k.gz)。本仓库只保留[验证记录](pair.json)，未转发输入文件。

| 文件 | SHA256 |
|---|---|
| `contact.projectile.k.gz` | `b4933c1089244436eef041e3af58f2610e1b7f618bb0f9cce37bcffb58889662` |
| `contact.projectile.k` | `1cb05cf9205f4c107d77d7bdda8d5878d5ea10deeac5aa971b413340143a4183` |
| `d3plot` | `743d026b2b4e76830079dae0b5e65971a6e90db6254ff595eebca5902790e398` |

## 如何复现

解压关键字，保留结果文件族名称。输出目录必须是两份输入所在目录以外的新路径。在仓库根目录执行以下命令，每次选一个新的输出路径。

~~~powershell
python -m examples.workflows.paired_inventory D:/inputs/contact.projectile.k D:/results/d3plot D:/proof/paired-a --state 16 --point 1 --profile compact
python -m examples.workflows.paired_inventory D:/inputs/contact.projectile.k D:/results/d3plot D:/proof/paired-b --state 16 --point 1 --profile full
~~~

[配对流程](../../../../examples/workflows/paired_inventory.py)分别通过两个 MCP 入口调用 `result_info` 和未指定部件筛选的 `extract_field`。输出的 `inventory.json` 保存输入身份、作业号和部件计数，`solid-stress.csv` 保存活跃实体的用户编号、来自关键字的部件号、原始应力六分量和活跃标记。整个过程不启动原生程序或求解器。主机测试树为 `45e5a6cdb8829a5540182a58584e55055439da2b`。设置 `LSPP_PROJECTILE_DECK` 为解压文件路径、`LSPP_CORPUS_DIR` 为包含已登记 Ansys 结果的语料目录后，可运行 `python -m pytest -q tests/test_sequential_parts.py tests/test_paired_inventory_evidence.py`。

## 如何证明归属

[LS-DYNA Database Manual 2014 年 3 月版，第 17–19 页](https://www.dynasupport.com/manuals/additional/ls-dyna-database-manual-2014/%40%40download/file/ls-dyna_database_Mar2014.pdf#page=18)区分了连续部件编号与任意部件编号的记录布局。本例是 8 字节字长，编号区从字节偏移 592352 开始。NSORT 为 1，NARBS 为 13348，符合 10 个控制字、7668 个节点编号、5664 个实体编号和 6 个保留字的布局。末尾保留字不用于证明 PID。

[几何比对](../../../../examples/workflows/sequential_parts.py)逐一核对了 7668 个节点、23004 个初始坐标、5664 个实体的用户编号和 45312 个有序角点编号。坐标最大差为零。所有实体的连接记录第九字均与按实体用户编号查到的关键字部件一致，两个标题随后分别与关键字标题吻合。输入顺序可以变化。节点、角点顺序、部件归属、标题、编号区布局等任一项不符即拒绝。本流程仅覆盖传统 64 字控制区、单个实体网格、连续部件编号及完整的单文件关键字。

## 第 16 态、第 1 存储点

| 关键字部件 | 活跃实体 | 已删实体 | 最高等效应力，原单位 | 一个达到峰值的实体 |
|---|---:|---:|---:|---:|
| 1 Projectile | 1491 | 373 | 0.0178121913 | 1722 |
| 2 Plate | 3559 | 241 | 0.0100000000 | 2276 |

两个入口生成的 CSV 逐字节相同。独立全量读取核对 5050 个活跃实体的 30300 个应力标量，全部相等。再用主应力计算等效应力，部件峰值最大绝对差为 5.21×10⁻¹⁸。板件有 33 个单元的计算值严格并列，取其中编号最小者列入表格。若将与主应力复算峰值相差不超过 10⁻¹⁴ 的结果一起列入，则有 278 个近似峰值，不能据此确定唯一热点。
