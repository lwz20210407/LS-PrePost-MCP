# G04 三角壳单元识别离线复验

在干净提交 82a17e5e5614b0d562a32cee0574d9772ae04c2a 上复验 keyword Tri3 查询。G04 保持 partial / L1。此次涉及已登记的 entity_query.py 一个产品文件，三份测试的 Git blob 均与上次一致。

## 核对内容

自建模型包含节点 11、22、33，坐标分别为 (0,0,0)、(3,0,0)、(0,3,0)。壳单元 41 属于 Part 7、Section 2、Material 3。单文件与 INCLUDE 模型中，第四槽重复第三节点、为零或留空时，查询结果均为 [11,22,33,33]，并明确标识为规范化连接。Part 只计三个节点，包围盒从 (0,0,0) 到 (3,3,0)。缺少前三个真实节点中的任意一个、第四槽引用不存在的 99 时，查询均失败。四边形输出保持原状，主文件及包含文件字节未变。

| 环境 | 测试范围 | 通过 | 跳过 | 失败 |
|---|---|---|---|---|
| 已安装 SDK | 三角壳、实体查询、稀疏索引 | 46 | 1 | 0 |
| 模拟缺少 SDK | 三角壳 | 1 | 30 | 0 |

正常环境只跳过缺少 SDK 时才运行的对照。第二个独立 Python 进程在导入项目之前用 sys.meta_path 拦截 ansys 及其子模块，确认没有加载任何 Ansys 模块。30 项依赖 SDK 的测试跳过，唯一运行的对照实际调用 query_entities。落盘的作业结果为 failed，错误类型为 Unsupported，data 是空对象。该模拟只覆盖缺少可选依赖的行为，完整最小依赖环境仍需另验。

## 复现范围

在该提交的干净工作树中使用 Python 3.11.15，将 PYTHONPATH 指向当前树的 src 和根目录。下列命令的 I04_G04_TEMP 指向仓库外的全新目录。采集时另以包装脚本禁止 Service._native 派发，关闭 pytest 外部插件自动加载。SDK 缺席对照在上述拦截生效后只运行第一个测试文件，输出使用单独目录。

~~~sh
python -B -m pytest tests/test_entity_keyword_triangles.py tests/test_entity_query.py tests/test_entity_sparse_index.py -q -rs -p no:cacheprovider --basetemp "$I04_G04_TEMP/pytest" --junitxml "$I04_G04_TEMP/junit.xml"
~~~

两次执行前后的四次源码快照均为 970 个文件，SHA-256 为 08dad24aa53d43a7e913d7eb53745861023c8dc50691dfca5274b8835e162f5d。Git 工作树均干净，实测跟踪文件差异为空。JSON 记录九个产品文件、三个测试文件的实际 Git blob 与统一 LF 后的 SHA-256。原始日志、JUnit、模块观察记录和作业清单仅保留私有副本，公开记录包含校验摘要。

## 历史与限制

[旧报告](../g04-include-compatibility-refresh/report.md)和[旧证据](../g04-include-compatibility-refresh/evidence.json)按原始身份保留。修前提交 2911adeec75a1f504976d66f8a7bdd999ca29d3a 的历史基线选中 27 项，其中 8 失败、19 通过，另有 4 项未选。旧干净提交 abcf22023311222e9d8dcf0f75d475f5fe6831ae 的 46 项通过、1 项跳过及当时的 SDK 缺席模拟仅作历史记录，均未计入本轮。

两次运行均未调用原生 LS-PrePost、GUI 或求解器。既有原生证据保持其原始版本。本轮未验证原生 INCLUDE 处理或变换模型保存重开，BEAM、TSHELL、完整结果几何选择与材料显式映射等缺口仍在。
