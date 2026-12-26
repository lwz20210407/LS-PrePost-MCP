# 从工程问题找到可复核的操作

在仓库根目录运行。先按[安装说明](../../docs/INSTALL.md)准备环境。以下命令使用 PowerShell。示例客户端随源码提供，已安装的服务器也能单独返回方案。自然语言只用来检索，不会自动绑定文件、用户 ID、单位、尺寸或宏代码。

## 先确认范围

```powershell
python -m examples.workflows.engineering_request "提取接触力时程并计算峰值和冲量"
python -m examples.workflows.engineering_request "peak triaxiality of active solids" --profile full
```

预览返回 `plan.id`、操作顺序、需提供的输入、每个操作的必填参数、原生核对范围和验收条件。未命中时 `plan` 为 `null`。预览不打开模型，不创建工程作业。先把同时涉及多个目标的问题拆开。数字放到结构化参数中，例如检索时写“接触力时程”，执行时用 `--entity-id 48`。

现有 MCP 客户端可以直接查询。full 调用 `search_workflows(query="接触力时程", limit=1)`。compact 可先用 `lspp_find_operations(query="search_workflows")` 确认入口，再将以下参数传给 `lspp_run_operation`。

```json
{"operation":"search_workflows","execution":"direct","arguments":{"query":"接触力时程","limit":1}}
```

只把 `kind=workflow_plan` 的行用作操作提示，检查 `parameters_and_selection` 和 `acceptance`。教程行仍是 `documented_not_automated`。兼容名称保留至 v0.6，迁移目标 `search_docs` 查参考文献，两者没有等价调用保证。需要专门的命令或字段说明时再查参考库。服务端的方案匹配使用有限的中英文词组，无法理解任意组合条件。

## 按方案执行

为每条命令指定各自的新输出目录，放在输入目录之外。下例假定 `$out` 是可写目录，`$exe` 是明确选定的 LS-PrePost 可执行文件。环境中的默认程序不会触发原生作业。传入 `--native-executable` 才启用相应的无图形运行。

| 需求 | 对应数据或权限 | 验收结果 |
|---|---|---|
| 接触力 | rcforc 或 binout 族及接触用户 ID | 两侧分别计算合力、峰值和三向有符号冲量 |
| 截面力 | secforc 或 binout 族及截面用户 ID | 保留存储坐标轴，ASCII 另核对打印模长 |
| 宏拾取 | 扁平关键词模型，参考构形的单节点选择器 | 仅准备，或核对实际选中节点及整模导出 |
| 末态三轴度 | 带删除标记的 d3plot 族，安装 results 扩展 | 从存活实体选峰值，沿该用户 ID 追踪等效应力 |
| 盒体网格 | 明确的宽、高、深，安装 pydyna 扩展 | 发现并运行 A08 的 box_mesh，核对八个角点和单个实体的连接 |

### 接触力与截面力

`$forces` 的布局和固定来源见[八个公开工况](../../docs/decisions/evidence/a10-engineering-workflows/forces.md)。碰撞盒有明确单位，头盔工况保留原单位。参数只声明原始单位，不执行换算。

```powershell
python -m examples.workflows.engineering_request "接触力时程" --execute contact_force_history --source "$forces/crash-d12-p13/rcforc" --entity-id 48 --force-unit N --time-unit s --output "$out/crash-d12-p13"
python -m examples.workflows.engineering_request "section force curve" --profile full --execute section_force_history --source "$forces/helmet-r2/secforc" --entity-id 1 --output "$out/helmet-r2"
```

查看输出中的 `report/index.html`、各侧 CSV 和 `report/summary.json`。原生对照仅适用于 ASCII 三向分量。冲量从首个实际时刻开始累计，单个样点没有末冲量。参考轴未知时不要推断全局方向。

### 单节点宏

从[模型清单](../../docs/decisions/evidence/a10-engineering-workflows/models.json)取得 edge 条目的归档，核对哈希，令 `$model` 指向解压后的 `contact.edge.k`。以下第一条执行命令只准备宏，第二条包含原生执行。两次使用独立作业，分别核对输入哈希与选中节点。

```powershell
$cases = Get-Content -Raw -Encoding UTF8 docs/decisions/evidence/a10-engineering-workflows/models.json | ConvertFrom-Json
$edge = $cases.cases | Where-Object case -eq 'edge'
$edge.selector | ConvertTo-Json -Depth 12 | Set-Content -Encoding utf8 "$out/edge-selector.json"
python -m examples.workflows.engineering_request "宏拾取节点" --execute macro_pick --source "$model" --selector-file "$out/edge-selector.json" --output "$out/preview"
python -m examples.workflows.engineering_request "macro node pick" --execute macro_pick --source "$model" --selector-file "$out/edge-selector.json" --output "$out/pick" --native-executable "$exe"
```

预期选中节点 124。把选择器替换为 `ambiguous_selector` 会得到四个候选，示例拒绝继续。固定宏展开为 cfile，`picked.k` 是整模导出，选中结果以 `selection.txt` 为准。

### 存活实体和特定部件

```powershell
python -m examples.workflows.engineering_request "末态存活实体的三轴度峰值" --execute solid_peak_history --source "$d3plot" --output "$out/whole"
python -m examples.workflows.solid_peak_history "$orderD3plot" "$out/part" --part-id 2000 --profile full
```

检索方案默认全模型。第二行直接使用支持部件过滤的专用客户端，`$orderD3plot` 指向 [order_d3plot](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/order_d3plot) 结果族主文件。需要明确存储的用户 Part ID。筛选先于求峰值，计数也限于所选部件。多存储点先分别平均应力分量，再求不变量，不推断与原生层的等价性。原生核对限时间轴和单存储点的等效应力时程。

### 盒体配方

```powershell
python -m examples.workflows.engineering_request "用 Block Mesher 创建盒体网格" --execute box_mesh --dimensions 5 1.5 2.25 --output "$out/box" --native-executable "$exe"
```

`find_recipe` 返回的本机配方必须与仓库内的 T2 定义一致。示例核对 `run_recipe` 结果、模板摘要和网格几何，不判断工程网格质量。

## 读取回执

统一入口完成后将 `request.json` 写在输出目录顶层。按 `summary` 找到摘要文件，按 `summary_sha256` 复核内容。宏仅准备时 `outcome=prepared` 且 `executed=false`。缺少成功回执时检查错误和各作业日志，不把中间 CSV 当作完整结果。专用客户端直接写 `summary.json`。实测范围见[分版本记录](../../docs/decisions/evidence/a10-engineering-workflows/report.md)。
