# 开发与集成看板

2026-10-18 用户确认恢复开发，由 Codex 独立负责实现、测试、审阅和 PR 集成。旧四方分工及持续 AO 派发暂停执行，是否恢复由用户决定；不自动重启其他 AI 或定时任务。任务范围、验收、版本及完成状态仍只取自 [tasks.yaml](../tasks.yaml)。

## 当前工作（2026-12-26）

仓库已按用户要求重新公开。当前版本 v0.4，v0.5 验收标准不变。本轮按[验收条件](ROADMAP.md)验证多文件装配另存。当前变更留在本地，历史原生记录未改写。

| 项目 | 已核对的状态 | 后续处理 |
|---|---|---|
| I01 / [#151](https://github.com/lwz20210407/LS-PrePost-MCP/pull/151) | 已合入 main `4a859a4`，[五项 CI 通过](https://github.com/lwz20210407/LS-PrePost-MCP/actions/runs/44885786619) | 保留存活进程阻止恢复的策略。忙段观测和会话验证仍待安排 |
| P02 / [#135](https://github.com/lwz20210407/LS-PrePost-MCP/pull/135) | 按用户决定关闭，未合并。保留分支 `codex/P02-expression-format-review02` 的 `250dca4` | 本机无 R11，此专项停止。若将来重新评估，先核对自引用、超宽固定列、带逗号表达式的位置写入和名称宽度，再补求解器与受影响的原生证据。P02 仍为 partial |
| I04 / I11 | 验收和诊断已共用完整输入清单比对。恢复的 30 例、99 文件单独建表。006 与 026 均通过四版复验 | 066 保留 ALE 引用警告，010 拒绝未求值参数。见[复验记录](decisions/evidence/i04-transform-batch/report.md) |
| Q06 / Q07 | [NODOUT](decisions/evidence/q06-profile-refresh/nodout-rotation/report.md) 与 [RBDOUT](decisions/evidence/q06-profile-refresh/rbdout-csv/report.md) 主机复验完成。[SPCFORC](decisions/evidence/q06-profile-refresh/spcforc-native/report.md) 34 次原生进程及[滤波](decisions/evidence/q07-include-compatibility-refresh/report.md) 40 组对照完成 | 仅覆盖已登记分量、实际版本与容差，保留历史结果 |
| I01 / I03 / P11 | 4.10.11 到 4.13 的双实例壳板均可从 MCP 另存并原生重开，详见[本地测试报告](decisions/evidence/i04-transform-batch/report.md)。4.13 [窗口故障恢复](decisions/evidence/i01-recovery-profile-refresh/report.md)复验通过 | 保留 Apply 忙碌期间的恢复限制，未改变任务完成状态 |
| P04 / P05 / P08 / P10 / P12 | 按实际源码重新核对[节点集](decisions/evidence/include-transform-source-refresh/p04-membership/report.md)、[边界条件](decisions/evidence/include-transform-source-refresh/p05-boundary/report.md)、[网格](decisions/evidence/include-transform-source-refresh/p08-mesh/report.md)、[控制卡](decisions/evidence/include-transform-source-refresh/p10-control-410/report.md)和[关节](decisions/evidence/include-transform-source-refresh/p12-joint/report.md) | 4.10.11 的有限导出格式单独校准，保留首次失败和未知版本拒绝条件 |

### 当前合并条件

Windows Python 3.11 首轮 6,637 通过、466 跳过、16 失败。16 项均涉及旧证据与当前源码的绑定。保留旧记录，按实际运行环境重新采集后，[原 16 个名称](decisions/evidence/i04-transform-batch/local-regression.json)全部通过。I01 同时检查历史与新记录，展开为 17 个测试。I09 的 8 项参考场景已[独立复验](decisions/evidence/i09-include-compatibility-refresh/report.md)。

本地复验基于 `abcd445` 加尚未提交的证据及测试更新。按测试文件是否包含 evidence 分两组执行，逐一对照独立收集的 7,150 个测试名称，无重复或遗漏。6,682 通过，468 跳过，0 失败。4 条警告涉及本机模板源未设置和 JUnit 格式。单独启用的原生验收、外部样本与默认套件分别记账，跳过项不计为通过。合并前仍需目标提交的五项 CI。

### 改动前的环境基线

在干净的 `4a859a4` 上串行运行自有 4 节点、1 壳单元样例。项目用例来自 [I01 原生读取](../tests/test_keyword_native_snapshot_native.py) 和 [P11 保存重开](../tests/test_save_model_native.py)。下表记录修改前的环境，现行版本范围见 [D3](COMPATIBILITY.md)。

| 版本 | 本次结果 | 建议用途 |
|---|---|---|
| 4.13 | SCL 通过。默认内嵌 Python 加载 `_ctypes` 失败，进程退出码仍为 0。临时配置副本改用独立 Python 3.10 后，读取、普通 INCLUDE 另存、编辑后重开及错误计数拒绝均通过 | 主验证。启动前做一次真实读回，确认 Python 响应文件存在且计数正确 |
| 4.12 | 原配置下，SCL、内嵌 Python 读取及上述三个保存用例均通过 | 本机补充回归，结果单列 |
| 4.11 | 独立 cfile + 无图形模式读入模型，SCL 和内嵌 Python 均报告 4 个节点，Python 报告 1 个单元。未经过 MCP 路由 | 按用户决定已纳入 D3。后续 MCP 验证见上方测试报告 |
| 4.8 | SCL 使用搜索路径读取，报告 4 个节点 | 仅记录本次 SCL 结果，Python 路径仍待验证 |

4.13 和 4.12 的两个成功保存用例都从实际保存树重开，读回 4 节点、1 单元和 Part 1。故意将预期节点数设为 5 的对照在保存前被拒绝。四个版本配置目录中抽查的 38 个文件在运行前后摘要一致。原生输出、临时配置和本机路径留在仓库外。外部 100 例、GUI 和远程断开测试均未在本次复跑。

修改前的 Python 3.11 默认测试共 6,563 通过、459 跳过、2 条警告。Python 3.12 仅跑了 80 个任务目录、公共语料和 INCLUDE 相关用例，完整依赖 78 通过、2 跳过，最小依赖 77 通过、3 跳过。以上数字不计入原生验收。

## 2026-11-21 交接记录

截至 2026-11-21，用户要求恢复处理现有 PR 和 Issues。GitHub 核实开放 Issues 为零，优先处理 #151 恢复策略与 #135 表达式分支；Codex 内部 Agent 分工，根代理统一证据、文档、CI 和集成，原生程序串行。仓库已私有，正式五项 CI 门禁保留；外部 AO/四方协作与定时任务仍暂停。

| 跟踪任务 | 当时状态与交付 |
|---|---|
| I01 / #151 | 改为存活原进程的 host-preparation failure 一律 blocked，保留请求/检查点，不依据 WM_NULL 放行。实际 clean70aa相关78通过/1跳，4.13自有GUI真实Apply返回后故障→blocked→显式关闭→新会话重开一致，两进程退出/配置守卫通过；忙段未观测，自动存活恢复仍gap。I09八参考题按新源真实刷新；I01仍partial/L1，[报告](decisions/evidence/i01-recovery-fail-closed-review03/report.md) |
| P02 / #135 | 已merge最新主线并修带$后缀表达式的编辑丢字节：未验证语法在写入前拒绝，原字节保留；clean250d相关206通过。R11固定/自由格式求解器证据与受影响原生来源仍待补，Draft保留，不把LSPP读回或旧横幅超时当R11通过 |
| Q06 NODOUT 转动 | 已接9原始转动量，printed ID与T/R配对、原多词标签/未知单位基底语义保持。actual clean26dc六源54Service、231147值exact/22500非零；旧7ea九真红、新绿，独立oracle隐式指数回归已修。默认74host/SPC34CPP/RBD55host/I09八题均真复验，34CPP不是NODOUT原生认证；仍partial/L1，[报告](decisions/evidence/q06-ascii-nodout-rotation/report.md)。本模块正式CI/集成/清理后停止 |
| Q06 RBDOUT CSV | #184精确e9cffe5五项正式CI全绿已合main371a405，main push亦通过。显式CSV读取27存储列，打印编号/单位/基底未知，非Native ASCII；资源预算与可恢复身份范围已补。actual de184真实54成功Service+1预期失败/6804值exact，旧记录不重绑；仍partial/L1，[报告](decisions/evidence/q06-lspp-rbdout-csv/report.md) |
| G03 / P09 | #178精确703五项正式CI全绿，merge main5ec22b6。actual clean2911修合法Tri3三点质心与普通BEAM基础端点质量；集成110项、SDK缺席11过45跳、旧壳/实体完整报告两组字节等价。两版八MeshOp32job和默认31job按当前源真实刷新，新context保actual2911，旧8ffc及其它历史原值保留；A10 12产品/27输入不变无新索引/98题；仍partial，详见[G03/P09报告](decisions/evidence/g03-p09-regressions/report.md) |
| G04 keyword Tri3 | 已修合法第四槽0/空白导致单元与Part识别失败；四槽规范化padding有显式元数据，原卡片/Include字节保持，真实缺节点仍拒。clean65db相关46通过/1跳，旧2911选27项8失败19通过；新主机证据独立归档，旧原生不重绑。#179精确f2e65五项CI通过，已merge main5fb08；仍partial，详见[G04报告](decisions/evidence/g04-keyword-triangles/report.md) |
| P10 / A10 | #176最终ba03五CI全绿merge main ebb2817，main push亦成功；8ffc选择范围共享源变更后相关默认源验证实际刷新，A10 12产品/27输入不变不重建索引或冒领98新查询；仍partial |
| P06 身份 | #174精确d8d五项CI通过已合main06b8；旧51c5真实28红、overlay3红、bcfa UserDict2红与clean85的87项/内部4控制原值保留。几何接线后actual cleanb757原执行集87项与35关键来源真刷新，新context不重绑旧记录；P06仍partial/L1 |
| P06 几何 / 依赖来源 | #175五项CI通过已合main21978，check_model只读contact_geometry opt-in已接，预算/覆盖缺口不充零，native_verified=false；actual cleanb757独立geometry host90/39来源、P03原60/显式24、身份87/35及offline wheel785079B/221成员/9旧refs与原Elastic pin通过，各host角色重叠不累计。P05两版6job、P12两版18job按当前43来源真刷新，typed/物理/原生Contact Check不升级；五份新context/报告独立于原40/41，待精确PR头正式CI |
| Q01 / Q05 | #129 已退回 partial；#130 已修 Part 标题/PID 口径；#136 已修删除标记并补非零节点的 4.13/4.10 对照。广泛结果覆盖与独立审阅仍待补 |
| I01 / P02 / P11 / I02 | #131–#134 已修访问点守卫、搜索路径另存、必需检查失败的总状态、真实另存树原生重开；保留首轮失败及旧证据 |
| A10 / I05 | #137 已限制去重概念数；#139 已在精确头五项 CI 通过后自审合入查询端拆词和证据复跑。真实 API 来源与检索质量仍有缺口 |
| Q03 / Q04 | #138 已在精确头五项 CI 通过后自审合入，修显式壳存储点、计数/坐标/容差，4.13/4.10 各八项对照已登记；Q03 保持 partial |
| P02 表达式 | #135 Draft 保留。R11 在控制算例上同样启动超时；用户要求先做其他项，求解器侧证据待验，不重试阻塞开发 |
| I04 | #147 已修合法变体分类并完成15例定点复跑：3例修复通过、11个合法变体读入成功但产品往返失败、010参数仍失败；台账48/13/39混合历史与新运行，不代表全批新头通过 |
| Q05 / Q07 历史 | #149/#150/#153 已合入；SAE 原生兼容 profile 已登记，默认 J211 不改。Q05/Q07仍partial |
| Q07 本轮 | #154 已合入9c3c614，PR/main五项CI全绿；4.13/4.10各20原生通过，默认14组数值逐位保持。任务仍partial |
| I05 / A10 | #155零命中诊断已五项CI全绿合入；#159四冻结题集公开复跑14/20、22/30、15/24、13/24，根逐条重查引用/分数一致；补产品漂移与通用词形门禁，缺API来源与独立留出仍partial，#159精确头五项CI全绿已合入 |
| Q05 | #156时程及#161限定4.13/default的beam轴力native_check均五项CI全绿合入；正式两样本26条力/时间差0、身份守卫通过；版本策略归统一能力表，仍partial |
| Q06 中央策略来源刷新 | #183旧a6头正式CI因业务模块硬编码版本的架构门禁失败；7733将专用SPCFORC能力准入归中央versions策略，未加AST豁免。actual clean7733/718文件快照真实串行97CPP（默认31+mesh32+具名28+公共6）、P10 host108及I09八题均完成，旧ff515/2911/44bf记录原字节保留且不混计。首mesh输出守卫失败为0CPP，失败原值保留；有限范围与partial不升级。[来源刷新](decisions/evidence/spc-policy-source-refresh/report.md)、[I09新来源](decisions/evidence/i09-spc-policy-refresh/report.md) |
| I09 后处理评测 | 新增8题真实单MCP离线参考（Q03两题/Q06两题/Q07三题/Q12一题）与全CSV/NPZ/summary/身份/单位判分；修run.error和required-check归一化未消费的假成功，两个干净旧源回归均真红。#182精确739五CI全绿merge main2baf；初始575及合并Native改动后44bf各真实8/8，205Python+8YAML+10fixture来源守卫。旧源原值保留，非自主AI或完整L3验收，状态partial/L1。[报告](decisions/evidence/i09-postprocessing/report.md) |
| Q06 SPCFORC 具名原生核对 | actual ff515六原始分量显式native_check，4.13/4.10自有28CPP及真实文件代表6CPP均通过；错码/错UID真实Native成功后父拒绝、缺moment不补零且不启动Native。默认74host兼容复验通过，历史/当前与舍入容差分列，Q06仍partial。[报告](decisions/evidence/q06-spc-native-check/report.md) |
| Q06 SPCFORC / 旧读取兼容 | actual clean d86新增local节点force/moment六具名读取，9导出270192值exact，3missing moment失败不补0；新旧来源74host作业角色分列且无Native，旧SLEOUT/NODOUT原scope真正刷新。当前证据统一经q06-current封存LF指针并严格比当前产品Git/LF，旧0c9/cdc保原值；L1/partial、真实moment非0及原生仍gap，#181精确970五CI已绿并于11-12 merge maina263，详见[SPCFORC报告](decisions/evidence/q06-ascii-spcforc/report.md) |
| Q06 SLEOUT / NODOUT来源 | actual clean0c9新增SLEOUT三原始能量列，两源6曲线14490值exact；数字孤行先真实red再修。包装层变更后NODOUT六源54曲线231147值及两拒绝负例已实跑；原host审计过严的failed proof保留，独立同批后验复核通过、无重跑。源码/输入守卫及所有旧对象保持，L1/partial/noNative；#180精确61f72五CI通过merge main6b3d70，详见[SLEOUT报告](decisions/evidence/q06-ascii-sleout/report.md)与[NODOUT来源报告](decisions/evidence/q06-sleout-source-refresh/nodout/report.md) |
| Q06 | #160与#163已在各精确头五CI全绿后合入，#163进入49cd217；NODOUT九平动列6公共231147值、raw/unknown life与来源门禁已有，未原生仍L1；eroded_he有限审计不足以命名映射，保留gap |
| I01 结果族 | #162已在6212430精确头五项CI全绿后合入d946f1e；raw路径分类及P11来源过期已修，a20两版P11/beam/标题真重跑，原门禁保留；仍partial |
| P04 | #168已合；#175 CI指出旧operations来源过期后actual clean342b显式13来源、单4.13一个headless job真复验，四owned节点/三sets membership成立、ADD order false；PROGRAM/SOURCE/动作未改。新context独立选择，旧1289/01a/950/d139及b757五context不改；controller/child OS创建未观测、host时间不冒充OS时间，private input与global passive分开，仍partial |
| P12 | #165已合；#171 actual3da/9b3显式41含loads的两版六case/18job真复验后切active；1289原40后验补档及旧be0等对象原值保留；strict R1/格式分列，typed Joint识别与运动学仍未证，partial |
| P05 | #171 无损身份/原子性/Include上下文恢复已修；actual3da/9b3九类单文件在两版各3job通过，strict59、37文档写出规则与6受限观察分列，剩差0；原8e failed3与analysis-only保留。P05六+P12十八共24实际job私有配置输入/源/目录守卫及内部逐账复核通过，typed/物理/R11未证，partial；待精确五CI |
| P02 / I07 / P11 | #166已合；#169 named setter修复源码eeff，actual1289/611d unified65已完成：P11双版46+P12双版18+P04单1，批准只读private input保持、globals仅passive，旧身份不改绑。标题eeff15/3同八源不重跑；已按精确5d/正式42022286623五SUCCESS合main9301，未升级done |
| P03 / A10 | #170精确ab252/run42015075528五SUCCESS已合main15ac：六MAT/两EOS+JC/EOS/solid/Part一次事务已接model: keyword/L1 candidate，发现/索引内容版本pin关闭首轮漂移P1；clean02b专属60项、内部有限peer/wheel实际提取与stdio控制通过。唯一公开索引原98题真实重放，root同库逐条核对一致；相关260/2skip、七checks过，另修portable来源门禁后20项过，PR/main来源按实际记录保留；原生PartData/物理验收仍gap，保持partial，不派AO；169后台deck变更后actual1ba原60 host/stdio与新offline wheel778549B真刷新，旧02b/98结果留存，不重复已回收全索引 |
| I08 / P03来源 | #172补客户端迁移元数据，142兼容名/21现行名、默认full163/compact3及签名路由保持；合main9301后的clean7fb原60 host/stdio、新wheel778992B及迁移相关31真通过。原21显式来源及proof不改，registry数据从同次实际完整before/after归档，22口径经root核对；旧02b/1ba/98对象留存，无新索引或native。待相关门禁及精确五CI，不改完成等级 |
| I06 | #167独立历史hash口径P2已在精确689f764/正式41981372125五SUCCESS后合入main dba51d；旧raw SHA/原run/active指针不改，另记GitLF身份。P04新来源门禁与受限证据在本分支收尾，不夹无关P2 |

Q01/Q05 及其他任务今后改为 done 前，须按用户安排完成独立审阅和原生证据抽查。当前不派发 AO 任务。

## 2026-10-22 遗留 PR 处理结果

用户 2026-10-22 让 Claude 处理积压：小的修完合入，有 P0 的关闭。

| PR | 任务 | 结果 |
|---|---|---|
| #26 | I01 面板引擎 | Claude 修 P1（迟到 Apply 须宿主校验、I01 退回 L1），Codex 审阅后合入 |
| #84 | Q01 | Claude 修 P1（头字段走共享 lasso_backend、读取前约束同族文件和 binout 分片），Q01 保持 partial，合入 |
| #93 | A10 | Claude 修 P1（英文词干截断、显式 *KEYWORD 排序），留出集独立性未获证明，A10 保持 partial，合入 |
| #82 | Q04 | Claude 修三轮（1 起算 state、部件筛选、掩码筛行、公式与 Lode 约定、无删除数据时拒绝依赖删除状态的掩码），合入 |
| #57、#90、#98 | Q10/Q12、Q03、G04 | 有未解决 P0，关闭不合，分支保留；问题已登记到对应任务 gaps（#107） |
| #73、#101 | I06、Q12 | 已在 10-22 之前关闭 |

未修的审阅 P2 已登记到 Q01、Q04、A10、I01 的 gaps。#108（Codex，Q12）已在五项 CI 通过后合入 main；能量检查保留 partial，后续原生对照仍按任务缺口推进。

2026-10-22 用户补充确认：阶段汇报后直接继续下一项，不把单个 PR 合入当作停止点；当前接续 Q07 相对曲线和 Q01 已登记审阅缺口。

## 完成及集成要求

- 修 bug 先证明回归在未修版本失败；本地运行相关测试，CI 完成 Ubuntu/Windows × Python 3.11/3.12 与最小依赖检查。
- 逐条处理遗留 P0/P1；自审如实标为 Codex 自审，不冒充 Claude 或独立第三方审阅。
- 只用 merge 同步主干。CI 后主干出现重叠文件改动时，重新同步并验证。
- headless 原生串行执行，记录 revision、dirty 状态、输入及产物身份；GUI/UU 没有新窗口时保留待测。
- 公开仓库不提交受限语料、私有路径、安装手册、原生日志或凭据；复用共享环境，不建每任务环境。

P08 当前：selector-only范围缺陷已修并有干净旧源2红/新源2绿。actual8ffc两版本各8用例/32真实headless job完成 typed geometry + keyword references 核对，32全部源/配置/指定偏好/namespace守卫通过；>300000私有性能仍待，状态partial。共享操作模块的31默认Native兼容检查也已实际通过，不拿旧记录更新SHA；新current来源独立归档，旧帧原值保留。
