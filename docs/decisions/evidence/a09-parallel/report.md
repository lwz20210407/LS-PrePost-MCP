# A09 两个并行原生进程复验节点距离参数表

在提交 `22a2cf04259f352675fc523b18368d308d91ff56` 上，通过 [run_sweep](../../../../src/ls_prepost_mcp/automation/sweeps.py) 运行 `node_distance`。原生环境为 Windows、LS-PrePost 4.13.4、文件版本 4.13.0.1，启动方式 `c -nographics`。使用[公开 Bolt A Explicit 模型](../p11-cp936/report.md)，输入文件 bolted_connection_a.k，1,946 个节点，1,341 个单元。输入摘要和每个作业的校验信息见[观察记录](observations.json)。

| 参数表 | 首段成功 / 失败 / 待执行 | 续跑成功 / 失败 | 观察到的峰值进程数 | 总耗时 | 对比图 |
| --- | --- | --- | ---: | ---: | --- |
| [50 个不同节点对](full.csv) | 7 / 0 / 43 | 50 / 0 | 2 | 156.109 秒 | [50 点](full.svg) |
| [5 个节点对，第二行同点](invalid.csv) | 2 / 1 / 2 | 4 / 1 | 2 | 12.578 秒 | [4 点，坏行留空](invalid.svg) |

第一轮时间包含准备、暂停、两次恢复和结果核验。工作数明确设为 2，外部观察器只统计本次调用衍生的进程，并核对目标可执行文件。两个参数表分别有 35 和 2 次观察到两个进程共存。观察记录中的 events 每行是相对启动时间（毫秒）和活动算例序号。保留出现次数、退出次序和匿名的 PID 编号。50 个原生作业对应 48 个不同的 PID 数值，有两次 Windows 复用。核对各次出现时段、进程记录和独立作业标识后，共有 50 次启动。两张表合计 54 个成功子作业。

首段用 `max_cases` 控制暂停。恢复前后逐项比较已完成回执的摘要与修改时间，再恢复一次，完整响应和已完成回执均未变化。此处验证有界暂停和恢复。第二张表把第二组终点改成起点，独立校验在原生启动前拒绝该行，其余四组照常执行。未模拟 LS-PrePost 崩溃或进程强杀。两张表共同的四个有效节点对生成了相同的 SCL 和测量文件。

## 数值与工件核对

- 每个成功作业核对模型快照、程序、执行与配方回执、启动参数、退出码、编码、错误日志和 CSV。底层通用引擎记录为 `unverified`。配方层在检查计数合同和输出后为 `succeeded`。批量工具另读关键字网格，用两点的坐标计算有符号分量和欧氏距离，再与原生 SCL 比较。
- 全部 54 组的三个分量与距离均在相对容差 10⁻⁶ 内，零值无绝对容差。最大距离绝对误差约 5.09×10⁻⁷，单位沿用输入模型。离线核验会按测量原文重建 CRLF 的原生 CSV，按模板参数重建 LF 的原生 SCL，并重新生成汇总 SVG。源请求的模板保留实际换行。先行单例曾因把 CRLF 源请求直接当成原生 SCL 字节而误判，修正后另用小模型串行跑通三组。
- 四个主机参数表每个 50 组、并发 4，三个公开文件各 50 组通过。小模型有一组故意给出的无效输入，其余 49 组通过。主机计算未启动原生程序，未计入 54 组原生结果。
- 本次只涉及指定测量配方和扁平关键字模型。未验证通用模型改参、批量求解器启动、其他配方的并行执行或其他安装版本的并发能力。

## 在本机重放

从公开模型压缩包中取出相同输入，核对 SHA256 为 `409f5168355c5f364c87557e70b6ec7076f44d3441450150b11bb8263ae16794`。下面的 Python 示例使用项目源码、已有的 4.13 安装和新的工作目录。环境变量 `LSPP_SAMPLE_FILE`、`LSPP_EXECUTABLE` 和 `LSPP_WORKSPACE` 分别指向输入文件、可执行文件和工作目录。运行示例会同时启动至多两个原生进程。

```python
import csv
import os
from pathlib import Path

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

model = Path(os.environ["LSPP_SAMPLE_FILE"]).resolve(strict=True)
config = Settings(Path(os.environ["LSPP_WORKSPACE"]), Path(os.environ["LSPP_EXECUTABLE"]),
                  allowed_roots=(model.parent,))
for name, pause in [("full", 7), ("invalid", 3)]:
    table = Path("docs/decisions/evidence/a09-parallel") / (name + ".csv")
    rows = csv.DictReader(table.read_text(encoding="ascii").splitlines())
    cases = [dict(id=row["id"], parameters={k:int(row[k]) for k in ("start_id","end_id")}) for row in rows]
    args = dict(model=str(model), cases=cases, workers=2, backend="lsprepost")
    first = Service(config).run_sweep(**args, max_cases=pause)
    final = Service(config).run_sweep(**args, resume_job_id=first["job_id"])
    assert Service(config).run_sweep(**args, resume_job_id=first["job_id"]) == final
    print(name, final["data"]["counts"])
```

[离线证据核验](../../../../tests/test_parallel_sweep_evidence.py)和[工具回归](../../../../tests/test_run_sweep_tool.py)无需本机安装 LS-PrePost。
