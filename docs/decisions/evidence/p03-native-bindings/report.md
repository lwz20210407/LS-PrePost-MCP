# P03　按部件核对材料、截面与状态方程

[操作脚本](../../../../examples/workflows/material_bindings.py) 把项目自有的 [冲击模型](../../../../tests/l3/fixtures/impact.k) 和 [网格](../../../../tests/l3/fixtures/impact_mesh.k) 核对到固定修订，合成一份只供示例使用的单文件副本。需要显式选择 `mm-t-s`。原文件保持不变。该步骤仅用于这两个固定输入，已有 INCLUDE 模型仍用单独的树保存流程。

先在 MCP 发现九个带摘要的 `model:` 配方，再依次创建 MAT_001、003、015、020、024、098、线性多项式和 Grüneisen 两种状态方程。最后一次事务同时新增材料 31、状态方程 51、实体截面 41，并把部件 2 从原关联 1 / 2 / 0 改为 41 / 31 / 51。原来的材料 2 和对照组部件 1 保留。每一条配方仍按主机候选执行。原生操作在配方完成后独立触发。

## 重开与逐字段对照

| 文件版本 | stdio | 首次读回 | 修复后重新运行 |
|---|---|---|---|
| 4.13.0.1 | full | 主机校验误拒绝 | 14 条定义、63 个字段、2 组部件关联均一致 |
| 4.14.0.1 | compact | 主机校验误拒绝 | 14 条定义、63 个字段、2 组部件关联均一致 |

每轮每版各用三个无图形进程，先检查编辑副本，再从保存目录直接读回，最后导出新 keyword。四轮都保留了全部 77 个节点和 24 个实体的用户编号、参考坐标、部件归属及有序节点连接。各进程退出为零，通用执行记录保留 `unverified`，外层另行核对输入、作业、产物和数值。

首次两份原生导出把两个 `*SECTION_SOLID` 数据行合在一个标题下。按标题计数只有 13 个，导致验证器提前报错，未写通过报告。现在核查固定格式数据行的 SECID 和 ELFORM，出现额外、缺失、重复或格式不符的行即拒绝。两个旧导出已离线复查，另外在两个版本重跑全链。材料和状态方程继续按关键字与标识定位并读取字段，物理量按相对误差 10⁻⁶ 比较。这四次实际读数对应相同的字段值。完整取值、脚本版本、作业号及原始清单摘要见[记录](observations.json)。

## 4.13.4 Part Data 窗口

复查使用 4.13 成功复验的保存文件，逐字节复制到独立进程的临时目录。在 [Part Data](https://ansyshelp.ansys.com/public/Views/Secured/corp/v261/en/pdf/Ansys_LS-PrePost_Users_Guide.pdf#page=590) 面板确认 Show 已选中，列表只有两项。点击 All 后确认两项均选中，按原生表格列名抄录如下。SID 对应本例实体截面号。

| 实体部件 | SID | MID | EOSID | HOURGID | 单元数及范围 | 节点数及范围 |
|---|---|---|---|---|---|---|
| 1 plate | 1 | 1 | 0 | 0 | 16，1 至 16 | 50，1 至 50 |
| 2 block | 41 | 31 | 51 | 0 | 8，101 至 108 | 27，101 至 127 |

窗口共启动三次，均在独立桌面上核对进程和模型路径。首次仅探查控件，退出命令文件途径报告当前目录错误 267。后两次用直接退出命令，两个表格截图的 SHA-256 相同。UI Automation 未提供自绘表格单元格的数值，两轮均以对话框图像人工核对。两次原生日志各有一条未注册内存指针提示，关闭前清空选区仍出现该提示。进程均退出零，输入和配置源不变。此记录只支持本例字段读回，不确认该提示原因或会话长期稳定性。4.14 未做窗口复核。未验证求解、材料标定或其他单位制。

## 复现

使用带 pydyna 扩展的项目环境，分别为两版设置已初始化的配置源。每项指定新目录。以下命令只含主机和无图形流程，不触发窗口操作。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
python -B -m examples.workflows.material_bindings --units mm-t-s --output "$out/host"
python -B -m examples.workflows.material_bindings --units mm-t-s --profile full --output "$out/full413" --native-executable "$exe413"
python -B -m examples.workflows.material_bindings --units mm-t-s --profile compact --output "$out/compact414" --native-executable "$exe414"
python -B -m pytest -q tests/test_material_bindings.py tests/test_material_binding_evidence.py
```
