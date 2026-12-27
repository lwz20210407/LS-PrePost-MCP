# A07　从录制文件中提取可复跑的截面力时程

[命令转换示例](../../../../examples/workflows/recorded_history.py)支持一段 ASCII SECFORC 打开、选择一个截面的一条 XYZ 分量、再导出一条曲线的记录。输入路径和分量经审阅后才可进入新作业。支持 full 与 compact 两种 MCP 路由。配方参数为截面用户编号和分量，模型时间、力值及局部坐标系沿用文件声明。

## 复验材料

- [Get_Normal_Force.cfile](https://github.com/yannikmayerm/FE-Simulations/blob/d14ad4c49b54342b206afde3b9391ceb2cf126b8/metamodel_deviation_analysis_clinch_joints/0Data/07_shear_test/Get_Normal_Force.cfile) 随板材连接剪切试验的公开项目提供，文件头标有 LS-PrePost 4.6.15。原记录选取截面 1 的第 2 个力分量。仅凭文件头无法判定是否由用户逐步手工录制。
- 本轮明确换用[公开的头盔试验输出](https://github.com/pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e/bo-runs/run2/pendulum/secforc)。输入含 250 个时刻，截面用户编号为 1，写出的局部参考编号为 33377。示例依据文件中的 XYZ 列名工作，不从脚本文件名推断法向力或物理单位。
- 从上述固定提交按原字节自行取得记录和数据，校验文件大小和 SHA-256，详见[实测记录](observations.json)。两份第三方原件、逐行审阅材料与结果曲线均留在仓库外。此处只复现独立的截面力提取，未重建剪切模型或执行求解器。

## 审阅与回放

使用仓库的 Python 环境，从仓库根目录运行。将 `$recording` 指向上述记录，`$source` 指向名为 `secforc` 的文件。若设置 `LSPP_ALLOWED_ROOTS`，两者均须位于允许目录内。每次指定新的输出目录。首次运行仅通过主机 MCP 读取 ASCII 数据。

```powershell
python -B -m examples.workflows.recorded_history --recording "$recording" --source "$source" --output "$work/preview" --profile compact --section-id 1 --axis y
```

检查 `review.json` 的行号、分类、原参数和新参数，对照 `retained.txt` 与 `projection.cfile`。本例第 3 行涉及原 d3plot，已排除且不访问。第 4 和第 5 行的消息控制保留为 `unverified`。原始字节另存为 `source.txt`。只从保留文本中移除已识别的纯视图行，已识别的数据操作会改写为受控命令。录制文本、原文件路径和不明命令不会传给 LS-PrePost。存在多段提取、命令混排导致的歧义或超出 XYZ 的分量时拒绝转换。

审阅通过后将 `$reviewed` 设成这次预览打印的 `review_sha256`，将 `$exe` 设成指定的 LS-PrePost 可执行文件。确认范围仅为这份确定的提取操作。修改录制内容、数据、参数或接口配置都需要重新预览。保留的未知行不妨碍执行已确认的提取。

```powershell
python -B -m examples.workflows.recorded_history --recording "$recording" --source "$source" --output "$work/replay" --profile compact --section-id 1 --axis y --review-sha256 "$reviewed" --native-executable "$exe"
```

也可单独运行预览生成的 L2 用例。本轮原生实测均由这些生成用例驱动。每次测试只有一个无图形作业。

```powershell
$env:A07_RECORDING = "$recording"
$env:A07_SECFORC = "$source"
$env:A07_REVIEW_SHA256 = "$reviewed"
$env:A07_EXECUTABLE = "$exe"
python -B -m pytest -q -c pyproject.toml -m native "$work/preview/test_recorded_section.py" --basetemp "$work/test"
```

参数化模板为 `template.cfile`，其中 `section_id` 只接受正整数，`component_code` 取自项目 Q06 的 X、Y、Z 编码。原生导出采用受控的 XY 数值对。核对实际执行文件与 `projection.cfile` 逐字节相同后，检查原生与主机样本数和全部时刻、数值。时间容差为参考时刻绝对值乘 10⁻⁶。数值容差为参考值绝对值乘 2×10⁻⁵，再加全曲线绝对峰值乘 10⁻⁶。无插值、截尾、平滑或单位转换。通过后输出 `history.csv` 与 `summary.json`。CSV 有时间、用户编号和所选命名分量，内容来自核验过的主机数据。它与原命令使用的 MS CSV 格式不同。

## 实测结果

服务源码来自干净提交 `b017fa74d917a125c60bd52605eeee14b0807165`，候选客户端及测试单独加入导入路径。核对每项的输入字节、原生命令、回显、进程状态、XY 文件、CSV 和 JUnit 记录。原生引擎单独给出的状态为 `unverified`，端到端判定使用实际数据。所有已验证原件曲线均与逐行读取原始十进制列的独立复算一致。ASCII 图例的一行未被解析为正整数实体标题，警告保留。选择按截面用户编号进行。

| 公开原件 | MCP 接口 | 绝对峰值处的带符号分量 | 所在时刻 | 4.10.0.1 | 4.11.0.1 | 4.12.0.1 | 4.13.0.1 |
|---|---|---:|---:|---|---|---|---|
| 截面 1，Y | compact | 0.068011 | 17.5002 | 通过 | 通过 | 通过 | 通过 |
| 截面 1，Z | full | −4.8533 | 11.3004 | 通过 | 通过 | 通过 | 通过 |

## 编号与文本格式对照

[测试文件](../../../../tests/test_recorded_history.py)含两种补充夹具。第一种为手算 5 点双截面数据，第二种以公开原件的 250 点为基础，在每一时刻追加编号 2 的截面，并将三向力反号以区分选择。该改动仅用于读数与身份对照，力矩和质心沿用原行，不能解释为另一个求解工况。下列代码令 `public` 为公开原件的 Path 对象，`base` 为仓库外的新目录，可生成各组输入。

```python
from tests.test_recorded_history import derive_fixture, fixture

raw = derive_fixture(public.read_bytes())
lines = raw.splitlines(keepends=True)
cases = {"synthetic": fixture(), "pair": raw}
for mode in ("single", "spaced", "packed"):
    rows = lines[:14] if mode != "single" else lines[:5] + lines[6:14]
    for i in range(14, len(lines), 7):
        if mode != "single":
            rows += lines[i:i+3]
        if mode == "spaced":
            rows.append(b"\n")
        rows += lines[i+3:i+6]
        if mode != "packed":
            rows.append(b"\n")
    cases[mode] = b"".join(rows)
for name, data in cases.items():
    (base / name).mkdir(parents=True)
    (base / name / "secforc").write_bytes(data)
```

手算夹具用于 compact 截面 1 的 Y 分量试验。4.13 的选择无匹配项，进程退出码为 0，未生成曲线，工作流判定失败。其余格式对照使用 full、截面 2 的 X 分量。各组主机 CSV 完全一致，250 点的带符号绝对峰值为 −0.76821，发生在 12.7002。

| 4.13.0.1 数据布局 | 每次观察的时间点数 | 判定 |
|---|---:|---|
| single，只有截面 2，每条记录后留一空行 | 250 | 通过 |
| spaced，两个截面，每条记录后留一空行 | 250 | 通过 |
| pair，两个截面，每个时刻后留一空行 | 333 | 失败，第 251 至 333 个点都是零对 |
| packed，两个截面，记录间无空行 | 374 | 失败，第 251 至 374 个点都是零对 |

公开的 [LSDA 转换实现](https://github.com/qd-cae/qd-cae-python/blob/805e19645c2acaf8725194a0803e2e86fda7201d/qd/cae/dyna_cpp/dyna/binout/lsda/l2a.c#L491-L506)在每一截面的第三行后额外留一空行。spaced 与此处的行布局一致。两个失败的双截面变体保留了正确的 250 点前缀，但其后时钟回到零，整个导出被拒绝。该对照确认了本例对记录间空行的敏感性，未推断原生程序的内部实现。没有删尾后按通过计算。

另以同一份 spaced 输入和 full 接口分别选择截面 1 的 Y、X 与截面 2 的 X。三次均有 250 个时刻。只改分量时，带符号绝对峰值从 0.068011 变为 0.76821。保持 X 分量、只改编号时，两条曲线逐点互为相反数。由此可区分两个参数各自的作用。

共执行 15 个生成的 L2 用例，12 个通过，3 个失败。通过组汇总检查 3,000 个采样点。失败项保留作业标识、退出码和异常类别，没有发布完成报告或成功时程。

## 限制

录制文本限定为不超过 1 MiB 的 UTF-8 文件，显式数据文件不超过 64 MiB。只支持一个截面和一个力分量。实测仅证明参数化提取路径及列明的案例。完整 GUI 会话、通用命令转换、原始剪切案例重演和其他菜单语义仍未覆盖。运行新增与相关主机回归共 119 项通过，最小环境中的 17 项新增测试也通过。
