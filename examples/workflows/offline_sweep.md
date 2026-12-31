# A09 离线测距与批量生成 K 文件

用 `shell` 改壳厚和材料密度，或用 `output` 改 D3PLOT 输出时间间隔。这两个入口串行调用关键字引擎，每行从同一份平坦模型生成一个变体。测节点距离或改零件初速度时，直接看下文的 `keyword` 独立示例。三个入口都不启动 LS-PrePost 或求解器。结果仅描述输入模型和改参情况，不能据此判断模型是否可求解、物理设置是否合理。

## 在临时目录生成示例输入

在项目根目录打开 PowerShell，使用已安装项目依赖和 `pydyna` 可选依赖的 Python 3.11 或 3.12 环境。下面用项目已有的[壳网格示例](../native/quality/shells.k)和关键字引擎在临时目录生成输入副本，加入终止时间和输出时间间隔。项目原件保持不变。该网格为质量检查特意保留了重复单元和零长度边，仅用于练习改参及核对文件，不能直接用于求解。

以下命令在同一 PowerShell 窗口依次执行。首次运行请使用尚不存在的 `$work` 目录。若已生成输入且只想续跑，保留原目录和文件，直接执行下文带 `--resume` 的命令。

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$work = Join-Path $PWD "temp/offline-demo"
New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null
python -c "
import sys
from ls_prepost_mcp.domain.model import KeywordDeck, controls
deck = KeywordDeck.load('examples/native/quality/shells.k', max_references=0)
controls.apply_recipe(deck, 'termination', dict(endtim=0.02))
controls.apply_recipe(deck, 'd3plot', dict(dt=0.001))
deck.save_as(sys.argv[1])
" "$work/input"
if ($LASTEXITCODE -ne 0) {throw '生成示例输入失败'}
$model = Join-Path $work "input/shells.k"
```

## 改壳厚和密度，再扫描输出间隔

零件用户 ID 11 和 22 共用截面及材料，须一起列入 `--parts`。先试[壳设计表](shell_design.csv)的前两组。第一条命令完成后，`summary.json` 应显示 2 组成功、3 组待处理。第二条命令沿用原有结果并完成其余 3 组。

```powershell
python -m examples.workflows.offline_sweep shell --operation thickness-density --model $model --cases examples/workflows/shell_design.csv --parts 11 22 --mass-unit ton --length-unit mm --output "$work/shell" --stop-after 2
python -m examples.workflows.offline_sweep shell --operation thickness-density --model $model --cases examples/workflows/shell_design.csv --parts 11 22 --mass-unit ton --length-unit mm --output "$work/shell" --resume
Import-Csv "$work/shell/summary.csv" -Encoding UTF8 | Format-Table id,thickness,density,nominal_mass_per_area,status,deck
```

以 `thin` 为例，厚度 7.5 mm 乘以密度 7.85×10⁻⁹ ton/mm³，名义面密度为 5.8875×10⁻⁸ ton/mm²。这个数值没有计入附加质量、局部厚度或变形。

继续使用同一份初始输入，把[时间间隔表](plate_intervals.csv)的 9 个变体保存到另一个目录。示例声明的时间单位为秒，ENDTIM 为 0.02 s，首行 DT 为 0.004 s，二者之比应为 5。该比值不能用来预测实际输出帧数。

```powershell
python -m examples.workflows.offline_sweep output --operation d3plot-dt --model $model --cases examples/workflows/plate_intervals.csv --time-unit s --output "$work/intervals"
Import-Csv "$work/intervals/summary.csv" -Encoding UTF8 | Format-Table id,dt,endtim_over_dt,status,deck
```

## 为 `shell` 和 `output` 换用自己的模型和参数表

- 选本地普通文件，模型后缀为 `.k`、`.key` 或 `.dyn`，最多 16 MiB。只处理一个无警告的平坦模型，须有 `*KEYWORD` 和 `*END`，不支持 INCLUDE 和宽字符文件。若配置了 `LSPP_ALLOWED_ROOTS`，模型和 CSV 都要在允许的输入目录中。
- CSV 用 UTF-8，最多 64 KiB，表头下写 1 至 50 行。案例 ID 以英文字母开头，后面可用英文字母、数字、下划线和连字符，总长不超过 48，不区分大小写且不可重复。列顺序、数字语法或 ID 不合规会拒绝整表。
- `shell` 的表头为 `id,thickness,density`。用 `--parts` 列全共享同一截面和材料的零件 ID。要求普通线性壳、统一正厚度 T1 至 T4 和直接填写的正密度 RO，五项均为 10 列定宽字段。材料范围及共享限制见[壳设计示例](shell_design_sweep.py)。厚度和密度须与声明的质量、长度单位相符。非正值、两项均未变化或写入会舍入，均按行拒绝。
- `output` 的表头为 `id,dt`。模型需要单一的 `*CONTROL_TERMINATION` 与 `*DATABASE_BINARY_D3PLOT`，使用直接填写的标准定宽字段和简单 DT，详见[间隔示例](output_interval_sweep.py)。DT 必须为可往返的正十进制数。与原值相同或超过 ENDTIM 时仅拒绝该行。
- 单位仅由调用者声明，不换算。两种操作必须显式给出配套的 `--operation`。不接受其他配方、脚本、原生命令或启动选项。

## 核对 `shell` 和 `output` 的结果并续跑

在模型目录之外指定全新的输出子目录，父目录须已存在，参数表留在输出目录之外。路径不得经过链接、目录联接、网络共享或 `..`。一个目录仅供一批任务独占，运行期间不要编辑输入或结果文件。

| 文件 | 核对内容 |
| --- | --- |
| `summary.csv` | 按原顺序列出请求值、状态、实际写入字段 `written`、派生量、相对路径、SHA-256 及失败原因 `reason`。壳表的 `units` 表示面密度单位，间隔表表示时间单位。 |
| `decks/` | 只保存成功变体。每行都从同一原始字节开始，核对目标字段和全部非目标字节。 |
| `comparison.svg` | 按 CSV 顺序比较名义面密度或 ENDTIM/DT，失败及待处理行留空。 |
| `summary.json` | 成功、失败、待处理计数，输入和汇总文件摘要。 |
| `state.json` | 恢复所需的计划、输入路径和摘要、逐行记录及待发布摘要。含本机路径，保留在本地。 |

首次按 Ctrl+C 会在当前行结束后暂停。也可用 `--stop-after N` 限制本次新处理的行数，N 取 1 至 50。按原命令增加 `--resume`，去掉暂停限制即可继续。已记录的成功和失败行都不会重跑。恢复时重新核对输入、单位、操作、关键实现、检查点和已发布模型。若已写出下一份模型但尚未登记完成，只有其摘要和字段均匹配时才接收。尚未发布的行可重新计算。恢复会重建 CSV、SVG 和汇总 JSON。

退出码 0 表示目前没有失败，仍需看 `pending` 判断是否暂停。退出码 2 表示存在失败行，命令行参数有误时也会返回 2 并打印用法。退出码 1 表示整批被拒绝或读写异常。修正输入时换用新目录，保留原结果供核对。检查点摘要用于发现意外改变，无法防范有人同时篡改文件并重算所有摘要。

## 用 `keyword` 调用 MCP 的 `run_sweep`

`keyword` 在当前 Python 进程内连接 MCP 服务，固定使用 `backend=keyword`。默认的 `compact` 通过 `lspp_run_operation` 直接调用 `run_sweep`，`full` 调用同名工具。两种接口共用同一作业格式，续跑时可切换。没有原生启动、GUI 会话或求解选项。

以下示例独立运行。在项目根目录打开 PowerShell，选用已安装项目依赖的 Python 3.11 或 3.12。测距无需 `pydyna`，速度改参还需安装该可选依赖。用新目录生成最小输入。速度例仅演示卡片写入，没有可供求解的完整网格。

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$demo = Join-Path $PWD "temp/keyword-demo"
$src = Join-Path $demo "input"
$ws = Join-Path $demo "workspace"
New-Item -ItemType Directory -Path $demo -ErrorAction Stop | Out-Null
python -c "
from pathlib import Path
import sys
src = Path(sys.argv[1])
src.mkdir()
(src / 'nodes.k').write_bytes(b'*KEYWORD\n*NODE\n11,0,0,0\n23,3,4,0\n37,3,4,-12\n*END\n')
(src / 'pairs.csv').write_bytes(b'id,start_id,end_id\nfirst,11,23\nsame,11,11\nlast,37,11\n')
(src / 'main.k').write_bytes(b'*KEYWORD\n*PART\nProjectile\n         7         0         0\n*INCLUDE\nshot.k\n*END\n')
fields = ''.join(f'{x:>10}' for x in (7, 2, 0, 0, 0, '-10.0', 0, 0))
(src / 'shot.k').write_bytes(('*INITIAL_VELOCITY_GENERATION\n' + fields + '\n' + '         0' * 8 + '\n').encode())
(src / 'speed.csv').write_bytes(b'id,part_id,vz\n' + b''.join(f'shot{v},7,-{v}\n'.encode() for v in range(600, 1001, 50)))
" $src
if ($LASTEXITCODE -ne 0) {throw '生成示例输入失败'}
```

### 节点距离与单行失败

`node_distance` 接受带普通 `*NODE` 块的平坦模型。按 `id,start_id,end_id` 给出案例名和两个节点用户 ID。`--units mm` 声明坐标、终点减起点的增量和距离都以毫米计。第二行故意重复节点，命令应返回 2。首尾两行的距离仍为 5 和 13 mm，曲线在第二行断开。

```powershell
$pairs = python -m examples.workflows.offline_sweep keyword --recipe node_distance --model "$src/nodes.k" --cases "$src/pairs.csv" --units mm --workspace $ws --workers 2 | ConvertFrom-Json
if ($LASTEXITCODE -ne 2 -or $pairs.failed -ne 1 -or $pairs.succeeded -ne 2) {throw '测距结果与预期不符'}
$pairs | Format-List job_id,units,csv,svg
Import-Csv $pairs.csv -Encoding UTF8 | Format-Table id,status,dx,dy,dz,distance,error
```

### 九组有符号初速度与续跑

`part_velocity_z` 按 `id,part_id,vz` 给出案例名、零件用户 ID 和带符号的全局 Z 向速度。示例沿负 Z 方向，速率从 600 到 1000 m/s，每次增加 50 m/s。目标是已有的定宽 `*INITIAL_VELOCITY_GENERATION`，要求 STYP=2、直接填写 VZ、无旋转和横向速度。可保留主文件目录内普通的相对 `*INCLUDE`。下例实际修改 `shot.k`，每份主文件 `main.k` 原样引用自己的副本。

```powershell
$opts = @('keyword','--recipe','part_velocity_z','--model',"$src/main.k",'--cases',"$src/speed.csv",'--units','m/s','--workspace',$ws)
$first = python -m examples.workflows.offline_sweep @opts --profile full --max-cases 2 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $first.pending -ne 7) {throw '应完成两组并暂停'}
$first | Format-List job_id,status,succeeded,pending
$done = python -m examples.workflows.offline_sweep @opts --profile compact --workers 2 --resume-job-id $first.job_id | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $done.job_id -ne $first.job_id -or $done.succeeded -ne 9) {throw '续跑未完成'}
$done | Format-List job_id,units,csv,svg
$done.cases | Format-Table id,status,job_id,artifact,edited_file
Import-Csv $done.csv -Encoding UTF8 | Format-Table id,part_id,vz,written_vz,status,job_id
```

- 两份 CSV 都用 UTF-8，最多 64 KiB，表头和列顺序须与示例一致。每批 1 至 50 行，案例名遵守上文的 ID 规则，节点和零件用户 ID 为 1 至 2000000000 的十进制正整数。VZ 可带正负号、小数和十进制指数，必须有限且能往返。错误的表头、重复的案例名或无效数字会导致整批拒绝。找不到目标零件或写入定宽字段需要舍入时，仅拒绝该行。
- `--workspace` 指定本地作业工作区，可复用，首次创建时父目录须存在。输入放在其 `jobs/` 之外，遵守 `LSPP_ALLOWED_ROOTS`。测距模型或速度模型的整棵文件树最多 16 MiB。每次省略 `--resume-job-id` 都会新建作业。不要用重复的新建命令续跑。
- 命令输出一份 JSON。`job_id` 为批次 ID，`directory` 指向 `<工作区>/jobs/<批次 ID>/`。`csv` 和 `svg` 是核对过的 `summary.csv` 和 `distance.svg` 或 `velocity.svg` 的绝对路径。CSV 内的文件路径相对批次目录。JSON 的成功行 `cases[].artifact` 是测量 CSV 或主 K 文件的绝对路径。只有成功的速度行有编辑子作业 `job_id` 和实际改动文件 `edited_file`。批次清单为 `job.json`，各终态行有 `c00/case.json` 等收据。
- `--units` 必填，按配方声明长度或速度单位。CLI 在 JSON 和批次目录的 `offline-inputs.json` 记录单位与原始 CSV 摘要。引擎的 CSV 和 SVG 仍用模型单位，不推断、不换算。请保留整个批次目录。
- `--workers` 控制主机线程数，默认 1，可选 1 至 8。`--max-cases N` 只限制本次新派发的行数，取 1 至 50。在同一工作区用原模型、配方、CSV、单位及返回的批次 ID 续跑。更改输入或已登记产物会被拒绝。成功和失败行都不重跑。中断后已派发但无法核实完成的行会记为失败。CLI 只恢复已返回并写好 `offline-inputs.json` 的作业。首次调用若在写入该文件前异常退出，保留现场检查引擎收据。
- `status=partial` 可能表示仍有待处理行，也可能表示部分行失败。分别看 `pending` 和 `failed`。退出码 0 表示暂无失败，2 表示存在失败行或命令行语法有误，1 表示整批被拒绝或读写异常。此流程不验证原生并发。
