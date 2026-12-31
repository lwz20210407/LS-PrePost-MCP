# A09　用一张表扫描 P10 控制卡和输出卡

[主机扫描示例](../../../../examples/workflows/model_recipe_sweep.py)接受同一平坦模型的多组控制和输出设置。每行从原模型快照开始。客户端通过 `find_recipe` 核对 P10 配方和已安装字段供应方，再通过 `run_recipe` 和带哈希的引用生成独立模型。单项配方与组合配方可混排，组合行的所有修改在同一个关键字事务中完成。

## 复现

实测在 Windows 上将候选示例和[新增测试](../../../../tests/test_model_recipe_sweep.py)放入 Python 导入路径，底层源码为干净的 `b017fa74d917a125c60bd52605eeee14b0807165`，环境为 Python 3.11.15、mcp 1.30.0、ansys-dyna-core 0.12.1。需安装项目的 `pydyna` 可选依赖。示例和测试的 LF 归一化 SHA-256 见[核查记录](verification.json)。

从 [LS-DYNA Example 14](https://lsdyna.synopsys.com/example-14/) 取得[压缩包](https://lsdyna.synopsys.com/wp-content/uploads/dynaexamples/ex_14_solid_elform_1.k.zip)，核对压缩包及成员 `ex_14_solid_elform_1.k` 的哈希。下列命令在仓库根目录执行，`MODEL.k` 代表该原件，`OUT_C` 和 `OUT_F` 代表两个尚不存在的仓库外目录。若配置 `LSPP_ALLOWED_ROOTS`，模型与参数表都要在允许目录内。单位标签由调用者声明，示例沿用模型时间单位。

```text
python -m examples.workflows.model_recipe_sweep --model MODEL.k --cases docs/decisions/evidence/a09-model-recipes/batch50.json --output OUT_C --units "model time" --profile compact --workers 3 --stop-after 15
python -m examples.workflows.model_recipe_sweep --model MODEL.k --cases docs/decisions/evidence/a09-model-recipes/batch50.json --output OUT_C --units "model time" --profile compact --workers 3 --resume
python -m examples.workflows.model_recipe_sweep --model MODEL.k --cases docs/decisions/evidence/a09-model-recipes/batch50.json --output OUT_F --units "model time" --profile full --workers 2
python -m pytest -q tests/test_model_recipe_sweep.py
```

[50 行示例](batch50.json)有意包含两个失败项，完成扫描的两种配置都应返回退出码 2。第一次暂停返回 0，`summary.json` 中的状态为 `paused`。完成后可再次执行第二条命令核对已完成结果。成功模型位于 `decks`，`summary.csv` 按原表顺序列出参数、配方引用、作业编号、输出路径及哈希。`comparison.svg` 按卡名和字段分别绘制成功写入值，横向顺序对应原表行号，仅反映输入参数。

## 观测

| 接口与步骤 | 同时在运行的 MCP 服务进程峰值 | 成功 | 失败 | 待执行 | 本次新增作业 |
|---|---:|---:|---:|---:|---:|
| compact 暂停 | 3 | 14 | 1 | 35 | 14 |
| compact 恢复后累计 | 3 | 48 | 2 | 0 | 35 |
| compact 再次恢复 | 0 | 48 | 2 | 0 | 0 |
| full 一次完成 | 2 | 48 | 2 | 0 | 49 |

每个工作进程只串行提交本工位的主机事务。进程峰值由外部观察程序在本次客户端的子进程树中采样，计数对象为运行 `ls_prepost_mcp.server` 的叶进程。首次暂停前的 14 个作业编号在恢复后全部保留。再次恢复时检查点、CSV 与 SVG 哈希不变。

- 第 13 行 `case13_bad_schema` 的终止时间为字符串。参数校验拒绝该行，未提交作业。
- 第 32 行 `case32_missing_curve` 的 LCDT 指向不存在的曲线 122334。关键字引擎拒绝写入，该行有失败收据，未发布模型。后续各行正常执行。
- 成功项覆盖终止时间、时间步、沙漏、ASCII 与 D3PLOT 输出各 8 组，能量和组合设置各 4 组。两种配置分别得到 48 个不同的模型，逐组字节完全相同，对比图也相同。

运行时复用了项目关键字引擎生成预期模型，并重读输出字段。另用独立的固定列核查程序对公开模型逐组复验。对既有终止时间和 D3PLOT 卡，仅允许目标字段改变。对新增控制卡与输出卡，核对卡名、字段位置、写入值及示例中的其余固定列。每种配置共核对 100 个显式参数写入位置，原件和原有无关区段保持不变。

## 中断与边界

单独使用前三行，在首个真实作业已写完收据、尚未发布模型时注入异常。新进程沿用原工作区，核回第一个作业及其收据哈希，只新增两项。持有同一输出目录的写锁时，第二个进程尝试恢复被拒，锁文件以外的 17 个已有文件内容不变。

- 参数表为 UTF-8 JSON 数组，1 至 50 行，最多 256 KiB。每行需要不区分大小写的唯一 `id`、支持的 `recipe` 及 `parameters`。限定七种 P10 主机配方，单一单位标签，1 至 8 个工位且不能超过行数。模型最多 16 MiB，不支持 INCLUDE 或宽字符文件。每工位保留源快照，每个成功案例保留作业模型及发布副本，需按组数预留存储空间。
- 参数类型错误、无实际改动及确认失败的关键字事务按行记录。表结构、来源、配方版本、检查点、产物或作业归属异常会中止扫描。每工位至多有一个未登记完成的事务，必须能找到唯一、匹配的完整收据。无收据或归属不明时拒绝自动重发。已有模型校验失败时不会覆盖。首次 Ctrl+C 请求在当前操作完成后暂停。
- 本次覆盖现有 MCP 主机入口，验证级别为 L1。尚未注册统一的 `run_sweep` 工具。未调用原生 BatchEngine、LS-PrePost 或求解器，未验证原生并发、物理设置是否合适或求解结果。
