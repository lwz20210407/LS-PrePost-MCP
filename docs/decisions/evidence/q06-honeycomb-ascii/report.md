# Q06 蜂窝压溃的节点组力和刚体时程

[公开算例](https://github.com/trailblazingfive/honeycomb-crushing/tree/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/ls-dyna-model)由 trailblazingfive 发布，仓库声明 [CC BY-NC-SA 4.0](https://github.com/trailblazingfive/honeycomb-crushing/blob/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/license.txt)。实测使用该版本的原始 nodfor 和 rbdout，分别校验 Git 对象、大小与 SHA-256。这里保留测量记录和摘要，不分发求解结果或导出的行数据。

在干净提交 `8efc07c5290709cfabffbe11b0b29e7fccf75ac0` 上，完整及精简 MCP 各调用五次 extract_database。下表每行的两个导出文件逐字节相同。独立标准库进程再次从原文件读取数值并逐行核对全部十个 CSV，合计 637,676 行。

| 文件 | 分量 | 实际筛选 | 时刻 | 每份 CSV 的行数 |
|---|---|---|---:|---:|
| nodfor | z_force | 全部节点及其集合 | 501 | 316,131 |
| nodfor | z_force | 节点 6335，集合 6 和 7 | 501 | 1,002 |
| nodfor | z_total | 集合 6、7、5 的打印合力 | 501 | 1,503 |
| rbdout | z_velocity | 刚体 3，全局 Z | 101 | 101 |
| rbdout | c_rotation_acceleration | 刚体 3，局部 c 轴角加速度 | 101 | 101 |

317 个节点对应 631 个不同的节点与集合组合。保留每一个 set_id 才能区分重叠成员。以 math.fsum 对打印的节点力求和，在 1,503 个合力值中有 1,182 个与打印合力并非逐值相等，故直接输出原始 ztotal= 列。刚体部分另以独立逐列读取核验三项坐标及全局、局部的平动和转动列，共 39 个分量和 3,939 个样点。

## 调用与边界

将 path 指向实际结果文件，database 与文件同名，component 选用表中的值。units 和 time_units 传入 as_stored，native_check 为 false。节点组力可用 entity_ids=[6335]。提取合力时 entity_ids 对应集合编号。两个文件的时钟长度和范围均不同，未作同步、坐标变换、填零或单位换算。

本次仅覆盖 R6.1.0 的完整文本布局。未验证原生 XYPlot、其他版本文本格式或失效单元掩码，LS-PrePost CSV 导出仍需显式指定 source_kind。未启动 LS-PrePost 或求解器。

将 LSPP_HONEYCOMB_RESULTS 指向上述版本的 ls-dyna-model 目录，运行 python -B -m pytest -q tests/test_ascii_force_motion.py tests/test_ascii_force_motion_service.py tests/test_ascii_force_motion_corpus.py tests/test_ascii_force_motion_stdio.py。此次 63 项全部通过，无跳过。[机器可读记录](observations.json)包括两种 MCP 配置、作业号、列名、源文件和输出摘要。
