# Q09 逐帧验证的场量动画

## 首轮壳中层 Y 向应力

在 4.13 和 4.14 上分别导出公开 UQPy 壳模型的 GIF、MP4。四个文件共十帧，均通过原生场值、图例、逐帧解码及时间轴核对。两版使用不同的图形模式。下表只覆盖本次实测的场量、视角和状态。

| LS-PrePost 文件版本 | 模式 | full · GIF | compact · H.264 MP4 |
| --- | --- | --- | --- |
| 4.13.0.1 | headless | 状态 38、39、40 | 状态 38、40 |
| 4.14.0.1 | private_desktop | 状态 38、39、40 | 状态 38、40 |

## 调用

将 [UQPy 公开算例](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles) 的全部三卷 d3plot 放在工作区的 `uqpy` 目录。用[输入清单](../q02-fringe-display/titles.json)核对文件族。也可以在参数中提供已获准的本地绝对路径。预先配置 LS-PrePost 和结果读取依赖。

在 4.14 上使用 full 配置，调用 `export_movie` 并传入以下参数。

~~~json
{
  "path": "uqpy/d3plot",
  "family": "shell",
  "quantity": "stress_y",
  "averaging": "none",
  "layer": "mid",
  "stored_point": "auto",
  "units": "as_stored",
  "time_units": "as_stored",
  "first_state": 38,
  "last_state": 40,
  "step": 1,
  "format": "gif",
  "fps": 20,
  "width": 1280,
  "height": 720,
  "render_mode": "private_desktop"
}
~~~

使用 compact 配置时，调用 `lspp_run_operation`。这里按模型存储时间选取首尾状态，每隔两个状态采一帧。

~~~json
{
  "operation": "export_movie",
  "execution": "direct",
  "arguments": {
    "path": "uqpy/d3plot",
    "family": "shell",
    "quantity": "stress_y",
    "averaging": "none",
    "layer": "mid",
    "stored_point": "auto",
    "units": "as_stored",
    "time_units": "as_stored",
    "start_time": 36.999202728271484,
    "end_time": 38.0006103515625,
    "step": 2,
    "format": "mp4",
    "fps": 20,
    "width": 1280,
    "height": 720,
    "render_mode": "private_desktop"
  }
}
~~~

4.13 使用相同参数，删除 `render_mode` 即为默认无图形模式。4.14 此例需要显式选择 Windows 独立桌面。仅支持直接批处理，不接管用户图形会话。使用返回的 `JobResult` 时，应核对 `status=succeeded`、全部检查通过及 `artifacts` 中的文件散列和 `verification=verified`。

- 两种选段方式互斥。状态从 1 开始，时间按最近存储状态选取，等距取较早者。步长从起点算起，末帧不超过终点。
- 单段 2 至 1800 帧，宽 64 至 3840、高 64 至 2160，帧数乘宽高至多六亿。默认等轴视角，按比例缩放并补白。逐帧使用各自的原始图例上下限，**相同色块跨帧不一定代表相同数值**。播放帧率与仿真时间单位无关。
- MP4 需要 PATH 中有支持 `libx264rgb` 的 FFmpeg 和 ffprobe，支持每秒 1 至 60 个整帧。GIF 支持 1、2、4、5、10、20、25、50 fps。两者均无音轨。
- 每帧重新执行 `render_fringe` 的适用性和数值检查，要求同一输入、程序、显示方式和采样点。任一帧未通过则不交付动画。无需把整个三维模型上传到仓库。

## 实测与失败边界

[脱敏记录](observations.json)保存完整请求参数（去除本地路径）、输入和程序散列、各帧子作业、PNG、张量、标量、解码 RGB 及成品散列。独立核对使用 ffprobe 和 FFmpeg 逐帧解码并与按同样比例缩放补白的原图比较。20 fps 下 GIF 为 0.15 秒，MP4 为 0.10 秒。两版本首尾帧单独生成的 PNG 在各自版本内逐字节一致。两版相同状态的标量和六分量张量散列相同。

MP4 还原 RGB 逐字节一致。GIF 量化后的最大单通道平均绝对误差低于 0.056（满量程 255），所有帧 dHash 距离均为 0。生产检查仍要求 GIF 量化误差不超过 2.5、dHash 距离不超过 8，解码像素与量化参考逐字节一致。

另留六次未交付作业，区分两种状态 38 的情形。

1. **保留拒绝**。两版本 GIF 和 MP4 的 `von_mises` 对照中，单元 8 的图例最小值为 `2.923e-05`。原生值 `2.9230048312456347e-05` 与读取值 `2.923005004472579e-05` 分处末位半步 `5e-11` 的两侧。检查仍报 `Image disagrees with reader: ['min']`，没有放宽容差。
2. **修复投影核对**。4.14 的 `stress_y` 两次原先报 `Hole in projected face`。更正网格线与面投影核对后，相同参数、相同首帧 PNG 通过。三个状态分别核对 18,735、18,369、18,368 个着色像素。上述四个成品只统计 `stress_y`。

[记录回归](../../../../tests/test_movie_receipts.py)检查程序与输入身份、时间轴、画面摘要及两类拒绝。[编码和工具测试](../../../../tests/test_export_movie.py)覆盖尺寸、采样、身份变化和损坏帧。离线测试不启动 LS-PrePost。

## 五版壳内层等效应力复测

在干净提交 `96193f8e751803798e18cda395880a4608af084b` 上，对同一公开三卷模型调用 MCP。各版本独立调用两次 `render_fringe`，固定状态 37、39，随后分别用 full 和 compact 导出。将上面的参数改为 `quantity=von_mises`、`layer=inner`，保留 `stored_point=auto`、`averaging=none` 和原存储单位。

| 入口和格式 | 选段 | 输出 | 实际状态 | 时长 |
| --- | --- | --- | --- | --- |
| full · GIF | `first_state=37`、`last_state=39`、`step=1` | 960 × 540，25 fps | 37、38、39 | 0.12 秒 |
| compact · H.264 MP4 | `start_time=36`、`end_time=38`、`step=2` | 1280 × 720，20 fps | 37、39 | 0.10 秒 |

MP4 按最近存储状态选取起止时刻，实际首尾时间为 35.99999237060547 和 37.99950408935547。GIF 中间帧为 36.999202728271484。三态各有 75 个存活壳单元。原生六分量与各单元三个存储点逐一比对，仅第 2 点全部精确匹配。由这六个分量独立计算等效应力，与读取值、原生标量和图例核对。五个版本在相同状态下的张量、原生标量和读取结果文件摘要一致。

| 安装版本 | 模式 | GIF 最大单通道平均绝对误差，向上取六位小数 | GIF 最大 dHash 距离 | MP4 像素差异 |
| --- | --- | ---: | ---: | --- |
| 4.10.11 | headless | 0.630396 | 1 | 无 |
| 4.11 | headless | 0.614919 | 1 | 无 |
| 4.12 | headless | 0.086465 | 0 | 无 |
| 4.13 | headless | 0.117765 | 0 | 无 |
| 4.14 | private_desktop | 0.086596 | 0 | 无 |

4.10.11 的文件版本为 `4.10.0.1`。4.11 只在临时配置副本关闭帧率叠字，原配置摘要未变。10 个动画均只有一个视频流。逐帧核对解码 RGB、时间戳和状态顺序，再将每段首尾帧与独立生成的同版本静态图比较。10 张静态图的 PNG 与对应原始帧逐字节一致。GIF 误差来自颜色量化，MP4 经等比缩放补白后逐像素一致。

这次新增的是内层结果。状态 38 的内层最小值在单元 4，中层此前被拒绝的最小值在单元 8。该中层反例仍保留，图例容差不变。[五版记录](von-mises-d14.json)给出每帧作业、图例、原始与解码摘要以及 ffprobe 时间基。[离线回归](../../../../tests/test_movie_von_mises_matrix.py)逐项检查与先前记录、独立静态图和跨版本数值的关系。
