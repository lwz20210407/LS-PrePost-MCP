# Q06 节点组力的公开结果来源

截至 2026-12-30，逐个打开下表中的 binout 文件，直接读取 LSDA 根目录。53 个公开成员中有一对相同副本，去重后为 52 份内容。已打开的文件均未发现 `nodfor` 分支。尚未读取的其他归档成员保持未知。此清单只说明检索范围，不计入功能通过数。

[逐文件清单](nodfor-sources-d100.json)保留 DOI 或上游固定提交、原始成员路径、长度、SHA-256 和实际分支。压缩包成员另附 CRC32。这里只发布索引，不分发输入模型或求解数据。

## 已成功读取的原始 binout

| 来源 | 实读成员数 | 这些成员中出现过的 LSDA 根分支 |
|---|---:|---|
| [9AE52/editOpeniGame](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839) | 4 | bndout, elout, glstat, matsum, nodout, rbdout, rcforc, sleout, spcforc, swforc |
| [DIKol1/PP_DISK](https://github.com/DIKol1/PP_DISK/tree/1ab9ac307a16cbba630d8e80be26e77c47dfa621) | 16 | nodout, rcforc, secforc |
| [Data4Collar](https://doi.org/10.5281/zenodo.18400421) | 1 | bndout, glstat, matsum, rbdout, rcforc, sleout, spcforc |
| [FEMU Taylor](https://doi.org/10.5281/zenodo.18598355) | 5 | nodout |
| [PallavME/binout-extraction-lassodyna](https://github.com/PallavME/binout-extraction-lassodyna/tree/f419f2541d6e5a046807bb8230c7b1c57fc3b427) | 6 | abstat, deforc, jntforc, swforc |
| [Renumics/mesh2vec](https://github.com/Renumics/mesh2vec/tree/4b4b95ea465ea33a853728947fb34d374f5181e9) | 1 | elout, eloutdet |
| [VIVA+](https://doi.org/10.5281/zenodo.7780499) | 5 | deforc, disbout, elout, eloutdet, glstat, jntforc, matsum, nodout, rbdout, rcforc, sleout |
| [VTTI](https://doi.org/10.15787/VTT1/D9UA9N) | 9 | deforc, elout, glstat, jntforc, matsum, nodout, rcforc, rwforc, sbtout, secforc, sleout |
| [ansys/pyansys-heart](https://github.com/ansys/pyansys-heart/tree/24a476c3a4b5348b1ac92365c9a8c7564a45c79d) | 1 | glstat, icvout, matsum |
| [qd-cae/qd-cae-python](https://github.com/qd-cae/qd-cae-python/tree/805e19645c2acaf8725194a0803e2e86fda7201d) | 3 | glstat, matsum, rcforc, secforc, sleout, spcforc, sprforc, swforc |
| [saudbinayed/binout](https://github.com/saudbinayed/binout/tree/345d6997514059baf0c4e1f0608dafef9c43ee7d) | 1 | elout, glstat, matsum, ncforc, nodout |
| [vsk1729/crashmetrics](https://github.com/vsk1729/crashmetrics/tree/5c14960351a0c9242c85e3662afbb2405a27c3a8) | 1 | glstat, matsum, rcforc, spcforc, tprint |

### 归档边界

- VIVA+ 的 `2022_hello_world.zip` 公开目录含 39 个工况目录下的 153 个 binout 成员。按范围读取 ZIP 尾部 524,288 字节，经本地文件头、解压长度和 CRC32 校验，只核对 Kroell 1971 的 `50F_4.3` 四个分片和 Viano 1989 的 `50F/Abdomen_LS/binout0008`。前者的 RBDOUT 只有初始时刻，71 个刚体的全局 Y 位移均为零。没有用这条单时刻记录充当时程验证。
- VTTI 的 `T2_Injury_Risk` 分卷按归档目录和成员 CRC32 核对 `TL5CMB2_last` 下的两个模型。清单保留上游拼写 `Hyrbid-III`。另取 `Manitoba_1st/Hybrid-III/Control.k`，其中未列出 `*DATABASE_NODFOR`。这一控制卡只作选源参考。
- Data4Collar 只读取 [V01-01 成员](../q06-data4collar/report.md)。VTTI、VIVA+ 和 Data4Collar 均未下载完整外层归档。FEMU Taylor 的 `FEMU_Taylor.zip` 整包 MD5 与发布记录一致，五个 binout 均仅含 `nodout`。
- qd-cae 的 `test/binout` 与 `qd/cae/dyna_cpp/dyna/binout/lsda/binout0001` 摘要相同。螺栓 B 的分片来自[已核对的公开并行求解](bolt-pair-source.md)，同工况 SMP 结果仍待补充。

## 输入卡和 ASCII 力文件

[蜂窝压溃的 ASCII 核验](../q06-honeycomb-ascii/report.md)已覆盖 `nodfor` 的逐节点力和集合打印合力。对应提交中的 `1.k` 指定集合 6、7、5，`*DATABASE_NODFOR` 的 BINARY 字段为 1。核对该提交的完整目录树，没有找到 binout 文件。ASCII 成功记录不能代替原始二进制分支对照。

以下输入均能取得并含 `*DATABASE_NODFOR`。表中只检查所列单个文件是否同时声明节点力组，未由某一张卡推断整个模型或求解结果的内容。三个 GitHub 仓库的对应树均未找到具名 binout，官方 bolts001 包在这里仅作输入核验。

| 输入卡 | 同一文件含 `*DATABASE_NODAL_FORCE_GROUP` |
|---|---|
| [share/data/model_01.dyn](https://github.com/chptx/piper/blob/7961ab0a207dd857470ff207139ece46a1a54931/share/data/model_01.dyn) | 否 |
| [share/data/model_01_separator.dyn](https://github.com/chptx/piper/blob/7961ab0a207dd857470ff207139ece46a1a54931/share/data/model_01_separator.dyn) | 否 |
| [example/test_project/base_000/LSTC.50thRigidFE.PostFeb28.WithBeltVehicleModelTemplate.k](https://github.com/dynapy/dynakit/blob/c2b116dd0ac4245cd420b02eb806459e5dd990c9/example/test_project/base_000/LSTC.50thRigidFE.PostFeb28.WithBeltVehicleModelTemplate.k) | 否 |
| [plate/includes/plate_config.k](https://github.com/evtodorov/rfsmodels/blob/5847f51ba22bf67fc20233cbe2eb7695cf0b9b89/plate/includes/plate_config.k) | 是 |
| [INCLUDE_FILES/database_cards_static.key](https://lsdyna.synopsys.com/wp-content/uploads/2024/08/bolts001.zip) | 否 |

## 如何复核

从逐文件清单选取一行，按 `reference` 获取对应提交或归档，再按 `member` 取出原成员。下面的检查一次只打开一个文件，避免同目录其他分片改变查到的分支。已安装 `lasso-python` 的环境可直接执行。文件名仅用于选择输入，不参与分支判断。

~~~python
import hashlib
import json
from pathlib import Path

from lasso.dyna.lsda_py3 import Lsda

directory = Path("docs/decisions/evidence/q06-native-binout-refresh")
index = json.loads((directory / "nodfor-sources-d100.json").read_bytes())
row = next(r for r in index["raw_binout"] if r["source"] == "Renumics/mesh2vec")
source = Path(row["member"])
assert source.stat().st_size == row["size"]
assert hashlib.sha256(source.read_bytes()).hexdigest() == row["sha256"]
db = Lsda(str(source), "r")
try:
    assert sorted(db.root.children) == row["branches"]
finally:
    db.close()
~~~

后续遇到含 `nodfor` 的公开输出，应另行核对各状态的节点及集合身份、具名分量和单位，再比较原生 CSV 与原始时程。此处未运行求解器，也未把输入卡、目录名或搜索超时作为原生测量。
