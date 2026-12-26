# 同一块壳板的两个实例能否保真另存

2026-12-26 在 Windows 上对 I01、I03、I04、P11 做本地开发验证。首批三版各 7 项通过，使用同一份测试与产品源码。基线为 `4a859a4` 加本地改动。详见[本次摘要](local-results.json)，其中保留实际 Git 基线、未提交标记、源码快照、执行文件摘要、作业 ID、两种格式的网格摘要和读回坐标。原始日志与本机路径留在仓库外。任务仍为部分实现。

## 手工复现

先按[安装说明](../../../INSTALL.md)设置可执行文件、可读根目录和独立工作目录。将[主文件](../../../../examples/native/include_transform/main.k)与[壳板](../../../../examples/native/include_transform/plate.k)放在同一可读目录。调用 MCP 的 `save_model`，将下面的示例路径替换为主文件的绝对路径。

```json
{
  "model": "C:/models/include_transform/main.k",
  "expected_counts": {"nodes": 8, "elements": 2},
  "expected_part_ids": [301, 601]
}
```

成功时检查 `status` 为 `succeeded`，`checks` 中 `native_transform_geometry` 为 `passed`，`data.differences` 为空。输出主文件为 `data.main`。将这个路径交给 `list_nodes` 可以逐点读回。主文件中仍有两处引用，副本仅含一份共享的 `plate.k`。重复引用信息保留在 `warnings` 中。

| 原始板上节点 | 实例 1，平移 (10, −2, 3) | 实例 2，绕 Z 轴旋转 90° |
|---|---|---|
| 1 | 101 (10, −2, 3) | 201 (0, 0, 0) |
| 2 | 102 (11, −2, 3) | 202 (0, 1, 0) |
| 3 | 103 (11, −1, 3) | 203 (−1, 1, 0) |
| 4 | 104 (10, −1, 3) | 204 (−1, 0, 0) |
| 壳单元 | 201，依次连接 101–104，Part 301 | 401，依次连接 201–204，Part 601 |

测试用手算坐标逐项比对原生读回，绝对容差为 10⁻⁶。程序在保存前和重开后另行比较完整节点编号、原生坐标、单元连接、Part 归属的 SHA-256，要求同一安装下逐项相等。重开时直接在另存目录使用原主文件名，核对打开路径，禁止再次把文件名改成临时别名。

## 原生验证范围

| 实测文件版本 | 固定列、逗号分隔 | 重复截面 | 普通及变换模型走 I04 流程 | MCP 完整、精简工具集 |
|---|---|---|---|---|
| 4.11.0.1 | 2 通过 | 1 正确拒绝 | 2 通过 | 2 通过 |
| 4.12.0.1 | 2 通过 | 1 正确拒绝 | 2 通过 | 2 通过 |
| 4.13.0.1 | 2 通过 | 1 正确拒绝 | 2 通过 | 2 通过 |

首批每版共 28 次无图形调用，包括 17 次模型检查、10 次读节点和 1 次独立 SCL 读取变换主文件。SCL 单独核对节点数。手算值与网格摘要负责验证几何和连接关系。每种 MCP 模式还把预期 Part 601 改成 600，断言失败且没有已验证产物。重复截面的对照只去掉两个实例的截面偏移。原生进程以 0 退出，仍报告截面冲突，程序在保存前据此拒绝。

另做[重开时的故障注入](../../../../tests/test_transform_fault_native.py)。只在原生进程读取另存副本期间改变文件，读取结束后恢复原字节。分别将 X 向平移量从 10 改为 11、将壳单元连接从 1–2–3–4 改为 1–4–3–2。两次原生读取都成功，节点数、单元数、Part 编号相同。三版均在 `after_reopen` 阶段分别报告 `coordinates` 和 `connectivity` 差异，未返回已验证产物。

4.11 的文件与产品版本均为 4.11.0.1，固定资源为 4.9.0.1，保留冲突提示。4.13 的默认内嵌 Python 载入 `_ctypes` 失败，改用指向独立 Python 3.10 的临时配置副本。4.11、4.12 使用各自的现有配置作为副本来源。

这批[故障复验摘要](fault-results.json)单独保留新增测试后的源码快照、两次原生读取的作业 ID 和差异。新增 6 项全部通过。可执行文件超过 64 MiB，作业记录保留大小和修改时间，复核时据此核对并另算运行后的文件摘要，与首批一致。

## 重跑

在项目根目录的完整依赖环境执行下列测试。每种安装单独运行，指定相应配置和全新的仓库外输出目录。

```powershell
python -m pytest -q tests/test_public_corpus_manifest.py tests/test_transform_roundtrip.py
python -m pytest -q tests/test_transform_roundtrip_native.py tests/test_transform_stdio_native.py tests/test_transform_fault_native.py -m native --run-native --native-strict --native-executable "$env:LSPP_EXECUTABLE" --native-output "<新的外部输出目录>"
```

- [清单回归](../../../../tests/test_public_corpus_manifest.py)覆盖外部语料验收、诊断两个入口。主文件不变时，子文件等长改写或漏登记均在启动前拒绝。普通 MCP 调用不要求用户提供语料清单。
- [离线故障注入](../../../../tests/test_transform_roundtrip.py)分别改变四种网格摘要、删除摘要、修改已保存的子文件以及破坏变换卡。无产物的失败可通过 `error.message` 和 `data.differences` 定位。
- [实机读写](../../../../tests/test_transform_roundtrip_native.py)和 [MCP stdio](../../../../tests/test_transform_stdio_native.py)使用项目自有壳板。首次三版本测试后，补测的 4.10.11 通过 7 项正常和拒绝路径断言、2 项故障注入。首次 4.10 原始参考读入因相对路径找不到 plate.k 而失败，修复参考读入目录后 9 项均通过。

[4.10.11 明细](installed-410.json)记录此次安装后的测试名称、版本、Git 工作区状态及故障定位字段。

## 从原始案例恢复到独立读回

历史来源可追溯至 `429b72e` 和 `c3a59f6` 的公开语料登记。原始目录是 LSTC 的 S-ALE 示例区。取回 [026 的 2bagstrim.tar](https://web.archive.org/web/20240110133159id_/https://ftp.lstc.com/anonymous/outgoing/hao/sale/models/meshtrim/2bagstrim.tar) 与 [066 的 salemerger.tar](https://web.archive.org/web/20220120094542id_/https://ftp.lstc.com/anonymous/outgoing/hao/sale/models/meshmerge/salemerger.tar)，分别核对 5 个和 3 个文件。两棵输入树都与历史摘要完全一致。第三方文件和本机日志留在外部。

本机为 30 个已恢复案例的 99 个文件新建清单。从中选择 22 例在 4.13 上实测，20 例通过，2 例未通过。历史 100 例的统计不变。[逐例记录](recovered-cases.json)区分干净版本和工作区复验，保留源文件树、实际作业和未通过项。

| 案例 | 4.10.11 | 4.11 | 4.12 | 4.13 | 核验重点 |
|---|---|---|---|---|---|
| 006 | 通过 | 通过 | 通过 | 通过 | 28,677 个节点，包含上级目录的相对引用 |
| 026 | 通过 | 通过 | 通过 | 通过 | 797 个节点，588 个壳和 102 个实体。用单元类型和编号共同标识跨类型同号单元 |
| 066 | 部分 | 部分 | 部分 | 部分 | 306 个节点，294 个单元。四版均报告 SET_NODE_GENERAL 1001 对 ALE_STRUCTURED_MESH 2 的引用未解析 |
| 050、074 | 未测 | 未测 | 未测 | 通过 | 变换模型逐点读回 |
| 010 | 未测 | 未测 | 未测 | 拒绝 | 重新解析时 fceNom 表达式中的 stim 未定义 |

4.10 的独立参考读取曾在 006、026、066 上报告相对 INCLUDE 无法打开。现在它先照原相对目录复制完整输入树，逐文件比对摘要并重新预检，随后从副本主文件目录启动原生 SCL 读取。没有改写原始路径。026 的验收还包括逐页比对所有节点及保存前后的网格摘要。

066 原件直接读入已有警告。4.11 另报两个 ALE_STRUCTURED_MULMAT_GROUP 缺失。四版另存前后的警告、几何、Part 和文件字节均匹配。服务返回 `partial`，必需的 `ale_mesh_references_resolved` 仍为 `missing`，严格验收计为失败。没有自动修补第三方模型。

## 单一改动对照

干净提交 `abcd445` 在 4.13 上用两份独立副本做了[诊断对照](diagnostic-controls.json)。没有对原模型写入，也不把对照结果计入原始案例的通过数。

- 066 的 `mesh_sale.k` 声明网格 1、11、12、21、22、31 和 32。第 108 行的 SALEFAC 引用 2。只在副本移除这一行后，警告消失，另存及几何重开通过。工程上仍需模型提供者确认目标网格，不能根据编号猜测。
- 010 的 `impedance.k` 在第 22、93、94 行使用 `stim`。读取原始树时已有 4 项参数警告。仅在副本声明测试值 0.5 后，警告消失，另存重开通过。这个数字只用于定位依赖，不代表物理输入。

## 额外螺栓模型

4.13 还单独检查了 [Bolt A](https://lsdyna.synopsys.com/explicit-bolt-type-a/) 到 Bolt D 各自的显式、隐式版和 bolts001，共 9 例。每例均有 4 个文件，副本哈希、重开目录和节点单元数核对通过。这里只调用保存和读回，不能与上表的逐节点验收合并计算。公开输入与登记集合可能重叠。

当前覆盖字面量文件名、明确编号偏移、平移和旋转。梁、其他变换、自动偏移、求解器物理等价性和 GUI 仍需专门验证。不同版本的原生验证互相独立。
