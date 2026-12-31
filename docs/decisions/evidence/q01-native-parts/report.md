# Q01 显式配对的用户部件身份和属性

[五版读回记录](evidence.json)覆盖 4.10.0.1 至 4.14.0.1。公开穿板案例的 d3plot 没有独立的用户 PID 数组，五次 MCP `result_info` 都是 `partial`。只有明确提供配套关键字并通过下列核对，才能在本次分析中使用关键字上的 PID 和属性。未给原始 d3plot 补号，也没有开放单独结果的部件过滤。

## 检查了什么

输入来自 [Ansys 的 17 个结果文件及对应关键字](../q01-inventory/paired.md)。保留了原文件摘要。先用正 NSORT 的原始几何段、读取器和关键字核对节点号、参考坐标、实体号、部件号和八个有序角点。再独立打开 d3plot 和关键字，每次只把一个输入送入全新的 `run_script`。原生脚本只接收布尔值 `result`，从已打开的模型查询用户部件号、标题、部件的实体列表、节点、坐标和有序角点。结果侧另读末态活动实体与全时轴，关键字侧另存一份文本。没有把预期编号、标题或计数传给脚本。

五版共 10 次读回。每次均按用户编号核对 7,668 个节点、23,004 个坐标分量、5,664 个实体和 45,312 个有序角点。两个部件的成员集合不相交，合并后覆盖全部实体。按 EID 升序将 EID、PID 和八个角点编码为小端 int64，两条路径的摘要均为 `dd3db0736f2021e8dedc26ddf373d9afdeb9b8d7eb2cfde99b0485885121f03d`。16 个时刻的最大绝对差为 4.14e-6，按已有时间规则的上限为 7.01e-5 以下。

| PID | 标题 | SECID | MID | 节点 | 实体 | 末态活动 | 末态删除 |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | Projectile | 1 | 1 | 2,586 | 1,864 | 1,491 | 373 |
| 2 | Plate | 1 | 2 | 5,082 | 3,800 | 3,559 | 241 |

[校验代码](../../../../examples/workflows/paired_part_audit.py)核对了两条 PART 各 9 个字段、两条 MAT_PLASTIC_KINEMATIC 各 11 个字段和 SECTION_SOLID 的 5 个字段。旧版和新版注释对截面第 8 列的拼写不同，读取器按列名 `gaskeit` 记录。原来明确写入的值完全一致。每版有 21 处源空白在导出时变成显式零，清单保留在 `source_blanks_exported_as_zero`，源值仍为空。没有据此推断求解器的默认值或材料来源。

DataCenter 参考坐标相对容差为 1e-6，绝对容差为零。关键字和结果两次实际读取全部通过。另存文本里有 3 个分量超出该相对容差，最大绝对差约 5e-8。该差异单列，文本还要满足七位小数的半个末位界限且不能改变零值。文本坐标不参与配对判定。

## 两个身份控制和一个原生异常

4.13 重读两份 2,001 状态控制样本，时间逐点相同。缺用户 PID 的版本只有标题编号 5，原生登记号是 1，必须拒绝认领。显式存储用户 PID 的版本两端均为 5，标题一致。这两个构造样本只验证身份边界。

首次 4.13 批次在完成穿板案例后，尝试读取 [Bolt B 混合模型](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)。模型含 784 个实体、648 个壳和 70 个梁。作业 `82a9a97510cf4f71942b1298722f8a38` 在 `runpython "bootstrap.py"` 回显后异常退出，返回码 3221226356。日志无法定位具体函数。无超时、完成标记、登记表或发布文件。核对 Windows Job、PID 30600 已退出、103 个源文件和暂存文件的摘要、配置源和程序身份。首次批次标记为未完整结束，两个控制样本在新批次单独完成。未重跑混合探针。[配对入口](../../../../examples/workflows/paired_part_inventory.py)在提交原生请求前拒绝混合网格、非正 NSORT、属性布局不支持或连通性不符的输入。

## 离线回归

无论是否启用原生对照，配对入口都会先核对 `result_info` 中未确认的标题编号与 `part_titles_ids`。两者顺序可以不同，编号须唯一且集合相同，读取器中的标题须保持为空。标题编号不用于认领用户 PID。入口还核对状态数与时间数组长度、选中末态的时刻、实体总数和删除数。末态活动记录须逐个对应实体，零表示删除，正整数表示活动。

[合成测试](../../../../tests/test_paired_part_inventory.py)用模拟调用确认上述数据不符时不会提交原生脚本，也不会生成汇总。模拟原生读回另核对全时轴和末态活动 EID 集合，活动数量相同但成员不同也会拒绝。

## 2026-12-31 的 4.13 复测

在 `2e25432d` 上叠加 Q01 和 Q05 的未提交改动后，通过 full 入口对同一穿板案例单独复测。4.13.0.1 的结果作业 `ce6723aa72174132a08e2b4fdf0b6903` 与关键字作业 `1828e793aaa64f04b11fb072e008781c` 核对了全部 5,664 个实体，归属与有序角点摘要与上表相同。两个部件分别删除 373 和 241 个实体。16 个时刻的最大绝对偏差为 4.14e-6。读取器作业 `e64d9524b43848fbbe8e469af07c3146` 仍为 `partial`。这一次没有重跑其他四版。

按 LF 换行计算的 SHA-256 为 `0c2f9b8526450bf407da02cd0e68bf4dd88bb82006529fa0a5a63fc5a4b86a46`（paired_part_audit.py）和 `edb7cc243f34232088d1cc10bdf00d4812bb8618612b05540ef1d6bcb21047d8`（paired_part_inventory.py）。

## 如何复核

实际执行的项目版本为 `0c560c69f4985539f66a22ad3db11afe666f4641`。操作脚本从临时目录通过 stdio 调用该版本，归档保存其摘要。新增工作流使用同一份[内嵌原生代码](../../../../examples/workflows/paired_part_probe.py)复核原始作业，并以 full 和 compact 各完成一次独立主机调用。每条原生记录都核对暂存字节、脚本、回显、输出契约和清单。底层引擎状态为 `unverified`，只有完成契约和逐项数据核查后才采信。4.10 与 4.11 的两个版本字符串一致，但固定资源仍为 4.9.0.1，只有完全匹配已测可执行文件摘要才通过。4.10 至 4.12 用已有 SCL 用户号往返路径获取标题。

~~~powershell
python -m examples.workflows.paired_part_inventory D:/input/contact.projectile.k D:/result/d3plot D:/proof/paired-a --profile compact
python -m examples.workflows.paired_part_inventory D:/input/contact.projectile.k D:/result/d3plot D:/proof/paired-b --profile full --native-executable D:/lspp/lsprepost.exe
python -m pytest -q tests/test_paired_part_inventory.py tests/test_paired_part_evidence.py tests/test_sequential_parts.py
~~~

只支持声明范围内的单文件、实体、ELFORM 0、MAT_003 案例并要求完整的末态删除数据。此补证不扩大历史变量通道、模型格式、4.8 版本或混合网格的覆盖范围。用户未给关键字时，原有缺号与同目录数据库处理规则保持不变。
