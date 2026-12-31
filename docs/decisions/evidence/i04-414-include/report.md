# 4.14 共享 INCLUDE 的保存和重开

与[历史基线](../i03-414-baseline/report.md)相同的 9 项测试从 2 项通过、7 项失败变为 **9 项通过**。这次覆盖 4.14.0.1 的无图形批处理。没有验证 GUI、云图、求解或变换梁网格。

## 先定位空类型读数

在干净的 `c2c26ff3e1dbb299c0ad536a7e4790727daa1249` 工作树运行外部诊断脚本，分别启动两个独立进程。每次先读取节点、单元总数和各类数量，再对 SHELL、SOLID、BEAM 分别调用 `DataCenter.get_data("element_ids", type=kind)`。诊断脚本逐项记录异常，以便另外两类也能完成。两个进程都返回零，通用批处理引擎状态均为 `unverified`。实际结论来自模型预期与[逐类回执](observations.json)的核对。

| 输入 | 节点 / 单元 | 壳 | 实体 | 梁 |
|---|---:|---|---|---|
| [共享壳板](../../../../examples/native/include_transform/main.k) | 8 / 2 | 201、401 | 数量 0，SystemError | 数量 0，SystemError |
| 单个单位立方体，节点 1 至 8，部件 9 | 8 / 1 | 数量 0，SystemError | 911 | 数量 0，SystemError |

四次空类型调用均报告 `<built-in function get_data> returned NULL without setting an exception`。变换网格检查改为先验证各类型和总数。只有原生计数明确为 0 的类型才跳过编号数组读取，并把零长度写入原有连接关系摘要。非空类型须完整读取，逐个核对部件归属和节点连接。异常、计数不一致、未知部件成员及不支持的单元均阻止保存。

## 修复后的独立复验

实际运行时的 Git HEAD 为 `99be7d8c3f0c8c6f92f9a45b98e92de5b81505f9`，含已暂存的 `embedded.py` 和 `test_transform_domain_counts.py` 改动。工作树标记为 dirty。对应 Git 树对象为 `7308f90d98ce896372fedea9bc563ecadc53b2ee`。对照了运行器登记的全部 917 项文件摘要、暂存补丁及原生作业里的桥接文件。两次诊断没有使用这份修改后的桥接文件。

| 场景 | 项数 | 核对结果 |
|---|---:|---|
| 普通 INCLUDE | 1 | 4 节点、1 单元、部件 1，坐标误差为零 |
| 自由和定宽格式、共享变换、两种 stdio 入口 | 5 | 8 节点、2 单元、部件 301 与 601。保存重开前后的节点编号、坐标、连接和部件归属摘要一致，按 ID 与解析坐标比较最大绝对误差约为 1.19 × 10⁻⁷，单位沿用输入 |
| 重复截面 | 1 | 桥接读数成功，原生读入诊断识别 SECTION 1 重复，拒绝保存 |
| 平移和壳角点顺序的单独故障注入 | 2 | 仅在第二个进程读取副本期间注入改动。计数和部件相同，两次均在重开后拒绝，仅对应的坐标或连接摘要发生变化 |

两种 stdio 入口还各用一次错误预期部件 600 验证提前拒绝。共 11 次保存请求，6 次成功并各核验两份文件，5 次按预期拒绝且无已验证产物。测试共启动 32 个无图形进程，包含 21 次模型检视、10 次节点列表和 1 次独立 SCL 读取。前述两个诊断进程单列。配置原件未修改。用时 150.16 秒，另有 2 条 JUnit 属性格式警告。该次能力表仍标记 `best_effort`，仅能据此认定表中行为。

## 复现

在仓库根目录使用安装了项目测试依赖的 Python，准备已初始化的可信可执行文件 `$exe` 和全新的本地目录 `$out`。原生测试需显式选择。第一条 pytest 仅检查主机反例及历史证据。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
python -B -m pytest -p no:cacheprovider -q tests/test_transform_domain_counts.py tests/test_transform_414_evidence.py
python -B -m pytest -p no:cacheprovider -q --tb=short --run-native --native-strict --native-executable "$exe" --native-output "$out/tree" --junitxml "$out/tree.xml" tests/test_transform_roundtrip_native.py tests/test_transform_stdio_native.py tests/test_transform_fault_native.py
```

摘要保留输入和程序版本、作业标识、清单摘要、计数、差异及失败阶段。原始配置、机器路径、日志、完整脚本、模型副本及本机作业文件留在仓库外。
