# G04 在壳体局部区域查找应力峰值

[客户端](../../../../examples/workflows/shell_hotspot.py)回答一个具体问题。在指定状态和指定存储点，哪些活壳的质心仍位于给定空间范围，它们的等效应力最高处在哪里？每一行给出壳用户编号、节点连接、质心、本状态存储的六个带符号应力分量和 von Mises 应力。峰值另给出节点坐标及同一单元的时程校验值。

## 坐标、取值与并列

- `--configuration reference` 使用结果文件中的参考坐标，`deformed` 使用指定状态保存的当前坐标。两者都在模型坐标中按包含边界的轴对齐盒筛选。在指定状态读取应力及删除标志，切换坐标不会改变取值时刻或应力分量坐标系。未解释 CMPFLG，单位保持原样。存储点和状态均从 1 开始。
- 复用 [G03 临时几何投影](../../../../examples/workflows/selector_states.py)和项目 Selector 解析 Part 与盒的交集。三角壳只计三个角点，四边形计四个角点。删除壳不参与排名，选区为空时拒绝。仅从 d3plot 取几何数据，未打开相邻关键字文件。
- 通过 stdio 将选中 ID 每组最多 1,000 个交给 `query_entities`，逐一核对连接顺序、节点位置、状态和 Part。保留材料和截面未知的 `partial`，相关 ID 为空。此处的几何选区由客户端解析，服务端按 ID 查询。
- 通过 Q03 `extract_field` 核对整个 Part 的活壳张量与等效应力各一组 CSV、NPZ。根据 ID 从 NPZ 中选取局部结果，用 Q05 `extract_history` 回读峰值单元同一点、同一状态的值。多点壳需要明确的存储点，这里没有把查询接口的默认值当作壳层值。
- `selection.csv` 的 `is_peak` 标出所有达到 NPZ 精确最大值的行，仅对其中最小的用户 ID 执行 Q05 回查。`near_peak` 另标出与最大值相差不超过其绝对值 2 × 10⁻¹² 的所有行，含峰值。这个门槛取自读取器标量 NPZ 的数值核对容差，表示计算上的接近程度，不表示仿真误差或安全裕度。`summary.json` 记录两种计数、以模型应力单位表示的门槛、最多 20 个候选、第二名和差值。

## 复验

安装项目的 results、pydyna 可选依赖，使用仓库根目录和 src 作为 PYTHONPATH。从 [trailblazingfive 的公开蜂窝压溃模型](https://github.com/trailblazingfive/honeycomb-crushing/tree/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/ls-dyna-model)准备 d3plot、d3plot01、d3plot02，核对[输入摘要及记录](observations.json)，遵守[原许可](https://github.com/trailblazingfive/honeycomb-crushing/blob/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/license.txt)。`$plot` 为该 d3plot 主文件。已配置 LSPP_ALLOWED_ROOTS 时应允许这个输入目录。输出目录需全新并位于结果族之外。

~~~powershell
foreach ($profile in 'full','compact') {
    foreach ($frame in 'reference','deformed') {
        python -B -m examples.workflows.shell_hotspot "$plot" --state 7 --part-id 1 --point 1 --box 2567 1255 0.028 2568 1256 0.032 --configuration $frame --profile $profile --output "$out/$frame-$profile"
    }
}
python -B -m examples.workflows.shell_hotspot "$plot" --state 7 --part-id 1 --point 1 --box 2567 1255 0.034 2568 1256 0.040 --configuration reference --profile compact --output "$out/control"
python -B -m examples.workflows.shell_hotspot "$plot" --state 7 --part-id 1 --point 1 --box 2567 1255 0.034 2568 1256 0.040 --configuration deformed --profile compact --output "$out/empty"
~~~

最后一条预期拒绝，提示 `Empty live shell selection`，不创建输出或启动 MCP。主机实测使用提交 `b017fa74d917a125c60bd52605eeee14b0807165` 对应的服务端和 LASSO 2.0.4，未启动求解器或原生程序。标题解码警告 `UnicodeDecodeError` 已保留，按用户 ID 核对。五个非空选区共 10 个部分成功的几何查询、10 个成功的场提取和 5 个成功的时程作业。两种配置在各自的坐标模式下生成相同的选区 CSV 摘要。

| z 范围 | 坐标 | 选中壳数 | 最大值 ID | 等效应力 | 近并列 ID |
| --- | --- | ---: | ---: | ---: | --- |
| 0.028 到 0.032 | 参考 | 1,020 | 11662 | 89,592,091.94037 | 11662、11967 |
| 0.028 到 0.032 | 变形 | 1,605 | 13866 | 89,596,831.46005 | 13866 |
| 0.034 到 0.040 | 参考 | 1,530 | 12959 | 89,596,878.69147 | 12959 |
| 0.034 到 0.040 | 变形 | 0 | 无 | 无 | 无 |

第一组范围在两种坐标下共有 1,019 个相同用户 ID。按第 7 态当前坐标筛选时，586 个进入，1 个离开。单元 13866 的连接顺序为 14768、6947、6948、14779，质心 z 从参考位置 0.035 移至约 0.03139539。两个不同坐标下的峰值不能据此解释为同一单元的应力增量。

## 独立核对及边界

离线脚本对每组按原始节点位置复算质心，用对称矩阵的主值差独立计算等效应力，并检查全部七个时刻的峰值单元历史。Q03 张量 CSV、NPZ 与[分批对照](../q03-wide-shell/report.md)中同一 Part 的 10,200 行存储点 1 工件 SHA-256 一致。另按用户 ID 将已保存的 4.13.0.1 原生 mid 六分量与上述选区对齐，复算同一选区的等效应力。这项离线对照未复跑原生，也没有用原生程序做几何选区。

参考坐标下 11662 与 11967 的 NPZ 差值约 1.49 × 10⁻⁸，小于约 1.79 × 10⁻⁴ 的近并列门槛。直接以普通双精度计算正应力差平方和时，舍入可能颠倒两者次序。用原存储张量按 70 位十进制运算，11662 仅高约 8.60 × 10⁻⁹。用原生六分量按相同方式复算，两者均为约 89,592,089.77，精确并列。变形坐标选区的首位 13866 则比第二名 8275 高约 405.97，原生六分量复算仍以 13866 居首。

真实样本没有删除行，缺失删除状态、删除行、错时刻、三角壳重号、错误连接与精确并列等由[单测](../../../../tests/test_shell_hotspot.py)覆盖。只验证本例中的普通多点壳结果，未验证求解器材料、截面、任意网格层号或可接受应力上限。
