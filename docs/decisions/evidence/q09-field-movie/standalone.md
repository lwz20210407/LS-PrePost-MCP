# Q09 独立静态图与动画首尾帧

[本轮记录](standalone.json)把[上轮四个成品](observations.json)与 GIF、MP4 导出流程之外的四个 `render_fringe` 请求逐一对应。输入为 [UQPy 的三卷 d3plot](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles)。每版各生成两张静态原图，两个格式共享同版、同状态的独立对照。保留原来的动画文件和失败记录。

| LS-PrePost | 入口及模式 | 状态 | GIF 最大通道平均绝对误差，满量程 255 | MP4 最大通道平均绝对误差 | 两种格式 dHash 距离 |
|---|---|---:|---:|---:|---:|
| 4.13.0.1 | full，无图形 | 38 | 0.05598850 | 0 | 0 |
| 4.13.0.1 | full，无图形 | 40 | 0.05475260 | 0 | 0 |
| 4.14.0.1 | compact，独立桌面 | 38 | 0.05042643 | 0 | 0 |
| 4.14.0.1 | compact，独立桌面 | 40 | 0.05154405 | 0 | 0 |

四个新静态任务与原来的动画子任务使用各自的原生进程。相同构建上的原始 PNG、张量 CSV 和标量 CSV 的 SHA-256 分别相同。源树为 `ac92dd13c20b6a5953b8113d013ecfabf7b23490`。各次的输入族和执行文件散列、状态、时间、原生子作业编号列于记录中。证据范围仍限此次实测的壳中面 Y 向正应力。[第 38 态等效应力拒绝](report.md)继续保留。

## 复验

1. 按[动画调用示例](report.md)导出两种格式。保持输入文件位置与内容不变。
2. 分别在独立工作区调用两次 `render_fringe`，使用相同的 `path` 并依次指定状态 38 和 40。4.13 采用下列参数。4.14 另加 `"render_mode": "private_desktop"`，compact 配置通过 `lspp_run_operation` 的直接执行模式传入参数。

~~~json
{
  "path": "uqpy/d3plot",
  "state": 38,
  "family": "shell",
  "quantity": "stress_y",
  "view": "isometric",
  "averaging": "none",
  "stored_point": "auto",
  "layer": "mid",
  "units": "as_stored",
  "time_units": "as_stored"
}
~~~

3. 在已安装项目依赖并可直接调用 FFmpeg 和 ffprobe 的环境中，使用[复验工具](../../../../tools/verify_movie_endpoints.py)逐个核对动画。三个路径均为完整的作业清单，第二和第三个为单独生成的静态作业。需要保留原工作区及其成品文件。

~~~powershell
python -m tools.verify_movie_endpoints $movieJob $firstStaticJob $lastStaticJob
~~~

复验工具检查独立作业编号、输入、程序、场量参数、播放时刻和各产物散列。FFmpeg 独立解码两个端点为 RGB，核对导出时记录的像素散列。原图按比例缩放并补白到播放尺寸，每个通道的像素平均绝对误差上限为 2.5，64 位 dHash 距离上限为 8。无损 MP4 进一步要求每个像素完全相同。[反例测试](../../../../tests/test_movie_endpoints.py)覆盖重用任务、变更层号、错状态、错时间、错单位和错色等情况。
