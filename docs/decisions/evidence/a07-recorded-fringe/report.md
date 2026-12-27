# A07 在 4.13 回放两组 d3plot 云图参数

[原始摘要和反例](observations.json)对应提交 `96193f8e751803798e18cda395880a4608af084b`，LS-PrePost 4.13.0.1。使用 [Ansys 官方示例库固定版本的 projectile 结果族](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)，共 17 个文件。通过名称和逐文件 SHA-256 确认全部输入。原结果采用模型自身单位。本次仅验证两个参数组合，保留 A07 原状态。

## 回放与独立复核

这份命令文件是为验证结果回放编写的样例。真实 GUI 会话的录制另见[面板录制](../a07-panel-recording/report.md)。在 full 和 compact 中分别执行 `record_to_recipe`，使用 `file_type="d3plot"` 和 7,668 个节点、5,664 个实体、16 个状态的计数约定。导入时均未执行命令。成图需要原视角，全部视图命令保留，第 1、4、5、7、9 行继续标为 unverified。第 2 行状态和第 8 行分量作为参数。

审阅 compact 生成的 YAML 和模板并绑定联合摘要。先以 compact 调用 `run_recipe`，再用同一配方生成的 L2 测试骨架覆盖两个参数。两个无图形批处理按顺序运行，退出码均为 0。核对 12 行完整命令连续回显、计数、PNG 摘要，以及未变的模型族。通过 lasso 直接读取每个状态唯一积分点的应力，排除失效实体。分别读取两张原图的标题、场量、时刻、极值、实体编号、十段色条和 11 个刻度，并按实际显示精度比较。

| 调用 | 状态 | 分量 | 时刻 | 存活实体 | 最小值及实体 | 最大值及实体 |
| --- | --- | --- | --- | --- | --- | --- |
| compact | 8 | 1，X 应力 | 34.9888 | 5,405 | -0.0740895，682 | 0.0497165，1605 |
| L2 测试 | 16 | 2，Y 应力 | 70.0279 | 5,050 | -0.0114444，4025 | 0.013033，1557 |

两张图有 1,226,422 个不同像素。互换字段名均被拒绝。该核对仅覆盖指定模型和显示约定，无法推断任意像素对应的实体或其他版本的兼容性。

## 保留的反例

前两批的四个原生作业都写出 PNG，仍未通过图像审查。第一批内置 X/Y 标题与自定义 SCL 字形不同。登记内置标题的完整位图摘要后重读，发现图例遮挡。第二批的两个视角也出现遮挡。最终使用白色背景、等角视图、绕 z 轴旋转 -19°、居中和 `zoom 0.86`。保持两组状态、分量和全部数值判据不变。前两批保留真实执行时的 HEAD、索引树及各自作业收据。

## 离线复核

[复核示例](../../../../examples/workflows/recorded_fringe.py)只读取已完成的作业，需安装 lasso、NumPy 和 Pillow。保持工作区的 jobs 层级、配方目录和结果族。为各自作业传入实际目录与审阅摘要，例如下列 PowerShell 命令。回归测试用收据验证归档极值和刻度，完整场量复核需提供本地原作业。

```powershell
python -m examples.workflows.recorded_fringe $jobX --review-sha256 $review --state 8 --fringe 1
python -m examples.workflows.recorded_fringe $jobY --review-sha256 $review --state 16 --fringe 2
python -m pytest -q tests/test_recorded_fringe_evidence.py
```
