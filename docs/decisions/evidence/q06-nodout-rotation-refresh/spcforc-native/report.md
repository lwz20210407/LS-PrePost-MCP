# Q06 SPCFORC：具名原始节点曲线的有限原生对照

| 旧 current；原文件保留 | 原实际来源 | 原范围 | 新计数贡献 |
| --- | --- | --- | ---: |
| `docs/decisions/evidence/q06-rbdout-refresh/spcforc-native/evidence.json` | `de184cfb598084f856ef4bec5cd946c94ea62086` | 26 host / 34 CPP | 0 |

旧 ff515/7733/de184 的十八份暂存 input_data 已由 Root 另行审计清理；旧 proof/report/audit 按捕获当时保留。本报告六份新候选属于26dc公共批，未由本次审计删除。原始源和所有日志/曲线/清单保留，旧已清副本不是本次审计依赖。

| 已被本轮来源取代；原字节保留 | 原实际源码 | 原范围 | 本轮计数贡献 |
| --- | --- | --- | ---: |
| `docs/decisions/evidence/spc-policy-source-refresh/q06-spcforc-native/evidence.json` | `7733f5fc921c760265d723e19a5bda385a0898c5` | 26 host / 34 CPP | 0 |


本轮因 NODOUT 九个转动原始列及包装层说明更新而刷新实际来源。`results_target_tools.py` 是 Native30 的真实消费来源，docstring 字节变化也不能绕过当前源门禁。SPCFORC 六原始分量、中央版本策略、缺失力矩与容差合同均保留；本轮 Native 对照不作为 NODOUT R54 的证明。

旧 `ff5154421011c60aaa9c642ce1d155f6d2f5f778` 的 34 CPP 记录及报告原字节保留于 `docs/decisions/evidence/q06-spc-native-check/`，本轮当前 34 不包含旧数量。默认 SPCFORC/SLEOUT/NODOUT host 读取的所需三个产品文件均未改变，当前默认读取记录继续沿用其实际来源，未重复运行或改写身份。

Q06 仍为 **partial**。本记录提供有限 L2 数值对照：当前产品在干净提交
`26dc4eaff90f7409a2a01b53ffdade7920154c47` 上执行了 **26 个 host 请求、34 个 CPP**。
其中 18 个正向 host 成功；4 个真实故意错分量/错节点的 Native 导出成功后被父操作拒绝；
4 个缺失力矩请求在启动 Native 前失败。没有把历史探针或旧数字接口矩阵加入当前数量。
这不是 Q06 全库验收、物理标定、坐标基底或删除有效性认证。

## 捕获来源与历史分界

| 类别 | 实际产品提交 | 实际范围 | CPP | 结果 | 当前有效 / 已被取代 |
| --- | --- | --- | ---: | --- | --- |
| 历史：首个自由格式探针 | `a263eeb795facb15dda6afbc19fa3183fba11a7e` | 4.13，自有自由格式文件，单数字分量/节点 | 1 | **failed**：文件未被原生读取器识别，没有生成曲线；进程 rc=0 不能算通过 | 历史记录：原值保留 |
| 历史：固定列单例 | 同上 | 4.13，自有固定列文件，节点 13 / `x_force` | 1 | 三个时间/数值点精确相同；其他分量当时未验证 | 历史记录：原值保留 |
| 历史：数字接口映射基线 | 同上 | 6 个原始代码 × 2 节点 × 2 版本 | 24 | 24 个独立 UUID；全部三点精确等于手写 oracle；这是旧数字接口映射证据 | 历史记录：原值保留 |
| **当前：具名自有源** | `26dc4eaff90f7409a2a01b53ffdade7920154c47` | 12 个双节点正向 host、4 个真实错码/错节点父拒绝、2 个缺失力矩拒绝 | **28** | 预期结果全部成立；12 项最终守卫全部 true | 当前：仅记录的有限来源与用例 |
| **当前：真实公共文件代表集** | 同上 | 6 个单节点正向 host、2 个真实缺失力矩拒绝 | **6** | 预期结果全部成立；13 项最终守卫全部 true | 当前：仅记录的有限来源与用例 |

各批原始私有回执 SHA256 保持独立：

| 批次 | 原始回执 SHA256 | 当前有效 / 已被取代 |
| --- | --- | --- |
| 历史自由格式失败 | `bbf255e6d4ad1f9e5572aaa68e4eec7622c7b02e8626ec6bfcefae4010358fed` | 历史记录：原值保留 |
| 历史固定列单例成功 | `ff76807babd5095aee58bb24f3de41e4f234d0d7d9baecbed408e8c81fb90b00` | 历史记录：原值保留 |
| 历史 24 项数字映射 | `b602b2eff91154a753f3808527b23623a236ca522c61246c56134cff1a140a5b` | 历史记录：原值保留 |
| 当前 28 CPP 具名对照 | `01559ad01892e5c72e858d71b0fb94f5240f24cd86a38f724c902446bd76f153` | 当前：仅记录的有限来源与用例 |
| 当前 6 CPP 公共源代表集 | `3944010514ca85833cc6827ee3e1a45cb6e210f7ae4c50f2b69bce38d16f4a81` | 当前：仅记录的有限来源与用例 |

当前两批运行前后均绑定相同的完整 **728 文件**快照
`d149dff23f41c7f58b2c5dd4279b97bde4cbb2e5d0730d4d8f2646f1c83ceedb`，实际 Git
HEAD 均为干净 `26dc4eaf…`。`evidence.json` 从这份真实 before/after 源码表中选取
30 个关键产品文件，逐项保存原始 SHA、规范 LF SHA 和该提交的 Git blob；新单测及独立
语料 oracle/运行来源工具另列。后续元数据提交不得改写这些实际运行身份。

## 当前支持范围

具名分量为 `x_force`、`y_force`、`z_force`、`x_moment`、`y_moment`、`z_moment`。
行为验证的原生代码依次为 1、2、3、5、6、7。选择对象是原文打印的节点 ID，
不是 set ID、界面行号或集合分量。自有固定列文件有两个节点、三个时间点、六组彼此可区分的
正负非零分量；两个版本均验证全部 12 条正向曲线。四个故意转发错误代码或节点的用例
确实启动了 Native、取得成功的错误目标曲线，再由父操作以回执身份不符明确失败，
没有靠全零巧合或模拟缺失功能制造拒绝。

| 实际版本资源 | 中央策略 | 实际可执行文件 SHA256 | 当前有效 / 已被取代 |
| --- | --- | --- | --- |
| `4.13.0.1` | primary / batch | `ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414` | 当前：仅记录的有限来源与用例 |
| `4.10.0.1` | regression_subset / batch | `e24c2d20f5ccae3b125c553f7469cffe9f910ea25a1e38abff7d940298d0087b` | 当前：仅记录的有限来源与用例 |

4.10 的 file/product 字符串均为 4.10，fixed resource 为 4.9.0.1；中央策略允许的这项
fixed-resource 冲突被保留。未知版本、仅路径提示、file/product 字符串冲突或配置标签冲突
均不能因此获准。这里只实测上述两个具体二进制，不外推其他构建或版本。

`native_check` 是严格布尔值，默认 `False`；默认读取保持 host 路径，不启动 Native。
原生比较限 1–16 条节点曲线、源文件不超过 64 MiB，以保证原生输入回执含完整 SHA；
默认 host 读取的 256 MiB 上限不变。缺失力矩明确失败，不填零。产品检查源与 reader CSV
身份、Native 参数/源/分量/节点/样本数/CSV 身份，并以前后完整 SHA、stat/inode 采样约束
可执行文件；这不是二进制原子锁。

## 真实公共文件的有限代表性

原件仅通过现有注册 ID 和外部 catalog 定位，未复制成新的完整语料库。独立
`tools.verify_ascii_spcforc_corpus.literal_reference` 使用 Decimal/token 扫描原始文件，
按其首个打印节点生成全部时间/所选分量数组；expected 不来自产品或 Native observed。
Reader CSV 与该独立参考逐值精确相同；Native 的完整 CSV 和原始 XY 另按容差核对。

| 注册源 / 每个版本各一次 | 分量 | 单次完整点数 | Native 最大时间绝对差 | Native 最大值绝对差 | 当前有效 / 已被取代 |
| --- | --- | ---: | ---: | ---: | --- |
| `result.jascott4427__PILLARS-LSDyna.Bolt_B_Explicit` | `x_force` | 1000 | `2.373000000943648e-7` | `1.4739999998347741e-8` | 当前：仅记录的有限来源与用例 |
| 同上 | `z_moment` | 1000 | `2.373000000943648e-7` | `0` | 当前：仅记录的有限来源与用例 |
| `result.node997__dyna_pladebuk.Plade_300_150_4.BB` | `y_force` | 2 | `1.4899999983830625e-9` | `1.0989999910115955e-8` | 当前：仅记录的有限来源与用例 |

每个源只选一个打印节点；两个版本合计 4004 对时间/数值点，不代表其余所有节点和分量
已经 Native 验证。两次大源 `x_force` 合计 1932 个非零力值，两个小源 `y_force` 合计
2 个非零力值；另外有 70 个原文零力值。所选真实 `z_moment` 共 **2000 个原文真零**，
没有真实公共源的非零力矩 Native 证据。非零力矩的原生证据来自已实际执行的自有合成源。
小源两个 `x_moment` host 请求均以“未存储，缺失值未知”失败，各为零 CPP。

真实文件 Native 数字输出有舍入，时间/值对**并非逐位相等**；全部满足既有容差：
时间 `rtol=1e-6, atol=0`，值 `rtol=2e-5, atol=1e-6 * max(abs(reader curve))`。
零曲线的绝对容差严格为零，没有一单位绝对容差下限。没有插值、对齐、单位换算或
Native 回填。1000 和 2 是这两份 ASCII 的实际帧数，不是 d3plot 的状态预算。

保留的语义仍为：local as printed，基底未知，不变换；setid 仅为原文引用，不是 CSID；
删除有效性 unknown，没有 alive mask；单位/时间单位只是调用者声明。resultants
4/8、sets 9+、同节点多 set、global 框架、其他格式/版本、物理守恒和力单位标定均未认证。

## 可移植产品调用与验证命令

下面通过生产 `Service.extract_database` 重现一个具名双节点正向调用。运行前需明确指定
安装的 `LSPP_EXECUTABLE`、已有只读 `LSPP_CONFIG_SOURCE` 和仓库外的独立
`LSPP_WORKSPACE`，并取得该 Native 范围的授权。入口使用现有批处理隔离，不打开 GUI、
不使用 session、不启动求解器。对照上表的实际二进制 SHA；其他构建的执行不属于本次捕获。

本任务自有的两份可公开文件已由 Root 原字节交付到
`tests/data/spcforc-native/{spcforc,hand-oracle.json}`；交付状态为 delivered，Git 按 LF 保留实际测量字节。
源文件 SHA 为 `7c7c045c48b40d109bb83a45d56c0a4c7af0df18699775730ef0d14d9d776a0f`，
手写 oracle SHA 为 `f60ddc682ee122e7ee8ad1592b870f8694093f77d146004eebf237d871be1ced`。
源内容和 oracle 没有从 Native observed 反推。真实公共文件内容、CSV、原始日志及本机路径
不放入仓库；公共源代表集需要另外配置注册外部语料及只读 catalog。

```python
import csv
import json
import os
import sys
from pathlib import Path

repo = Path.cwd().resolve()  # repository root
sys.path.insert(0, str(repo / "src"))
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

source = (repo / "tests/data/spcforc-native/spcforc").resolve(strict=True)
oracle = json.loads((source.parent / "hand-oracle.json").read_text(encoding="utf8"))
workspace = Path(os.environ["LSPP_WORKSPACE"]).resolve()
executable = Path(os.environ["LSPP_EXECUTABLE"]).resolve(strict=True)
configuration = Path(os.environ["LSPP_CONFIG_SOURCE"]).resolve(strict=True)
assert configuration.is_file()  # caller supplies an existing readonly configuration
assert not workspace.is_relative_to(repo)
service = Service(Settings(workspace, executable=executable,
                           allowed_roots=(source.parent,), timeout=120.0))
component, nodes = "x_force", [13, 29]
result = service.extract_database(
    str(source), "spcforc", component, "owned_force_units",
    entity_ids=nodes, time_units="owned_time", native_check=True,
)
assert result["status"] == "succeeded", result.get("error")
with Path(result["artifacts"][0]["path"]).open(encoding="utf8", newline="") as stream:
    observed = [[float(row["time"]), int(row["entity_id"]), float(row[component])]
                for row in csv.DictReader(stream)]
expected = [[t, node, oracle["candidates"][f"{node}/{component}"][index]]
            for index, t in enumerate(oracle["time"]) for node in nodes]
assert observed == expected
assert len(result["data"]["native_comparison"]["curves"]) == 2
```

将具名 `component` 改为其他五个名称，并分别选择经确认的两个安装配置，可独立执行其他
自有正例；需要另外约束总调用预算。上面是可移植产品调用，不声称 Git 内含私有 28/6
CPP 控制器的一键重放入口。私有 producer 仅以角色、basename 和 SHA 归档于 JSON。

无需 Native 的相关单测命令（从仓库根执行，`PYTHONPATH=src`，显式使用仓库外的临时目录）：

```text
python -B -m pytest tests/test_spcforc_native_check.py --basetemp=<external-fresh-temp>/spc-unit -p no:cacheprovider -q
python -B -m pytest tests/test_spcforc_native_check.py tests/test_ascii_spcforc_database.py tests/test_database_native_check.py tests/test_ascii_force_database.py tests/test_ascii_spcforc_parser.py tests/test_spcforc_metadata_indexing.py tests/test_database_forces_native.py --basetemp=<external-fresh-temp>/spc-related -p no:cacheprovider -q
```

历史测试记录（不冒充本轮新测试）：

实际干净 `ff515442…` 上新测试 **87 passed / 0 skipped**，日志 SHA
`e165e530917733bdfed2cf70db48e977f8308a050ee58a73514be2bcf239ad62`。
同一外置测试 SHA `c0ac1a1df1734e69311c52764a52e20a437d3d39a2e50176b24ab5d98472447c`
在干净 `a263eeb…` 的真实 Service 上产生六项旧白名单失败（81 deselected），
没有 mock 缺失功能。相关 **350 passed / 8 skipped** 是提交前 WIP、与候选源码字节相同的
运行，**不冒充干净 ff515 的 350 项运行**。这些测试模拟底层 Native 或进程回执；实际
CPP 证据单独以上述两批为准。完整依赖、可选依赖和最小依赖验证由 Root 的后续 CI 提供，
本草稿不提前宣称通过。



## 只读审计与清理计划

本次 curator 未执行 Native、host 请求、测试或删除。它只读重核了当前 28＋6 个 Native
清单/父结果/完整 CSV/XY/输入关系与全部捕获前后守卫；公共源另从未变原件重新生成独立
Decimal/token 参考，重核源 SHA/stat/namespace/catalog。30 个当前关键产品文件同时核对
了真实 728 文件快照、干净 26dc Git blob、原始与规范 LF 字节。

六份当前任务生成的 Native `input_data` 合计 **34,285,282 字节**；逐份确认完整 SHA
与原件相同，并在私有 `cleanup-approved-after-audit.json` 保存确切路径、原源恢复定位、
Native 清单和全部需保留日志/曲线/清单的哈希。**状态为 planned_pending，已删 0 文件。**
Root 仅可在最终审计、公共摘要、CI 和必要审阅完成后删除这六份复制源；保留原始 corpus、
所有原始日志、CSV/XY、清单和源哈希，并追加独立清理回执记录删除路径与删除前 SHA，
不改写原捕获清单。公共 JSON 不含这些绝对清理路径，也不把计划当作已执行的测量。
