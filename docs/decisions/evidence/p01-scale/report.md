# P01　从整模清单定位部件

[检视示例](../../../../examples/workflows/model_inventory.py)先通过 stdio MCP 的 `model_info` 读取完整清单和 INCLUDE 结构，再以部件、材料、截面用户编号的交集生成 `Selector`，调用 `query_entities` 返回各部件的单元数、去重节点数及包围盒。未指定条件时核对所有部件的单元数之和与整模计数。指定过滤条件后，报告仍保留整模清单，选区数据单列。过滤在客户端完成，`model_info` 的接口保持原样。

## 两次独立实测

使用公开 [LS-DYNA Example 20](https://lsdyna.synopsys.com/example-20/) 的几何扩展为 207 层。原件只有 1,456 个壳单元，生成的输入有 301,392 个壳和 324,137 个不同的节点编号，大小为 33,244,328 字节。数据来源、执行环境、命令对应的作业和文件哈希详见[实测记录](observations.json)。P08 生成阵列时的源码和本次检视的源码分别登记。

| MCP 接口和选区 | model_info | 从客户端入口至收到清单 | query_entities | 整个进程 | 两次调用返回的 JSON 字节数 |
|---|---:|---:|---:|---:|---:|
| compact 全部件 | 14.238 s | 20.174 s | 3.991 s | 29.396 s | 2,199 / 1,142 |
| full 仅 PID 2 | 12.847 s | 17.722 s | 4.064 s | 27.319 s | 2,199 / 967 |

两次各用新的服务进程串行运行。单次调用按客户端发起请求至解包返回计时，包含首调加载。入口耗时还计入源树预检和 MCP 服务初始化。整进程耗时由外部计时，含 Python 启动、两个调用、复核和输出。字节数使用无额外空白的 UTF-8 JobResult JSON，排除协议封装，路径长度影响数值。60 秒衡量首个 `model_info` 调用，超时目标未达成时保留已完成的报告并返回退出码 2。该目标不强行终止进程。

两次全局清单一致。两个部件都指向材料 1 和壳截面 1，节点集 101 和壳集 102 分别有 4 和 2 个成员。独立按生成文件的已知固定列复读了全部节点、壳编号、归属和角点，按部件归并角点编号并重算各轴极值。全局几何与过滤查询对同一部件的结果相同，坐标保留原模型单位。

| 部件编号 | 壳单元 | 部件内不同节点 | 最小坐标 | 最大坐标 |
|---|---:|---:|---|---|
| 1 | 211,968 | 227,079 | (0, 0, 0) | (10, 10, 206) |
| 2 | 89,424 | 97,083 | (0, 0, 0) | (1, 1, 206) |

两个部件仍共用首层的 25 个节点。将分部件节点数相加会多算这 25 个节点。脚本只按部件报告节点数，整模节点数来自本次独立核查。两层小阵列的 PID 3 反例在查询前被拒绝，退出码 1，无查询收据或完成报告。

## 复现与限制

在 Windows 上使用 Python 3.11.15、mcp 1.30.0 和项目 `pydyna` 可选依赖。MCP 服务采用干净的 `b017fa74d917a125c60bd52605eeee14b0807165` 源码，新增客户端和测试位于独立导入路径。复跑时使用 [P08 公开阵列生成步骤](../p08-large/report.md)得到两层和 207 层的 `case.k`，按记录核对原始阵列哈希。使用生成目录下的输入文件，勿传入合并重编号后的作业模型。若设置了 `LSPP_ALLOWED_ROOTS`，应包含输入目录。每个输出目录必须尚不存在。

```powershell
python -B -m examples.workflows.model_inventory --model .\mesh-large\case.k --profile compact --output .\inventory-all
python -B -m examples.workflows.model_inventory --model .\mesh-large\case.k --profile full --output .\inventory-one --pid 2 --mid 1 --secid 1
python -B -m examples.workflows.model_inventory --model .\mesh-small\case.k --profile compact --output .\inventory-empty --pid 3
python -B -m pytest -q tests/test_model_inventory.py tests/test_model_target_tools.py tests/test_entity_query.py -m "not native"
```

- 查看 `inventory.json`。输入清单记录相对路径、父文件、引用行、层级和调用前后复核过的 SHA-256。客户端比对实际 INCLUDE 边，并核对 `query_entities` 作业收据中的输入、选择器和返回结果。仅支持模型目录下无重复、无变换的普通相对 INCLUDE，标准壳和实体，且材料和截面必须能唯一解析。一次选取 1 至 1,000 个部件。遇到未核查的块、声明缺失或归属冲突会停止。
- [测试](../../../../tests/test_model_inventory.py)另含两层 INCLUDE 的壳与实体混合手算模型、跨集合类型重号、部件共用节点、错源收据、漏项和范围错误。含既有相关测试共 22 项通过。最小环境仅运行新增测试，1 项通过，4 项缺少 PyDyna 跳过。
- 本次为 L1 主机实测。公开阵列本身为单文件。`model_info` 返回的 `mesh_checked` 为 false，部件查询只核对所选几何，不能代替网格质量检查。没有使用 `corpus:large_private`，未将 `corpus:include_contact` 与 LS-PrePost Keyword Manager 对照。未启动原生程序或求解器，P01 仍需独立验收。

## P01.4 私有模型首次摘要复核（2027-01-01）

使用指定的 `corpus:large_private` 单文件实体模型，分别启动全新 compact 和 full 服务，串行执行[首次摘要计时](../../../../examples/workflows/model_scale_timing.md)。两个入口均在 60 秒内返回只读摘要。计时从工作流入口开始，包含输入预检、服务初始化和首次响应校验，不含 Python 启动及模块导入。服务退出后的复读另计。

独立复核按原文件逐行核对单元编号，确认不同单元数超过 30 万，与两份摘要一致。两次执行时段互不重叠，返回数据逐项相同，输入在执行前后的摘要值一致，未发现引用问题。此次测量只覆盖主机端模型摘要。合并、重编号及网格质量均未在本次调用中验证。

原始回执、输入清单、计时值和代码校验值由本地保管，供授权评审者在本机复验。任务状态仍为部分实现，整项独立评审待完成。
