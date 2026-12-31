# 从中英文请求到可复核的 LS-PrePost 产物

2026-12-26。按[操作示例](../../../../examples/workflows/engineering_request.md)预览方案，显式选择后执行。A10、A08、A05 和 I04 保持 partial，I08 沿用原有工具和兼容名称。没有增加 T1 工具或将客户端示例登记为 T2 配方。

## 如何找到操作

`search_workflows` 先尝试返回一条有明确范围的方案，再按原逻辑返回匹配教程。full 使用已发布的工具及其输入 schema。compact 先查找 `search_workflows`，经 `lspp_run_operation` 调用，再用 `lspp_describe_operation` 核对每个 direct 操作。客户端只允许本地审阅过的五种实现。发现和执行是两步，预览没有作业。

[52 条开发回归问题](discovery.json)在两个 stdio 入口各执行一遍。每个入口 25 条首项命中预期，27 条不推荐执行。例如“从RCFORC中找峰值和冲量”命中接触力，“设置接触力输出频率”和同时提及两个数据库的问题不选方案。开发集不能证明任意问法的召回率。A10 原有的[98 题公开索引重放](../a10-workflow-plans-refresh/report.md)逐题与 9f31fe9 基线一致，API 来源仍缺。I09 的[八场景参考重放](../i09-workflow-plans-refresh/report.md)只覆盖离线核验。

## 无图形批处理

[四版记录](matrix.json)绑定干净产品提交 `40e7816b8d396dee39346d0017aef55e34b7a1ce` 和源码快照。每个工况在每一版本使用一个入口，两种入口交替，保留实际提问、入口、摘要哈希、原生作业 ID 和关键产物标识。使用同一提交在两种入口发现的方案，依次在独立作业目录执行客户端。每个进程核对程序路径和文件大小、返回码、无超时、`c`、`-nographics` 与源配置未被改写，分版本比较可执行文件 SHA-256。进程退出之外，还须满足下列产物检查。

| 每版工作流 | 输入 | 原生进程数 | 复核内容 |
|---|---|---:|---|
| 1 次盒体网格 | A08 的 box_mesh | 1 | 5 × 1.5 × 2.25，核对八个独立角点和单个实体连接 |
| 5 次宏拾取 | 五个公开关键词模型 | 5 | 输入、查询、宏绑定、实际选中节点和整模导出 |
| 4 次接触力 | 碰撞盒的接触 48 | 24 | 每侧独立检验 X、Y、Z |
| 4 次截面力 | 头盔的截面 1 | 12 | 各工况检验 X、Y、Z，保留坐标系引用 33377 |
| 2 次末态峰值 | 螺栓和弹丸结果 | 4 | 原生时间轴和所选单元的 von Mises 时程 |

4.10.11 与 4.11 安装分别报告文件版本 4.10.0.1、4.11.0.1，固定版本字段均为 4.9.0.1。记录保留该冲突。4.12 和 4.13 报告 4.12.0.1 和 4.13.0.1。仅覆盖这些 Windows 可执行文件上的无图形路径。没有验证 GUI、会话、原生 Macro/Exec、所有脚本通道或所有版本的任意功能。

## 五个模型的节点身份

从[输入清单](models.json)的 `source_url` 获取压缩包，分别存为 `<case>.zip`。在仓库根目录运行下列命令。校验器只读这些已锁定哈希的归档，核对选点坐标、原始用户 ID、单元连接、所属 Part 和歧义数量。各例都是 Part 2，先用平面再用球域限定一个节点。

```powershell
python tools/verify_macro_models.py docs/decisions/evidence/a10-engineering-workflows/models.json "$archives"
```

| 公开输入 | 仅限定平面后的候选数 | 节点原始行序（从 1 开始） | 所选用户 ID |
|---|---:|---:|---:|
| [Contact Pipes I](https://lsdyna.synopsys.com/contact-pipes-i/) | 51 | 901 | 1560 |
| [Two Plates](https://lsdyna.synopsys.com/two-plates/) | 9 | 128 | 2034 |
| [Edge](https://lsdyna.synopsys.com/edge/) | 4 | 124 | 124 |
| [Contact Friction II](https://lsdyna.synopsys.com/contact-friction-ii/) | 4 | 186 | 256 |
| [Contact IV](https://lsdyna.synopsys.com/contact-iv/) | 2 | 184 | 184 |

## 力时程

[原文来源和复验命令](forces.md)与[独立复算值](force-reference.json)覆盖两个公开项目的八个工况。每版将 36 个主机作业的 CSV 和报告与原始 ASCII 逐行核对。共 12 条曲线、8,809 个样点。每批逐个比对 26,427 个力分量和 26,427 个累计冲量分量。原生只比较 XYZ。范数和梯形积分由客户端计算，另用标准库按原文有理数复算。保留接触两侧相加可达 1 N 的残差。

| 工况 | 单侧或截面样本数 | 合力峰值 | 峰值时刻 | Z 向末冲量 |
|---|---:|---:|---:|---:|
| crash-d12-p13 | 1001 | 174031.00003 | 0.000329872 | −1117.52033 |
| crash-d12-p15 | 1001 | 174984.00004 | 0.000329993 | −1107.52414 |
| crash-d12-p30 | 1001 | 175726.00001 | 0.000329874 | −1095.61632 |
| crash-d16-p15 | 1001 | 168462.00004 | 0.000329852 | −1113.10024 |
| helmet-r2 | 250 | 4.909983 | 11.3004 | −25.65627 |
| helmet-r3 | 250 | 4.402198 | 11.5003 | −24.38455 |
| helmet-r10 | 166 | 4.254820 | 13.5001 | −26.26498 |
| helmet-r12 | 135 | 3.596398 | 12.0003 | −17.82114 |

碰撞盒表列 SURFA 侧，单位依次为 N、s、N·s。头盔保持原存储单位，两个短记录不能外推到 250 帧。两组数据不能直接比较数值量级。

## 存活实体峰值与部件范围

全模型复验用[螺栓](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)和 [Ansys 弹丸](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)结果。用 LASSO 原始数组、存活标志和[独立应力张量计算](../../../../tests/test_field_metrics.py)核对场 CSV 中每个用户单元和时程的每个样本。螺栓 102 态，末态存活 784 个，单元 100058 的三轴度为 0.7842677405。弹丸 16 态，排除 614 个已删除单元后有 5,050 个，单元 1681 的三轴度为 3.649946542。原生对照不验证三轴度算法。

[按 Part 限定范围](part-peak.json)是随后在工作树进行的主机验证，单独记录客户端 LF 摘要。[原始分量对照](part-reference.json)含公开来源、用户 ID、三轴度及历史极值。用 [LASSO 排序测试数据](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/order_d3plot)区分全局与部件峰值。第 7 态全模型 16 个实体，Part 1000 和 2000 各有 8 个。全局和 Part 1000 的峰值均在单元 12，限制为 Part 2000 则在单元 14，三轴度 0.5505620272，等效应力末值 409.6946103。8 个存储点先平均应力分量，再求不变量。此例只检验数据排序和运算范围，不对多点和原生层建立对应。螺栓的 784 个实体全部属于 Part 10，单用它无法识别遗漏过滤的错误。

五项实测反例均未发布完成摘要。弹丸标题序号 2 无法确认，螺栓没有用户 Part 1，排序算例的 Part 3000 只有壳，Edge 未限定球域时有四个节点，碰撞盒接触 38 没有可用的三向力。各例的拒绝原因和已执行操作见[反例记录](part-peak.json)。
