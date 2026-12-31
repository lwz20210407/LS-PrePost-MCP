# A09 · 9 个输出间隔模型的独立重开与导出复查

先按照[主机示例](report.md)生成九个 `.k`。随后用 LS-PrePost 的四个 Windows 文件版本，按 `c -nographics` 串行复查 compact 生成的九份文件。每组启动三个独立的原生进程。全部 36 组均通过，108 个原生作业的 ID 没有重复，作业时间区间互不重叠。未运行 LS-DYNA 求解器。

## 哪些操作由谁完成

| 阶段 | 执行方 | 核查内容 |
|---|---|---|
| 生成九个输入 | MCP `run_recipe` 的 keyword 后端 | 对原始模型独立修改 DT 字段。full 和 compact 生成的同组文件完全相同 |
| `save_model` | 主机复制，原生打开两次 | LS-PrePost 先读编辑后的输入。主机逐字节另存，第二个进程直接重开保存根文件，核对 324 节点、192 单元和部件 ID 1 |
| `export_keyword` | 第三个 LS-PrePost 进程 | 读取与保存件字节相同的输入并重新写出 keyword。该步骤可能改变换行、字段排版和数字精度 |
| 回读 | 主机 | 固定列解析器和 `KeywordDeck` 命名字段分别检查导出件。比对节点 ID 和坐标、实体单元 ID、部件归属及八节点连接顺序 |

[四版运行表](native-versions.csv)逐组保存主机和原生作业 ID、输入与导出件哈希、十列原始数值文本和坐标误差。下表每个版本都用公开压缩包重建输入并逐件核对。完整文件哈希可能因版本头和写出时间不同而有差别。

| Windows 文件版本 | 九组重开、导出 | 独立原生进程 | 最大坐标绝对误差 |
|---|---:|---:|---:|
| 4.10.0.1 | 9 / 9 | 27 | 4×10⁻⁸ |
| 4.11.0.1 | 9 / 9 | 27 | 4×10⁻⁸ |
| 4.12.0.1 | 9 / 9 | 27 | 4×10⁻⁸ |
| 4.13.0.1 | 9 / 9 | 27 | 4×10⁻⁸ |

[4.13 详细记录](native-readback.json)中的 `host_job_id` 对应[主机观测](observations.json)的 compact 组。`save_job_id` 是主机协调作业，另列三个原生作业 ID。`input_saved_staged_sha256` 同时对应生成的输入、保存副本和原生导出前暂存件。`export_sha256` 仅标识本次原生写出的产物，其他运行会受文件头和格式影响。

## 从公开输入复算

重新下载 [Example 14 的公开 ZIP](https://lsdyna.synopsys.com/wp-content/uploads/dynaexamples/ex_14_solid_elform_1.k.zip)，核对[案例页面](https://lsdyna.synopsys.com/example-14/)和 [A08 清单](../a08-measurements/models.json)中的压缩包、成员名和模型哈希。此次重新下载的 ZIP 为 6952 字节，解出原件为 43799 字节。以下代码在项目根目录运行，用公开原件和参数表重建全部九个输入哈希，无需本机引擎。

```python
import csv
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

record = Path("docs/decisions/evidence/a09-output-interval/native-readback.json")
proof = json.loads(record.read_bytes())
source = proof["public_source"]
archive = Path("ex_14_solid_elform_1.k.zip")
assert hashlib.sha256(archive.read_bytes()).hexdigest() == source["archive_sha256"]
with ZipFile(archive) as bundle:
    raw = bundle.read(source["member"])
assert hashlib.sha256(raw).hexdigest() == source["sha256"]
lines = raw.splitlines(keepends=True)
assert lines[36].strip() == b"*DATABASE_BINARY_D3PLOT"
assert lines[38][:10] == b"  0.001000"
table = Path("examples/workflows/plate_intervals.csv")
for row, entry in zip(csv.DictReader(table.read_text().splitlines()), proof["cases"], strict=True):
    assert (row["id"], row["dt"]) == (entry["id"], entry["dt"])
    slot = row["dt"].rjust(10).encode("ascii")
    body = b"".join(lines[:38]) + slot + lines[38][10:] + b"".join(lines[39:])
    assert hashlib.sha256(body).hexdigest() == entry["input_saved_staged_sha256"]
```

## 如何验证一个新导出件

在已配置指定版本的 `Service` 上顺序调用以下现有接口。这里取第一组，`deck` 指向生成的 `decks/01_interval_05.k`。对其他组需按表替换目标 DT。运行前确认机器没有其他 LS-PrePost 作业。

```python
from decimal import Decimal
from pathlib import Path
from ls_prepost_mcp.domain.model import KeywordDeck

saved = service.save_model(str(deck), expected_counts={"nodes": 324, "elements": 192},
                           expected_part_ids=[1])
assert saved["status"] == "succeeded" and not saved["data"]["differences"]
copied = Path(saved["data"]["main"])
assert copied.read_bytes() == Path(deck).read_bytes()
result = service.export_keyword(str(copied))
assert result["status"] == "succeeded"
output, = [Path(a["path"]) for a in result["artifacts"] if a["kind"] == "keyword"]
model = KeywordDeck.load(output, max_references=0)
d3plot, = model.blocks("*DATABASE_BINARY_D3PLOT")
termination, = model.blocks("*CONTROL_TERMINATION")
assert Decimal(str(model.get(d3plot, "dt").value)) == Decimal("0.004")
assert Decimal(str(model.get(termination, "endtim").value)) == Decimal("0.02")
```

## 结果边界

四个版本的 36 份原生导出件中，所有 DT 均与请求的十进制值完全相同，ENDTIM 均为 0.02。同组 DT 的十列文本也在四版间一致。后五个 DT 改用科学记数法，例如 `0.0008` 写成 `8.00000E-4`。节点坐标在 1e-6 相对容差内，零分量要求完全一致，最大绝对误差约 4×10⁻⁸ 个模型长度单位。ID 和连接关系完全一致。只验证这个公开模型的指定字段与网格。尚未检验求解响应、实际输出帧数和其他控制卡语义，也未覆盖表外版本。
