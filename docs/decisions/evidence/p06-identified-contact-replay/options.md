# P06 接触编号、标题及 EROSOP 的原生回读

在 [固定检查驱动](../../../../tests/test_contact_check_recipe.py) 的 `test_explicit_contact_native` 上，五版分别串行执行 `check_model(native_contact=True)`。版本按实际二进制哈希与文件资源区分。4.10 和 4.11 的固定资源均标记 4.9.0.1，保留这一冲突。命令行模式未独立确认运行时版本。

## 首次失败与修复

[初次 4.13 记录](first-failure.json) 来自 `65c6664aa31bd18ea0d82a476e1b49158b7da6cd`。含编号的四例在间隙阶段实际返回 `0 nodes to surface penetrations for contact 1(17)`。解析器漏认了括号和编号，四次均按失败保留，未继续执行重叠阶段。无编号的侵蚀接触完成两阶段，共保留 7 次原生作业。修复在已核实的接触序号后匹配计划中的编号，错误编号或混合计数仍会拒绝。

[复测记录](options.json) 来自 `697188c77e727eee002844d48a96843b3463853b`。五类卡片每版各跑一次间隙计数、一次重叠计数和一次重叠向量导出。共 75 个原生作业，另有 75 个脚本准备和 75 个模型编辑作业。25 个间隙检查均无穿透。25 个重叠案例均按预期判为检查失败，成功取得完整的原生计数和向量。

| 接触卡及设置 | MCP 配置 | 间隙穿透数 | 重叠 A 面 | 重叠 B 面 |
|---|---|---:|---:|---:|
| 自动面面 ID 17 | compact | 0 | 9 | 1 |
| 自动面面 TITLE 17 | compact | 0 | 9 | 1 |
| 自动点面 ID 17 | full | 0 | 9 | 不适用 |
| 侵蚀面面 EROSOP 1 | compact | 0 | 9 | 1 |
| 侵蚀面面 ID 17 且 EROSOP 1 | compact | 0 | 9 | 1 |

TITLE 输入由同一份 ID 卡副本只替换关键字后缀得到，分别保留编辑保存件及实际输入的摘要。A 面为节点 101 至 109，B 面为节点 38，原生最大穿透量为 0.399997，模型单位未推断。主机端 B 向近似只搜索了 50 个候选节点中的 18 个，另有 32 个未搜索。该结果仅适用于这些已核对的单接触模型，不证明任意接触的全域覆盖。未运行求解器，未自动修复模型。

[离线回归](../../../../tests/test_contact_option_receipts.py) 逐案核查旧反例、25 个输入、五版程序、各阶段模型、命令、计数、向量、主机比较及原生执行区间。复测使用独立可写工作区和临时配置，逐版指定以下驱动的实际程序和独立输出路径。

```text
python -B -m pytest tests/test_contact_check_recipe.py::test_explicit_contact_native --run-native --native-strict --native-output <独立证据目录> --native-executable <指定版本程序>
```
