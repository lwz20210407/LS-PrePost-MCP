# P06.4 显式移动接触体并复查副本

2026-12-27，干净提交 `b2056378519bb53c635469c5363f4ce5e91d0440`。在自有板块算例上给块体施加用户指定的刚性平移，对照原件、修正前副本和新模型。原生检查只读取输入，移动由独立的 `mesh_ops` 发起。未执行求解器。逐作业来源、原生回执摘要与穿透向量见 [观测记录](observations.json)。

## 工程操作

从仓库根目录使用 [独立示例](../../../../examples/workflows/contact_correction.py)。输入应为单文件、普通实体网格和一张已支持的 Part 对 Part 接触卡，两部件不能共用节点。位移使用当前模型的长度单位。首条命令仅作检查，第二条命令单独指定 A 侧部件、平移和坐标误差上限。两次均需使用全新输出目录。

```powershell
python -m examples.workflows.contact_correction --model $inputDeck --output $inspection --native-executable $exe
python -m examples.workflows.contact_correction --model $inputDeck --output $correction --native-executable $exe --part-id 2 --translate 0 0 0.6 --tolerance 1e-10
```

未提供原生程序时只报告主机几何判断。修正前副本位于 `work/before.k`，新模型相对路径由 `summary.json` 的 `correction.candidate` 给出。发生错误或复查仍有穿透时，请保留原件并检查所有回执。位移量应依据装配意图选取，示例不会根据某个节点的穿透向量自动移动整个部件。

## 逐项复核

板顶位于 4 mm，块底从 5 mm 降至 3.6 mm 以制造穿透。单张 `*CONTACT_ERODING_SURFACE_TO_SURFACE` 的 A 侧为块体 PID 2，B 侧为板 PID 1。主机沿 A 到 B 检出 9 个候选。原生双向检查另检出板上的节点 38。

| LS-PrePost | MCP | 修正前原生读回 | 修正后原生读回 | 进程数 |
|---|---|---|---|---|
| 4.13.0.1 | full | A 侧 101 至 109，B 侧 38，最大 0.399997 mm | 0 | 3 |
| 4.14.0.1 | compact | A 侧 101 至 109，B 侧 38，最大 0.399997 mm | 0 | 3 |

每次先计数，发现穿透后另启进程导出并核对十条向量。平移后用第三个进程读回明确的零计数。六个作业串行、无图形、独立配置，均正常退出。每个版本都逐行核对 27 个移动节点和 50 个未选节点，24 个单元的连接、非节点卡片及节点约束字段均保持。修正前原件和副本 SHA-256 一致，块底升至 4.2 mm，剩余间隙 0.2 mm。离线反例中沿同方向仅平移 0.1 mm 时仍检出 9 个主机候选，返回 `remaining`。

## 复现

使用对应版本、独立配置和串行作业窗口。以下两条命令各指定全新的外部证据目录。

```powershell
python -B -m pytest -q 'tests/test_contact_correction.py::test_explicit_correction_rechecks_native_contact[full]' -m native --run-native --native-strict --native-executable $exe413 --native-output $out413
python -B -m pytest -q 'tests/test_contact_correction.py::test_explicit_correction_rechecks_native_contact[compact]' -m native --run-native --native-strict --native-executable $exe414 --native-output $out414
```

该组验证覆盖单个独立实体的显式平移。其他接触形式、多卡片、共节点界面、网格局部变形、实际装配间隙要求和求解器接触行为均不在此结论内。
