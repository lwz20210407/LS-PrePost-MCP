# 路线图

任务范围、顺序和验收以 [tasks.yaml](../tasks.yaml) 为准。[12 月 27 日交付目标](DELIVERY.md)列出各项待补的功能和验证。逐项状态见 [任务目录](TASKS.md)，交接记录见 [开发看板](COORDINATION.md)。

## 当前交付目标（2026-12-27）

**让工程师用自然语言委托 AI 通过 MCP 完成 LS-DYNA 前后处理，并能复核每个结论。** 4.13 主验证。其他安装按 [D3](../tasks.yaml) 定向回归。重复同一操作的版本数不计入用户任务完成数。

| 工程师的问题 | 可交付结果 | 下一项验收 |
|---|---|---|
| 用中英文提问，如何确认可用操作和输入？ | [工程请求示例](../examples/workflows/engineering_request.md)从 full 和 compact 查询五种方案，显式选择后核对作业及产物 | [外置脚本参考与指南](decisions/evidence/i05-official-references/report.md)已验证 full 和 compact 的查找与默认隐藏，仍需独立评测。A08 按独立的 L2 证据扩充可复用配方。方案和查询测试不计入配方数量 |
| 如何让 AI 按部件和位置拾取实体，再运行宏？ | [宏拾取示例](decisions/evidence/a05-macro-picks/report.md)先查唯一用户 ID。[指定状态宏预览与回放](decisions/evidence/a05-state-preview/report.md)核对两个坐标空间中的同一节点，按已审阅摘要回放并读回参考模型选择。[自带 .mac 文件](decisions/evidence/a05-user-macro/report.md)通过 full 或 compact 选块、绑定参数并读回选择和导出模型。[节点坐标历程](decisions/evidence/a05-macro-history/report.md)可对照提交的用户 ID、坐标轴、时间序列和原生 CSV | [公开宏回放对照](decisions/evidence/a05-public-replay/report.md)发现乱序用户编号漏选。四版可通过[可逆排序副本](decisions/evidence/a05-ordered-history/report.md)回放已核对的坐标历程。[旋转宏](decisions/evidence/a05-rotation/report.md)已核对四个姿态，4.11 整图差异保留。继续核对原生 Macro/Exec、会话和教程宏。A08/A10 验证从用户问题找到可执行配方、命令和字段依据 |
| 碰撞结束时哪个存活单元的三轴度最高？ | [末态峰值与部件对照](decisions/evidence/a10-engineering-workflows/report.md)支持按已确认的用户 Part ID 限定范围，再导出该单元的等效应力时程 | 用相同状态、层和单位对照场量与云图。多存储点算例单独验证层对应关系 |
| 接触力何时达到峰值，各方向的冲量多大？ | [接触力与截面力示例](decisions/evidence/q06-force-history/report.md)按实体和接触侧核对原始样点，输出交互曲线、峰值与冲量 | 真实四分片 binout 已核对接触 2 两侧各 1,000 行。下一步寻找同工况、同时间网格的单机结果做对照。保持截面参考系和力单位可追溯 |
| 如何用一段建模记录生成不同尺寸的网格？ | [圆柱建模记录](decisions/evidence/a07-cylinder/report.md)支持更改半径、长度和网格分段，再核对尺寸、拓扑和朝向 | 从批处理记录扩展到手工录制，保留未识别的命令供复核 |
| 如何给同一个模型设置一批不同的输出间隔？ | [九组输入](decisions/evidence/a09-output-interval/report.md)可按 CSV 生成、续跑，再[逐组重开和导出](decisions/evidence/a09-output-interval/native-readback.md)核对字段与网格 | [薄壁管初速度](decisions/evidence/a09-tube-speed/report.md)已按两张参数表核对含 INCLUDE 的模型。[壳厚与材料密度](decisions/evidence/a09-shell-design/report.md)支持五个字段联动修改、暂停和续跑。[二维参数矩阵](decisions/evidence/a09-shell-matrix/report.md)支持主机并发和名义面密度筛选。[控制与输出卡批量扫描](decisions/evidence/a09-model-recipes/report.md)可在同一张表中混用七种配方。继续验证更多材料和截面 |
| 怎样从一个壳单元选中平滑相连的区域？ | [按特征角选择](decisions/evidence/g03-feature-angle/README.md)沿真实共享边扩展，按部件限定范围，逐批回查节点和单元 | 扩展至变形态并核对显隐和下游操作 |
| 修改装配中的一张卡，会影响哪些零件？ | P01/P09 定位模型、引用和冲突，[接触部件检查](decisions/evidence/p01-contact/report.md)可单独核对梁的材料、截面和集合，P02 按字段编辑，P11 验证副本的几何、引用和 Part 归属 | [共享子件影响范围](decisions/evidence/p11-shared-include/report.md)可查登记主文件和完整引用路径，四版逐根重开。[043、072 改参实测](decisions/evidence/p11-physical/report.md)已核对单元厚度、截面和材料号，待复核材料常数、载荷和接触。保留同类部件重号的拒绝路径 |

### 持续开发与验收

长期目标是让同一项工程问题从发现操作、确认参数和模型，到执行、复查和交付都能重复完成。按里程碑先补 M1 的执行与检索，M2 以真实数据检验场量，M3 再把选择和编辑接回模型。以 tasks.yaml 的 v0.5 用户任务中 done 的数量计算验收比例。基础设施、配方数量、运行次数分别记录，避免按同一用例跑过几个版本来估算工程完成度。

| 方向 | 目前可复查 | 下一批如何验收 |
|---|---|---|
| A05 原生宏 | [六个输入的单块回放](decisions/evidence/a05-replay/report.md)覆盖选节点、壳和部件，主机选块，原生解释参数。[MATSUM 双曲线](decisions/evidence/a05-macro-matsum/report.md)按文件中的编号核对宏回放结果。[4a 交叉图](decisions/evidence/a05-cross-plot/report.md)已在替代输入上复读两轴 | 收集原件、许可和配套输入齐全的五个教程宏。[点焊模型的双宏换序](decisions/evidence/a05-macro-order/report.md)已在 4.10 至 4.13 及[4.14](decisions/evidence/a05-macro-order/report-414.md)核对默认值、覆盖参数、目标 ID 和额外文件，按名称选块由主机完成。仍需在独立会话复核原生按名执行。保持三种执行路径分别计数 |
| A08 配方与 A10 检索 | [节点量测](decisions/evidence/a08-measurements/report.md)和[部件与集合查询](decisions/evidence/a08-part-sets/report.md)可从 full、compact 发起。含[部件连接与距离](decisions/evidence/a08-interfaces/report.md)、[有序节点几何量](decisions/evidence/a08-geometry/report.md)、[跨状态量测](decisions/evidence/a08-motion/report.md)和[壳网格质量检查](decisions/evidence/a08-shell-quality/report.md)共 30 个配方有各自的 L2。[壳部件联检](decisions/evidence/a08-roof-quality/report.md)合并四份量测，曲顶壳 8×8 网格五版结果相同。三个部件查询已在四版[复验无效部件号与退出码](decisions/evidence/a08-part-guards/report.md) | [核对旧 JSON 的实际参数](decisions/evidence/a08-legacy-recipe-check/report.md)与[枚举安装资产](decisions/evidence/a08-installation-audit/report.md)。[基础配方四版复核](decisions/evidence/a08-base-recheck/report.md)已修复节点导出，并在批处理前拒绝有失败记录的启动方式。[圆棒拉伸模板](decisions/evidence/a08-installed-tensile/report.md)核对 240 组输入，4.13 和 4.14 各复验两组。安装候选未计入 30 个 L2。[迁移旧手册的宽度模板](decisions/evidence/a08-legacy-box/report.md)已在四版生成并核对 mesh.k。[两项历史生成器](decisions/evidence/a08-legacy-generators/report.md)已在新旧入口对照源码与冻结依赖。[带依赖的旧模板](decisions/evidence/a08-bundle-live/report.md)已核对四版共 32 次原生执行。[Taylor 冲击](decisions/evidence/a08-taylor/report.md)可从本机 4.13 安装模板按速度生成，四版均已重开。继续补真实会话回放和模型参数化 |
| Q02 / Q03 / Q04 | [实体等效应力与删除掩码](decisions/evidence/q02-solid-fringe/report.md)和[分层壳、六应力分量及节点量](decisions/evidence/q02-shell-fringe/report.md)逐用户 ID 对照。两组壳结果另核对单元中心色阶和错位反例。用[六分量逐点匹配](decisions/evidence/q03-tensor-sampling/report.md)复核原生选择器，拒绝多解或无解。[蜂窝压溃相邻状态](decisions/evidence/q03-shell-state-pair/report.md)逐部件核对六分量与等效应力，保留存活的零应力壳。[八个工程量](decisions/evidence/q04-native-metrics/report.md)按用户编号对照原生张量并核对删除标记 | [壳厚度变化](decisions/evidence/q02-shell-thickness/report.md)已核对指定部件。[三种显示平均和模型标题](decisions/evidence/q02-fringe-display/report.md)已有四版对照。[统一场量出图客户端](decisions/evidence/q02-field-entry/report.md)已联查实测层号与默认 MinMax。[MCP 出图示例](decisions/evidence/q02-render-fringe/guide.md)支持实体与壳场量、默认 MinMax 和原生图例复核。[四版实测](decisions/evidence/q02-render-fringe/report.md)覆盖 35 张通过图和 4 次错层拒绝。[节点量和壳厚度](decisions/evidence/q02-part-fields/report.md)四版通过 27 次请求，保留 14 次拒绝。[壳层判定与等效应力图](decisions/evidence/q02-shell-layer/report.md)可先用六分量确定本次层号，再复算图中场量。`render_fringe` 还能[按六分量自动确定存储点](decisions/evidence/q02-auto-point/report.md)，四版共 20 张验证图、4 次多解拒绝。[4.14 独立桌面](decisions/evidence/q02-window-fringe/report.md)通过两种入口的 18 张图及 2 次多解拒绝。继续补遮挡场景。核对每个请求的存储点、单位、状态、有效性、图上刻度和极值，保留无法建立对应的案例 |

每批保留可公开的来源、输入摘要、预期值、逐版观测和至少一个可重复的错误对照。确认失败也能被发现后再扩展新变量。安装包、原始结果、PNG、原生日志和个人路径保留在本机。会话测试优先使用独立桌面和临时配置，仅关闭本次自建的进程。

### 多文件装配的回归范围

现阶段验证磁盘模型的 `save_model`。把装配另存到新目录，再用 LS-PrePost 重开，核对实例位置和 Part 归属。引用缺失、编号冲突或任一项比对失败时保留原件并报告原因。[中文主文件名读回](decisions/evidence/p11-cp936/report.md)在四版上按原名打开装配副本，限定 Windows 代码页 936 和已核实的命令文件格式。[026 装配归属复核](decisions/evidence/p11-assembly-026/report.md)按单元类型和用户编号区分重号，通过原生节点和整模指纹核对从源卡重组的实例。通用保存工具、编辑、求解和 GUI 会话各自验收。

以[双实例壳板](../examples/native/include_transform/main.k)为最小可复现案例。把同一块板平移一次、旋转一次，保存后仍应只有一份共享子文件，得到 8 个节点、2 个壳单元，分别归属 Part 301 和 601。[验证方法和本机结果](decisions/evidence/i04-transform-batch/report.md)列出手算坐标、错误对照及适用版本。

基线为 [main 4a859a4](https://github.com/lwz20210407/LS-PrePost-MCP/commit/4a859a411abeab0dbe10cf2b79f3e86f236cad75)。v0.5 共 33 项用户任务，6 项已验收（A01–A04、Q04、Q08），27 项部分实现。基础设施单列。各任务规模差异很大，任务数不能用来估算剩余工时。

### 为什么先处理 INCLUDE

在 126 个登记案例中，[扩展的 100 例](decisions/evidence/i04-variant-review02/r02-413-headless-report.md)有 48 例通过、13 例失败、39 例缺文件或不可读。记录跨多个提交，最近一次只重跑了 15 例。先保留旧结果，再建立同一提交下可重复比较的基线。

| 13 个失败的分布 | 已有证据 | 下一步 |
|---|---|---|
| 9 个仅含 `*INCLUDE_TRANSFORM` 的变体案例 | [恢复子集](decisions/evidence/i04-transform-batch/recovered-cases.json)中，4.13 的 006、026、050、074 通过，066 的 ALE 引用仍待核对 | 先保留 066 的失败边界，再按原始文件摘要补齐其余 4 例，逐例评估内存和超时 |
| 1 个仅含 `*INCLUDE_AUTO_OFFSET`，1 个两者并用 | 046 和 038 直接读入成功，编号偏移与变换的组合仍待核对 | 单独验证 046，再处理 038，逐个比对用户 ID、坐标与 Part 归属 |
| 1 个参数问题 | 010 的源文件已使用未声明的 stim，另存后重新解析仍有警告 | 保留输入诊断，取得真实参数定义后再核对作用域及重开结果 |
| 1 个结果文件问题 | [extra-result-03](decisions/evidence/i04-reader-validation/report.md) 的读取器把结束标记当作状态时间 | 保持拒绝异常数据，复现读取边界，交叉核对完整时间轴。禁止删掉异常帧来通过验收 |

### 本轮验收及下一步

| 用户操作 | 通过条件 | 当前结果 |
|---|---|---|
| 验收外部案例前核对文件 | 主文件、每个可达子文件与清单逐一核对。等长改写、漏登记、大小错误及预检后改动都在启动前拒绝 | I04 的[验收](../tests/test_public_corpus_native.py)和[诊断](../tools/diagnose_public_corpus.py)共用[清单校验](../tools/public_corpus_manifest.py)。原先验收漏掉的直连、嵌套子文件已有[回归测试](../tests/test_public_corpus_manifest.py) |
| 读取并另存双实例模型 | 原件不动，另存目录中的字节、引用顺序和共享关系不变。原生重开实际副本，逐项核对用户节点 ID、坐标、单元连接与 Part 归属 | 4.10.11、4.11、4.12、4.13 上均验证了自有壳板。相同计数下的坐标或连接变化均拒绝 |
| 判断能否交给更多模型使用 | 保留普通 INCLUDE 对照。自有例、外部案例、离线测试分别记账。历史原生记录需和当前源码相符 | [登记子集](decisions/evidence/i04-transform-batch/report.md)覆盖 22 例，另有 9 个螺栓算例通过 4.13 的保存检查。066 和 010 未通过。保持 partial |

**预检已能定位源文件问题。** [本轮报告](decisions/evidence/i04-public-matrix/report.md)列出 066 的网格引用和 010 的未定义参数及依赖行。两份诊断对照无误报，原件严格验收仍失败。普通 INCLUDE、双实例、026、006 已回归。新增流固耦合模型暴露结构与流体共用编号的限制，后续按类型核对身份。大模型的梁单元与自动偏移仍需专门验证。

**合并前需恢复当前代码的验证记录。** 将受影响的离线检查、无图形批处理、4.10 对照及可见会话分组复验。保留旧记录并标明实际执行版本。只有同一提交完整复跑后才更新整批通过数。先保留 AUTO_OFFSET、组合偏移、参数化文件名的拒绝行为。当前迭代不新增 MCP 工具。

### 后续迭代

| 阶段 | 优先交付的用户流程 | 验收重点 |
|---|---|---|
| M1 基础能力 | I01/I03/I04 保证批处理失败可定位、会话不误重放。A05 区分原生宏与 cfile 展开。I05/A10 已[复验英文自然句与历史题](decisions/evidence/a10-english-prose-refresh/report.md)，继续复核外置 API、指南检索的独立命中率 | 4.13 主验证、4.12 补充、4.11 无图形和 4.10 子集分列。五个真实宏验证批处理和会话。调优前冻结独立题集，报告 Top-3 命中和出处。A08 已有 30 个配方含各自 L2，见[配方复核](decisions/evidence/a08-base-recheck/report.md) |
| M2 后处理 | Q01 确认结果身份和时间，Q03 [分批核对 10,200 个壳的张量](decisions/evidence/q03-wide-shell/report.md)，再以同一状态、层和单位核对 Q02 云图。Q05–Q07、Q12 串起力、位移与能量。[两库能量核对](decisions/evidence/q06-energy-pair/report.md)逐时刻比较 GLSTAT 与 MATSUM 的打印精度区间。[位移与截面力](decisions/evidence/q06-section-relation/report.md)可检查同一算例的输出时间差异并显式选择插值，[G04 配对单元识别](decisions/evidence/g04-paired-identify/report.md)核对几何与场量，[蜂窝压溃区峰值](decisions/evidence/g04-shell-hotspot/report.md)区分初始与变形坐标。G01、Q09 核对视图和动画 | 数值与原生读回对照，缺失量保留未知。I09 的八个参考解仅供判分，需另做真实 Agent 评测 |
| M3 前处理 | [参考与变形选区对照](decisions/evidence/g03-selector-states/report.md)可传入 Q05。[P01 模型清单和部件定位](decisions/evidence/p01-scale/report.md)、P09 只读检查 → P02 按字段编辑 → P11 另存重开。再覆盖材料、集合、载荷、接触、[大网格节点合并与重编号](decisions/evidence/p08-large/report.md)、控制卡和运动副 | 未改文件逐字节保持，错误引用可定位，验证真实重开后的实体与物理归属。P06 [局部接触几何](decisions/evidence/p06-contact-window/report.md)已在公开模型上验证八个位置，须继续核对原生 Contact Check |
| M4 自动化与发布 | A07 [测距记录转配方](decisions/evidence/a07-recording/report.md)与[截面力录制及参数回放](decisions/evidence/a07-recorded-history/report.md)已覆盖原始命令保留、两轴对照与双截面输出异常，A09 [50 组串行参数和续跑](decisions/evidence/a09-recipe-sweep/report.md)。A08 发布前保持至少 30 个配方各有原生用例，补齐旧模板迁移 | 批量执行补原生并发与模型改参，保持失败隔离、续跑和逐组可追踪。I09 已有四道[自动化题及判分反例](../tests/test_l3_auto.py)，待按原标准做 20 题双 Agent 评测 |

每批只针对一个可复现问题，记录旧版本失败、新版本结果和受影响的原生证据。PR 最新提交须通过五项 CI，改为 `done` 前须按项目约定独立审阅。常规 GUI 测试无需另行预约。确需可见窗口时先通知用户。远程断开测试仍由用户安排。v0.6 的新工具、R11 专项和自动派发均不列入首批。

## 里程碑退出标准

### M0 止血与准备

任务：准备阶段，不交付用户功能

基础设施：I06, I10, I11

退出标准：

- tasks.yaml 入库，校验脚本进 CI，docs/TASKS.md 由它生成
- docs 顶层不超过 12 份，其余 git mv 到 docs/archive/2026-10/；README 改为说明书结构
- KNOWN_ISSUES.md 收齐全部原生坑，每条注明来源文档
- uv run pytest 通过（不装可选依赖时相关测试 skip 而非 fail）；validate_model_references 合同 bug 修复并有回归测试
- E1-E5 实验与批处理通道矩阵有记录，会话传输决策写入 ADR；用户确认将剩余 13 个 UU 远程 runc/原生宏格转入 I04，不作为 M0 退出条件
- tests/corpus/manifest.yaml 建立，全部现有工具（138 服务 + 4 知识）的迁移映射表完成
- SKILL.md 改为"意图 → 工具"路由表（不超过 150 行），更新日志式内容移入 CHANGELOG
- M0 不新增任何 MCP 工具或功能

### M1 底座

任务：A01, A02, A03, A04, A05, A08, A10

基础设施：I01, I02, I03, I04, I05, I08

退出标准：

- 现有手动原生验收（tools/run_*）全部迁入 pytest -m native 并在新引擎上通过
- 五个通道统一到 run_script，batch/session 两种上下文都有 L2 用例
- 至少 5 个示范配方；search_docs 可查命令 / API / 关键字字段
- import-linter 生效，src 中不再有函数内 from .service import

### M2 后处理任务包

任务：Q01, Q02, Q03, Q04, Q05, Q06, Q07, Q08, Q09, Q12, G01, G04

基础设施：I09

退出标准：

- 本里程碑任务全部 done
- L3 后处理 8 题至少 7 题成功

### M3 前处理任务包

任务：P01, P02, P03, P04, P05, P06, P08, P09, P10, P11, P12, G03

基础设施：I07

退出标准：

- 本里程碑任务全部 done
- L3 前处理 8 题至少 6 题成功

### M4 自动化与发布

任务：A07, A09

基础设施：I09

退出标准：

- v0.5 全部任务 done
- L3 20 题至少 16 题成功
- 干净环境按 README / INSTALL 步骤可装好并跑通示例
- Skill 完整重写：路由表 + 每类任务 SOP（必填参数、工具、验证方法、何时拒答）
