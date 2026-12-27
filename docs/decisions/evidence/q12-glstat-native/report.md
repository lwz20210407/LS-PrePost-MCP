# Q12 从原始 GLSTAT 逐点核对原生曲线

## 一次调用核对能量

在 full 配置调用 `check_energy`。示例文件位于许可目录中，路径可替换。

~~~json
{
  "path": "hemi.draw/hemi_draw.glstat",
  "input_format": "ascii",
  "include_parts": false,
  "units": "as_stored",
  "time_units": "as_stored",
  "native_check": true
}
~~~

在 compact 配置调用 `lspp_run_operation`。

~~~json
{
  "operation": "check_energy",
  "execution": "direct",
  "arguments": {
    "path": "D12_Position13_3mm/glstat",
    "input_format": "ascii",
    "include_parts": false,
    "units": "as_stored",
    "time_units": "as_stored",
    "native_check": true
  }
}
~~~

这条路径读取一份不超过 64 MiB 的 GLSTAT，在独立作业内暂存同一文件，启动一次无界面批处理。`native_check` 默认为关闭。核对时，`data.native_comparison.branches.glstat` 列出已对照的分量、时刻数与未核对的原始列。`jobs[0].curves` 给出各量的导出列名、非零记录数、绝对差与文件摘要。作业的 `verified_subset` 表明所列原始分量通过核对，模型是否符合工程要求仍由用户阈值决定。

[五版本实测](direct.json)采用下表相同的三份原件和输入参数，提交 a4f39922f9941ded1c950ecef9f7f10bb503c3af。4.10.11、4.12、4.14 使用 compact，4.11、4.13 使用 full。4.10.11 的文件版本资源为 4.10.0.1。每版实跑三次，各核对 11 项能量分量，共 23,353 个时刻与数值对。五版共 15 个独立批处理、165 条曲线、116,765 个数值对。每份输入在五版生成的两种原生曲线文件和主机能量 CSV 分别逐字节一致。三个输入的 `curves_sha256` 校验[独立采集](observations.json)的完整曲线记录，去掉原文能量比后按键排序，保留两种文件摘要和对照误差。

冲压案例的刚性墙能量、碰撞盒的 `drilling_energy`仍列在未核对列中。能量比属于额外的原文比值，只在下方独立工作流核对。任何已记录分量存在中间空缺、时刻被单精度合并或列名不一致时，本次核对都会失败。缺整列时仍报告未知。该功能不覆盖 ASCII MATSUM 原生验证。需要按部件对照时，此处已有 [binout 实测](../q12-native-binout/report.md)。

## 独立采集 12 条原生曲线

在 LS-PrePost 4.13.0.1 上，对三个原始文件分别用 compact 的 `run_script` 执行一次无界面批处理。每个文件都生成 12 条曲线，每条分别导出 XY 数值和带列名的 CSV。两种格式表示同一条曲线。三组共有 25,476 个时刻与数值对。

| 输入 | 时刻数 | 侵蚀内能首次非零的状态与时刻 | 非零时刻数 | 侵蚀内能峰值 | 平衡残差最大绝对值 |
| --- | ---: | --- | ---: | ---: | ---: |
| [VTK 半球冲压](../q12-hemi-draw/report.md) | 121 | 无 | 0 | 0 | 0.856 |
| [铝碰撞盒 D12_Position13_3mm](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/data/D12_Position13_3mm/glstat) | 1,001 | 26，0.00074984 | 976 | 34,000 | 440 |
| [铝碰撞盒 D12_Position30_3mm](https://github.com/SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022/data/D12_Position30_3mm/glstat) | 1,001 | 25，0.000719954 | 977 | 80,547.1 | 240 |

各自保留原始单位，不跨模型比较数值大小。[回执](observations.json)记录原始来源、输入 SHA-256、程序和回显摘要、主机与原生作业编号，以及每条曲线两种导出的摘要。仓库没有复制输入和原生文件。

### 独立采集的核对范围

- 主机沿用[冲压原件](../q12-hemi-draw/host.json)和[碰撞盒原件](../q12-ascii-erosion/observations.json)中已有的 `check_energy` 作业。逐项核对原始 GLSTAT 点线标签、时间、11 个能量分量、侵蚀分量和以及平衡残差。未给定阈值，`passed` 保持空值。平衡残差使用记录总能量减去初始总能量与外功增量之和，没有重复加入侵蚀量。
- 原生作业来自提交 `46faa7f5fd99313f903b0250a0740d05c4309f7f`。曲线 1 至 4 对应动能、内能、总能量和文件中打印的能量比。曲线 5 至 9 对应弹簧与阻尼器能量、沙漏能、系统阻尼能、滑移能和外功。曲线 10 至 12 对应侵蚀动能、侵蚀内能和侵蚀沙漏能。第 4 项只与原文能量比核对，不能替代 `check_energy` 的筛查比例。
- 编号参考 [LSTC 教程第 52 页](https://ftp.lstc.com/anonymous/outgoing/jday/manuals/ls-prepost-tutorial.pdf#page=52)和 [Ansys 成形教程第 58 页](https://lsdyna.ansys.com/wp-content/uploads/2023/01/MFGUI_Tutorial_Forming.pdf#page=58)。每个编号还必须通过实际导出的两行名称检查与全时程数值核对。三个文件里的系统阻尼能、侵蚀动能、侵蚀沙漏能均为零，不能证明这三项的非零行为。弹簧与阻尼器能量在三个文件中均为极小常数。
- 每个时间和分量按单精度转换，再按原生 `%.10e` 输出精度比较。XY 和 CSV 的每个数都与该结果一致。回执中的绝对差相对于原始十进制数值，保留了单精度转换和打印的影响。没有插值、重排或删去零点。
- 这组证据验证独立脚本与主机结果的对应关系，未使用 `check_energy(native_check=True)`，未验证 MATSUM 或工程阈值，也不代表所有版本的命令编号相同。

### 复现独立采集

将仓库根目录和 `src` 放入 PYTHONPATH，按回执下载并核对原件。[客户端](../../../../examples/workflows/glstat_native.py)第一条命令只准备计划。第二条命令要求本机有效的可执行文件、配置和新的输出目录，分别调用 `check_energy` 与 `run_script`。所有原生调用依次执行。

~~~text
python -m examples.workflows.glstat_native path/to/glstat
python -m examples.workflows.glstat_native path/to/glstat --execute comparison --executable lsprepost.exe --config lsppconf
~~~

结果存放在 `comparison/summary.json`，两次调用的原始记录保存在各自作业目录。[校验器](../../../../src/ls_prepost_mcp/native_glstat.py)也用于复读已保存的原生作业。[离线回归](../../../../tests/test_glstat_native_workflow.py)检查两种导出混淆、零曲线换名、时刻在单精度下重合、缺测和格式错误。
