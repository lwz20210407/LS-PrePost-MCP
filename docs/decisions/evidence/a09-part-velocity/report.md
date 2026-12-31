# A09 · 分段生成带初速度的薄壁管模型

在干净提交 `28a911eff61df31a071fc56dd2dd4b21bf409e97` 上，通过三个独立的 MCP stdio 进程调用 `run_sweep`。首次只准备三组，切换工具配置后继续准备余下六组。再次恢复已完成的任务，没有重新写入任何一组。

| 配置 | 入口 | 新建模型 | 沿用的输入及分组文件 | 结果 |
| --- | --- | ---: | ---: | --- |
| full | `run_sweep` | 3 | 0 | partial |
| compact | `lspp_run_operation`，direct | 6 | 14 | succeeded |
| full | `run_sweep` | 0 | 38 | succeeded |

## 输入和方向

[公开模型与单位依据](../a09-tube-speed/report.md)来自 [LLK-LL/K-agent 薄壁管模板](https://github.com/LLK-LL/K-agent/tree/HEAD/skills/lsdyna-kfile/templates/crash)，案例编号 `extra-keyword-014`。上游 HEAD 可能变化，复验前应对照[原件摘要](observations.json)核对主文件及相邻网格文件。原件和生成的模型保存在项目外。

原始 `crash.k` 第 3 行给出 mm-ton-s，第 99 行说明部件 1 的初速度为 −10000 mm/s。唯一的 `*INITIAL_VELOCITY_GENERATION` 指向部件 1，`STYP=2`，角速度、横向速度和坐标系编号为零。本例沿负 Z 方向，将每项速度大小乘以 −1000，换算为带符号的 mm/s。接口直接接收模型单位，其他模型须自行确认单位和方向。

## 复现

需安装项目的 `pydyna` 可选依赖。把两份已核对摘要的输入放入新工作区的 `inputs` 子目录。以下代码使用[工程客户端](../../../../examples/workflows/engineering_request.py)的 `connect` 和 `call`，在项目源码根目录运行。

```python
import asyncio
from pathlib import Path
from examples.workflows.engineering_request import call, connect


async def build(work):
    args = dict(
        model=str(work / "inputs/crash.k"), recipe="part_velocity_z",
        backend="keyword", workers=1,
        cases=[dict(id=f"shot_{v}", parameters=dict(part_id=1, vz=-1000 * v))
               for v in range(600, 1001, 50)],
    )
    async with connect(work, "full") as session:
        first = await call(session, "full", "run_sweep", **args, max_cases=3)
    args["resume_job_id"] = first["job_id"]
    for profile in ("compact", "full"):
        async with connect(work, profile) as session:
            result = await call(session, profile, "run_sweep", **args)
            print(result["job_id"], result["data"]["counts"])


asyncio.run(build(Path("tube-study").resolve()))
```

## 独立复核

仅用标准库复核了 57 份原始文件，另核对 57 份源码与测试的摘要。每个子作业均有独立的 K 文件和相对引用的 `mesh_tube.k`。主文件只允许第 102 行第 51 至 60 列变化，网格逐字节不变。原始速度注释保留，实际输入以 VZ 字段为准。恢复前后核对已完成组的文件内容和修改时间。

[汇总表](summary.csv)列出各组作业、模型、参数和文件摘要，路径相对于本次扫描的作业目录。仓库采用 LF，计算原始 Windows CSV 摘要时恢复 CRLF。[速度图](velocity.svg)显示写回的 VZ，未计算冲击响应。[离线回归](../../../../tests/test_velocity_sweep_evidence.py)按参数表重建图形和摘要，同时检查三个阶段的收据。

这轮为单进程主机端输入准备，没有启动 LS-PrePost 或 LS-DYNA，也没有评估模型在 600 至 1000 m/s 下的物理适用性。其他工况的原生实测和异常中断另见[串行恢复记录](../a09-serial-grid/report.md)。
