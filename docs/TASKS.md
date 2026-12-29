# 任务目录

由 `tools/gen_docs.py` 从 `tasks.yaml` 生成，请修改源数据。

## 前处理

### P01 模型检视

状态：partial；版本：v0.5；里程碑：M3；层：T1

打开这个 k 文件，告诉我有哪些部件、材料、截面、集合、单元类型和数量，以及 Include 结构

验收：

- corpus:include_contact 上返回部件/材料/截面/集合/单元类型计数，与 LSPP Keyword Manager 读回一致
- 返回 Include 树（文件、相对路径、层级），与源文件结构一致
- 只读：输入文件哈希不变
- 超过 30 万单元的模型在 60 s 内返回摘要（corpus:large_private，私有语料）

现有入口：`inspect_model`, `inspect_keyword_deck`, `list_parts`, `list_nodes`, `inspect_gui_mesh`, `model_info`

缺口：

- include_contact 的两种 MCP 配置均能直接列出接触部件，五类计数与 4.13 Keyword Manager 归档一致。规则集合只报告声明，未展开成员。指定私有大模型仍缺本轮可复核计时
- 公开阵列 301,392 个壳的两种模式清单查询均在 15 秒内，支持客户端按部件、材料、截面交集定位。指定私有语料此前 49 万单元 inspect 21.6 s 的记录不在仓库

### P02 关键字卡片读改增删（Include 保真）

状态：partial；版本：v0.5；里程碑：M3；层：T1

把 Part 3 的材料换成 MAT_024 并改屈服应力，保存，Include 文件结构不要动

验收：

- corpus:include_contact 上改一张卡的一个字段，保存后只有该卡所在文件变化，其余文件字节级不变
- 被改文件中未改动的卡逐字节不变（含注释、空行、字段宽度）
- 新增一张卡片插入到指定文件的指定位置，字段宽度符合关键字定义
- 删除一张卡后引用检查报告悬空引用，不静默删除被引用对象
- 含 *PARAMETER 的字段可读出表达式原文与求值结果
- 保存后 LSPP 原生重开，实体计数与编辑前预期一致

现有入口：`update_keyword_fields`, `update_keyword_table_row`, `compose_keyword_deck`, `edit_keywords`

缺口：

- edit_keywords 已覆盖改字段 / 插卡 / 删卡 / PARAMETER，Include 结构与未改字节保持（单元测试）
- Bolt A 的单字段修改、插入和删除已在五个版本上通过原生重开。还需独立复核模型输入、卡片字节、参数表达式和原生作业记录
- corpus:include_contact 的验收用例依赖语料，CI 中跳过
- 绝对 Include/搜索目录的外部依赖修改后保真另存会明确拒绝，避免写出未被主文件引用的修改副本；未改外部子树显式保留，相对路径与 main-dir 回退仍可另存，绝对依赖的可移植路径重写尚未提供
- 布局内部的 symlink/junction 目前明确拒绝另存，尚未实现链接物化/保真复制；写入失败可能在 job 内保留部分树或空目录，不能当作验证通过的产物

### P03 材料 / 截面 / Part 创建与关联

状态：partial；版本：v0.5；里程碑：M3；层：T1+T2

新建一个 MAT_015 Johnson-Cook 材料和实体截面，赋给 Part 5

验收：

- 常用材料族 MAT_001/003/015/020/024/098 及 EOS 至少各一个配方，字段名来自关键字定义
- Part 关联修改后引用检查通过，原生重开后 Part Data 读回一致
- 单位制由调用者声明；缺少单位时拒绝生成需要单位的默认值

现有入口：`create_elastic_material`, `update_elastic_material`, `move_elements_to_part`, `edit_keywords`

缺口：

- 使用 find_recipe 显式启用候选可取得六种材料、两种 EOS 和装配配方。已核对标准定宽带标题格式的 119 个参数及编号、标题。五版保存重开及导出限于连续编辑样例，候选仍为 L1，未覆盖全部参数组合、其他布局或物性校准
- 新 T2 配方保存重开后的原生 Part Data ID/字段/关联回读仍未做，通用 P11 不替代此项验收

### P04 集合创建

状态：partial；版本：v0.5；里程碑：M3；层：T1

把 z=0 平面上的节点做成节点集；把弹体外表面做成 Segment 集

验收：

- 节点 / 单元 / Part / Segment 集合可由 Selector（ID、Part、盒、球、平面、外表面）生成
- 集合成员与 Selector 独立计算结果逐 ID 一致
- Segment 法向与指定方向一致（随机抽 20 个 segment 核对）
- 保存重开后集合 ID、成员、顺序保持

现有入口：`create_gui_entity_set`, `create_gui_segment_set`, `create_node_set_by_box`, `inspect_gui_entity_sets`, `create_entities`

缺口：

- 节点 LIST/GENERATE/GENERATE_INCREMENT/ADD 已有创建、共享图查询/引用/联系消费者与离散定义比较 L1；其他集合族仍为既有列表范围，更多布局未完成
- Selector 适配不支持按特征角的外表面和变形构型；Increment 含洞/反向、参数化成员或范围、i10 紧凑创建尚未核实，明确拒绝
- 旧d139原raw与950域拒绝历史保留；01a在ce76构建的自有单文件四节点/三组LIST、GENERATE、ADD仅成员有限原生通过，ADD顺序不符；Include、非4.13/其他构建、完整保存重开ID与顺序、通用table关系仍未证，不作通用编号适配

### P05 边界条件与载荷

状态：partial；版本：v0.5；里程碑：M3；层：T1

底面固支，顶面加 10 MPa 压力，弹体初速度 800 m/s

验收：

- SPC、规定运动、节点力、Segment 压力、重力、初速度、刚性墙、CNRB、无反射边界各有一个 L2 用例
- 曲线（DEFINE_CURVE）与载荷引用正确，单位由调用者声明
- 保存重开后卡片字段与预期一致，引用检查通过

现有入口：`create_gui_spc`, `create_gui_prescribed_motion`, `create_gui_segment_pressure`, `create_gui_nonreflecting_boundary`, `create_gui_nodal_load`, `create_entities`

缺口：

- R11 物理求解核对记录不在仓库，当前源码的物理响应与 typed 原生边界对象识别未验证
- 仅自有单文件九类定义在 4.13/4.10 保存/实际重开/导出核对；Include 树、更多目标/选项/真实模型仍未覆盖
- ITS 一般语义未证；墙 ID1/title 空仅具名构建单墙非 DISPLAY 的观察表示，不作通用默认或编号适配；单位只由调用者声明

### P06 接触定义与初始穿透检查

状态：partial；版本：v0.5；里程碑：M3；层：T1+T2

给弹体和靶板加侵蚀面面接触，检查初始穿透

验收：

- AUTOMATIC_SURFACE_TO_SURFACE、AUTOMATIC_SINGLE_SURFACE、ERODING_SURFACE_TO_SURFACE、TIED_SURFACE_TO_SURFACE_OFFSET、AUTOMATIC_NODES_TO_SURFACE 各一个配方
- 主从面可用 Part / Part 集 / Segment 集指定，引用检查通过
- 原生 Contact Check 报告初始穿透：节点 ID、穿透量；人为制造穿透的语料能被检出，无穿透语料报告 0
- 不自动修复；修复动作需显式调用并保留修复前副本

现有入口：`create_entities`

缺口：

- 五类接触配方已由两种入口创建并核对五版原生输入。稠密案例经显式平移消除 265 个穿透点。独立引用检查、修复前后文件区分及错误参数拒绝仍在复测。
- 几何估算仅以check_model的contact_geometry opt-in接为只读主机候选；更多几何/真实模型误报、覆盖缺口与原生Contact Check对照仍未覆盖

### P07 规则网格生成

状态：partial；版本：v0.6；里程碑：待排期；层：T2

生成一个 50×50×5 mm 的六面体靶板，单元 0.5 mm

验收：

- 板、块、圆柱、球、圆环各一个配方，节点数/单元数/包围盒与参数一致
- Block Mesher 常用流程一个配方

现有入口：`create_shell_plate`, `create_solid_box`, `create_solid_sphere`, `extrude_shell_part`

缺口：

- 壳板只支持 XY 矩形；没有圆柱 / 圆环 / Block Mesher

### P08 网格编辑

状态：partial；版本：v0.5；里程碑：M3；层：T1+T2

把 Part 2 沿 X 平移 10 mm，再关于 YZ 平面镜像复制一份，合并重复节点，统一法向

验收：

- v0.5 范围：平移、旋转、镜像、复制、合并重复节点、法向统一、按范围重编号、删除单元（8 项）各一个 L2 用例
- 每项：选中实体坐标/连接按预期变化，未选实体逐值不变，引用检查通过
- 合并与重编号在超过 30 万单元模型上完成（私有语料）
- 偏置、阵列、Detach、Smooth 走 T2 配方，可在 v0.6 补齐

现有入口：`translate_gui_nodes`, `rotate_gui_nodes`, `set_gui_node_coordinates`, `merge_gui_duplicate_nodes`, `reverse_gui_shell_normals`, `renumber_gui_entities`, `create_gui_nodes`, `create_gui_elements`, `replace_gui_node`, `translate_mesh_nodes`, `rotate_mesh_nodes`, `transform_mesh_deck`, `merge_duplicate_mesh_nodes`, `move_elements_to_part`, `mesh_ops`

缺口：

- mesh_ops 已覆盖平移 / 旋转 / 镜像 / 复制 / 阵列 / 偏置 / 合并重复节点 / 法向统一 / 按范围重编号 / 删除单元
- 公开 Example 20 阵列已在主机端验证 301,392 个壳的节点合并与范围重编号，含编号冲突反例。私有大模型测试无仓内记录，原生大模型尚未验证
- GUI 与文件后端的近重复工具仍在（I08 别名期内）

### P09 模型检查

状态：partial；版本：v0.5；里程碑：M3；层：T1

检查这个模型能不能直接提交计算，列出问题

验收：

- 一次调用汇总 Keyword Check、壳/实体/四面体质量、重复节点、未引用对象、悬空引用，每条问题带实体 ID
- 人为注入的 6 类错误全部检出；干净语料报告 0 个错误
- 质量阈值由调用者给定，未给定时只报告数值不下结论
- 只读：不修改模型

现有入口：`check_gui_keywords`, `check_gui_shell_quality`, `check_gui_solid_quality`, `inspect_mesh_quality`, `inspect_gui_mesh_quality`, `validate_model_references`, `check_model`

缺口：

- check_model 汇总引用 / 重复 / 质量 / 坐标舍入 / 自由格式列宽 / 规定运动曲线长度；普通梁仅新增端点长度与显式普通ELFORM零长缺陷，特殊/未知形式、梁力学与厚壳质量仍未覆盖
- 五版完成单文件和普通嵌套 INCLUDE 的主机与原生联合核对。变换和参数替换不在本次装配范围内。4.10 和 4.11 的缺节点输入出现过额外负体积诊断。

### P10 控制与输出卡

状态：partial；版本：v0.5；里程碑：M3；层：T2

终止时间 50 µs，输出 d3plot 每 1 µs，GLSTAT/MATSUM/RCFORC 每 0.1 µs，开启沙漏控制

验收：

- CONTROL_TERMINATION / TIMESTEP / HOURGLASS / ENERGY、DATABASE_BINARY_D3PLOT、DATABASE_ASCII 常用库各有配方
- 参数缺失时拒绝，不填默认物理值
- 生成卡片经 P02 引擎插入，原生重开通过

现有入口：`instantiate_installed_template`, `apply_keyword_filter`, `edit_keywords`

缺口：

- 终止 / 时间步 / 全局沙漏 / 能量 / d3plot / 34 个 ASCII 库已登记为 run_recipe 六叶及原子组合候选，复用 set_control；L1 参数/事务与两种 MCP 路由已测，actual0162两版各3job核八卡显式字段保留；不代表全部ASCII库、typed控制卡或物理验收
- 实际新pin run_recipe→saved root重开→ordinary export已在4.13/4.10验证调用者八卡字段、几何和引用；34个ASCII库中其余31个的覆盖、typed_control_recognition与求解器响应仍未验，状态保持partial

### P11 保存并原生重开验证

状态：partial；版本：v0.5；里程碑：M3；层：T1

保存修改后的模型并确认 LSPP 能正常读回

验收：

- 保存带 Include 的模型：结构保持（同 P02 判据）
- 保存后自动原生重开，核对实体计数、Part 列表与预期一致，失败时返回差异
- 不覆盖输入文件；输出路径在 job 目录或用户显式指定位置

现有入口：`export_keyword`, `checkpoint_gui_session`, `save_model`

缺口：

- 第三轮评审发现的 full 未知参数问题已有五版真实文件的 full 与 compact 复测。需独立复核两轮记录，包含写前差异、保存产物与输入保护。
- 适用范围为磁盘文件树。compact 的 save_model 和 model.save_model 在描述、预览和执行时均显式拒绝 execution=gui，未自动转入批处理。尚未验证保存 GUI 内存中的未落盘模型。
- 原路径保存重开在干净 e3b42fb 由 4.13/4.10 各12项无图形用例覆盖；新增模板警告保留为 partial/missing，旧 a181aa1 各11项保留历史。before_save 为规范化输入观察，after_reopen 在另存根目录以相对主文件名读取实际树；仅证明登记子集，不替代完整物理检查
- 主文件 INCLUDE_PATH / INCLUDE_PATH_RELATIVE 与相对空搜索目录已有真实树读回。INCLUDE_TRANSFORM 已验证双实例壳板平移、旋转和编号偏移。AUTO_OFFSET、opaque、参数化文件名与嵌套 INCLUDE_PATH_RELATIVE 仍拒绝。根目录已有 lspost.db 的树在原生启动前拒绝，防止覆盖资产
- 已登记的多个主文件可按引用路径查共享子件，在四版逐根保存重开。043 与 072 的属性文件相同，参数和材料不同。这两个根在四版的改参前、改参后和保存重开后已逐个核对壳厚度、用户 ID、连接关系与原生导出的材料号和截面字段。未登记装配、材料常数、载荷与接触仍需验证
- save_model 读取磁盘树而非 GUI 未保存编辑；通用 UTF-8 中文主名读回仍未通过。专用 Windows ACP 936 客户端已在四版按两个中文原名读回模型和引用。GUI、4.8 与其他非 ASCII 文件名仍未验证；没有节点的模型仍被原生读取检查拒绝

### P12 运动副与刚体连接

状态：partial；版本：v0.5；里程碑：M3；层：T1

在曲柄与机架之间建转动铰并加转动电机，连杆与滑块之间建转动铰，滑块与导轨之间建移动副，检查刚体归属与过约束

验收：

- 九类运动副各一个配方，节点对按 R17 Vol I *CONSTRAINED_JOINT 的规则放置，两侧刚体归属正确，引用检查通过
- 每类运动副的 R11 算例与解析解或官方示例一致，运动学量误差小于 1%
- 检查在公开与本地真实模型上没有误报，能检出节点不重合、两侧刚体不一致、两侧同一刚体、过约束
- 原生重开后 Joint 定义读回一致

现有入口：`create_entities`, `check_model`

缺口：

- 仅验证普通单文件关键字定义保存/实际重开/导出往返；Include 树、typed Joint 原生对象识别、GUI 会话及其他版本仍未覆盖
- 当前源码的运动学/R11 与所选变形体节点新建节点刚体的动态算例尚未完成；广泛真实模型误报和过约束仍需相应复核
- 未做：*CONSTRAINED_JOINT_STIFFNESS（限位、摩擦）的创建；齿轮、齿条、滑轮、螺旋、等速、HARMONIC 只登记，不做几何检查

## 后处理

### Q01 结果概览

状态：partial；版本：v0.5；里程碑：M2；层：T1

这个 d3plot 有多少个状态，时间范围多少，有哪些变量，有没有删除单元

验收：

- 返回状态数、每个状态时间、可用变量（含 HSV 数量）、部件、单元类型、删除单元计数
- 同时列出同目录 binout / ASCII 文件及其包含的库
- LSPP 与 LASSO 两个后端结果一致（状态数、时间数组）

现有入口：`result_info`, `inspect_d3plot_scl`, `inspect_d3plot_database`, `inspect_result_fields`, `inspect_binout`, `inspect_binout_variable`, `inspect_lsreader`, `inspect_dpf_results`

缺口：

- 审核02 P0-1 的标题关联已用三份配套关键字树独立核对 16 个 Part；仍缺完整原生属性对照与独立完成审阅，保持 partial。缺 part_ids 时用户 PID 未确认，不把标题序号用于部件过滤/部件历史
- 五版在 5 个样本上核对时间、末态存活实体、部件标题及可读历史变量。缺用户部件号的结果保持 partial，须显式提供配套关键字并核验连通性。可读通道数未覆盖所有格式。4.8 的 result_info 崩溃由 I04 跟踪

### Q02 云图出图

状态：partial；版本：v0.5；里程碑：M2；层：T1

出 0.5 ms 时刻弹体部件的 von Mises 云图，色标 0-1500 MPa，等轴测视角

验收：

- 按时间或状态号出图；时间请求返回实际匹配状态
- 标准变量（应力分量、Mises、有效塑性应变、位移、速度、厚度）在实体与壳上各一个用例
- 壳的上/中/下层可选；平均方式可选，默认 MinMax
- 保留模型标题与 LSPP 原生结果名称，不追加自定义文字
- 图像中色标极值与 Q03 同一量的数据极值一致（容差内）

现有入口：`render_gui_field`, `render_snapshot`, `render_fringe`

缺口：

- 独立示例已核对指定时间、实体与壳标量、两组壳模型三层及单元中心色阶、节点速度、位移及指定部件的壳厚度变化。四版已在同一壳片逐点验证三种平均方式，另核对三种非空标题和空白标题占位。客户端已统一选帧、标题核对、壳片默认 MinMax 和已实测层号联查。MCP render_fringe 已接入实体与壳应力、有效塑性应变、原生 PNG 和色标校验。指定壳层和存储点，完整可见四边形壳片可核对三种平均方式。MCP 也可核对单一实体或壳部件的节点速度和位移，以及单一壳部件的厚度与首态变化。尚缺通用层序、多积分点对应与任意遮挡。部分图的零刻度仍与数据不符

### Q03 场数据提取

状态：partial；版本：v0.5；里程碑：M2；层：T1

把第 20 个状态 Part 3 所有单元的应力六分量导出成 CSV

验收：

- 输出 CSV/NPZ，元数据包含量、分量、单位、状态、时间、层/积分点、坐标系、后端
- 实体与壳各一个用例；LSPP 与 LASSO 结果逐实体一致（容差内）
- 删除单元按 Q04 掩码策略处理并在元数据中注明

现有入口：`extract_field`, `extract_native_fields`, `extract_native_stress`, `extract_d3plot_field`, `extract_d3plot_stress`, `extract_nodal_results`, `extract_d3plot_nodal`, `extract_lsreader_nodal`, `export_dpf_result`

缺口：

- extract_field(quantity=stress) 已复用共享读取/导出器输出六分量 CSV/NPZ，支持 Part、存储点及删除掩码；4.13/4.10 各八项原生对照通过，包含 548 个公开实体与壳内/中/外层的显式存储点配对，以及两个错配拒绝负例；独立客户端已对三点壳、五点壳和八点实体的指定选择器逐点比较六分量，四版本匹配一致。另有五点全零多解、HAT 二十点无解反例。仍缺通用壳层映射与多后端入口归并
- 8 个工具按后端各一份；壳层未认证；实体积分点 2-8 原生返回错值被拒绝
- review02 已拒绝多存储点壳/厚壳的隐式平均，显式 stored_point 对张量与标量共用；未解释 CMPFLG，坐标口径为 as stored。张量仍以两次整族 SHA256 检查执行期间输入不变，大结果性能优化待安全方案
- PR #90（反重力，2026-10-22 关闭未合，分支 antigravity/Q03-field-extraction 保留）未解决：backend="native" 不跑 LSPP 却标 lsprepost；壳 layer/integration_point 只改元数据不改数值；越界 state 被取模；另写导出器，CSV 用共享 read_field 读不回；LSPP 与 LASSO 一致性证据是回写比较；部分 entity_ids 缺失被丢弃。重做时须复用 lasso_backend.field / export

### Q04 工程量与失效掩码

状态：done；版本：v0.5；里程碑：M2；层：T1

计算靶板所有单元的应力三轴度和 Lode 参数，排除已删除单元，找出最大值所在单元

验收：

- Mises、主应力、三轴度、Lode 参数、Lode 角、等效塑性应变在实体与壳上与独立计算一致
- 公式定义（尤其 Lode 的符号约定）写进结果元数据
- 掩码策略 alive / all / deleted 可选；极值附带实体 ID 与状态

现有入口：`extract_field`, `compute_stress_invariants`, `extract_native_stress`, `inspect_result_validity`

### Q05 时程曲线（History）

状态：partial；版本：v0.5；里程碑：M2；层：T1

提取节点 1001 的 Z 位移和单元 500 的 Mises 随时间变化，以及 Part 2 的动能

验收：

- 节点、单元、部件、全局四种模式各一个用例
- 一次请求多个实体，返回多条曲线，每条带实体 ID、分量、单位
- 与 LASSO 读回的同一量一致（容差内）

现有入口：`extract_history`, `extract_node_history`

缺口：

- d3plot Part/global、tshell、其他梁量及更广 shell/版本原生对照仍缺；缺真实 part_ids 的 d3plot 部件时程明确拒绝，不用标题序号猜 PID；登记的显式壳槽位子集不将 Q05 升为 done
- 单元 CSV 保留 alive/deletion_status/首次删除状态；缺数据显式 unknown。现有 stored_point 与独立 native_sampling 支持的壳历史在两版本各三配对及一错配拒绝通过，但非通用层映射；曲线运算拒绝显式 deleted/unknown，不自动裁剪或插值，其他消费者的有效性仍须逐项验证
- 原生 d3plot 对照限节点及显式选点单元量、最多1000状态；Part/global 对照需显式单文件 binout；多点均值不映射为层，原生层选择独立于读取器槽位；MPP合并口径保留，4.8未验
- 梁轴力native_check仅4.13且显式native_sampling=default，两公开源26条对照通过；默认ipt语义未确认，正则元字符basename明确拒绝，其他版本/梁量未支持。共享非原生族身份另由I01防护

### Q06 binout / ASCII 全库曲线

状态：partial；版本：v0.5；里程碑：M2；层：T1

从 binout 取 RCFORC 里接触 2 的合力和 SECFORC 截面 1 的 Z 向力

验收：

- GLSTAT、MATSUM、RCFORC、SECFORC、NODOUT、ELOUT、SLEOUT、NODFOR、SPCFORC、RBDOUT、NCFORC、DEFORC 各一个用例
- 按名称指定分量（不用 UI 编号）；返回单位与原始列名
- MPP 分片 binout 合并后与单机结果一致（corpus:mpp_binout）
- LSPP 与 LASSO 结果一致（容差内）

现有入口：`extract_database`, `extract_native_binout_curve`, `extract_native_ascii_curve`, `extract_binout_curve`, `extract_binout_table`, `extract_ascii_curve`

缺口：

- RBDOUT新增显式LS-PrePost CSV导出读取，仅两份登记源的27存储列有L1对照；打印token无节点/部件ID认证、角度单位/基底/删除有效性未知。不是原生ASCII RBDOUT，不支持entity_ids、分片或native_check=True，后者仍缺非空原生输入和对照
- ASCII SPCFORC已有两布局L1读取及4.13/4.10有限具名原生核对；其他构建/格式、多set同节点、global基底/坐标转换、全部真实节点/分量与物理/删除有效性仍未验。native_check显式启用、最多16曲线/源64MiB，host仍256MiB；entity_metadata按完整source列序，用stored_columns对齐
- ASCII SLEOUT仅两个已登记布局和三列raw能量有L1对照，其他格式、具名原生对照、接口CID/UI映射及物理总能量未验；数字前导外框记录按有限grammar拒绝，不判为非法LS-DYNA标题
- extract_database（LASSO，不启动 LSPP）已按存储列名读取 12 类 binout 库，自动合并同目录 MPP 分片；重复 ID（RCFORC 的 side 0/1）按存储列区分。公开 binout（Bolt_B_Explicit、pyansys-heart）的 glstat / rcforc / nodout 与 lasso 直读逐值一致
- ASCII RCFORC/SECFORC 保留接触侧和截面 ac ID，支持按 XYZ 派生 resultant_force。4.10.11、4.11、4.12、4.13 各完成 15 条三向力曲线和 6 条独立 RCFORC 合力原生对照。更多布局、力矩、重心和完整 binout 原生对照仍缺
- 已恢复 Bolt_B_Explicit 真实四分片 binout，在两种 MCP 入口核对接触 2 两侧各 1000 行及冲量。缺少相同工况的 MPP/SMP 成对算例，尚不能验证合并结果与单机结果一致
- 两份公开 ASCII 力文件已有 2952 个正例时间/数值对照；这不代表 binout 全库的 LSPP/LASSO 一致性，后者仍待完成
- ASCII MATSUM已接5个具名能量列并在3公共源49460值逐值核对；直接MATSUM原生具名对照、更多布局/列仍缺，eroded_he尚无受支持映射且对应量明确拒绝；不可把共享GLSTAT回归当MATSUM原生证据
- ASCII NODOUT已具名读取9平动与9原始转动分量，严格T/R配对并按printed节点ID对齐；六登记源转动有L1逐值对照，更多布局、坐标导出和NODOUT具名原生比较仍缺。角度单位/旋转参数化/基底/删除有效性未认证；合法MLP数的非零下溢属float64表示限制，不当源错误或静默填0

### Q07 曲线运算

状态：done；版本：v0.5；里程碑：M2；层：T1

力-位移曲线转成工程应力应变，再转真应力应变，SAE 600 滤波

验收：

- 单位换算、相对量、力-位移、工程/真应力应变、微分、积分、重采样、SAE/Butterworth 滤波、FFT、Cross Plot 各有 L1 用例（对解析解）
- 滤波结果与 LSPP XYPlot 同参数滤波对比一致（L2）
- 每次运算把公式与参数写进结果元数据

现有入口：`curve_ops`, `process_curve`, `convert_history_units`, `combine_history_curves`, `build_tensile_curves`

缺口：

- 原生对照采用显式 convention=lsprepost 和报告中列出的波形、截止频率及采样率。标准算法默认值不变，未验证任意滤波器阶数或所有输入波形。
- CSV 若带 alive 列，曲线运算及共享历史运算入口要求所有样本严格为1；deleted/unknown/畸形标记拒绝，不自动丢样本或插值。无 alive 的 CSV 仍按调用者数据处理并在 curve_ops 标为 not_declared，不推断其物理有效性；其他消费者和原生滤波对照仍缺

### Q08 XYPlot 出图

状态：done；版本：v0.5；里程碑：M2；层：T1

把 3 个工况的力-位移曲线画在一张图上，带图例，导出 PNG 和 CSV

验收：

- 最多 10 条曲线同图；图例、坐标轴标题与范围、对数轴可设
- PNG 与同时导出的 CSV 数值一致
- 批处理上下文可用（不依赖可见 GUI），依据 E5 结论

现有入口：`render_xyplot`, `export_gui_curve_plot`

### Q09 动画导出

状态：partial；版本：v0.5；里程碑：M2；层：T1

导出从 0.1 ms 到 0.8 ms、每隔 2 帧、20 fps 的 Mises 云图动画

验收：

- 状态范围、步长、帧率可设；MP4 与 GIF 两种格式
- 帧数、时间顺序、分辨率与参数一致；文件可解码
- 首、末帧与 Q02 对应状态的静态图一致（感知哈希容差内）

现有入口：`export_gui_animation`, `export_gui_field_animation`, `control_gui_animation`

缺口：

- 已完成五版内层等效应力动画与独立首末帧复验，待独立评审。中层极值不一致的请求仍然拒绝，未外推到所有场量和层位。

### Q10 截面力与剖切面

状态：todo；版本：v0.6；里程碑：待排期；层：T2

在 z=10 mm 处切一刀，输出截面上的合力时程和剖面云图

验收：

- 剖切面位置/法向可设；剖面云图一个配方
- 截面合力时程与 SECFORC（同截面定义）一致

现有入口：无

缺口：

- PR #57（反重力，2026-10-22 关闭未合，分支 feat/q10-q12-postprocessing 保留）中的配方仍用 4.13/4.10 均不存在的 `splane create`，l2_case 指向不存在的测试；ASCII secforc 读取器已按真实版式修过，可参考

### Q11 测量

状态：partial；版本：v0.6；里程碑：待排期；层：T1+T2

量一下这两个节点的距离、这三个节点的夹角，以及 Part 3 的质量和体积

验收：

- F4 剩余常用项（面积、体积、质量、惯量、点到面距离、部件间隙）各一个用例
- 质量类测量缺少密度或单位时拒绝

现有入口：`measure_gui_geometry`, `measure_parts`

缺口：

- F4 的 21 项中完成 6 项；缺面积、质量、惯量、间隙等

### Q12 能量检查

状态：partial；版本：v0.5；里程碑：M2；层：T1

检查能量是否守恒，沙漏能占比是多少

验收：

- 总能量、动能、内能、沙漏能、滑移能、外功、阻尼能、侵蚀能逐项输出，并给出平衡残差
- 阈值由调用者给定；未给定时只报告比例不下结论
- 按部件（MATSUM）分解

现有入口：`assess_energy_balance`, `native_energy_postprocess`, `check_energy`

缺口：

- 新 check_energy 已提供八项能量/显式阈值/MATSUM 分解，缺项留空且筛查单位不变；完成 L1 和公开读测，原生 L2 全量对照仍待补
- 非标准 binout 名明确拒绝；MPP 不同实体集合仍按共享读取器规则拒绝；未证实全部求解器输出变体
- 真实ASCII MATSUM含eroded_he，当前共享Q12读取器未解释该字段，eroded_hourglass_energy仍unknown；不填零，Q06该量明确拒绝，需独立映射依据
- 已关闭的 PR #57 历史能量缺陷在新实现中有针对性回归，旧代码未合入；新实现目前仅有 L1 和公开读取证据

## 自动化

### A01 命令栏 Command（单条原生命令）

状态：done；版本：v0.5；里程碑：M1；层：T1

执行一条 LSPP 命令，就像在左下角输入栏里敲一样，并告诉我 LSPP 返回了什么

验收：

- 10 条代表命令（打开、选择、变换、显隐、视图、出图、保存）在 batch 与 session 两种上下文各执行一次，产物核对通过
- 返回 LSPP 回显与报错原文（来自 lspost.msg 本次增量）
- 无效命令明确失败，返回 LSPP 报错原文
- 4.10 回归子集通过

现有入口：`prepare_native_program`, `execute_native_program`, `execute_gui_command`, `run_on_version`

### A02 cfile 命令流

状态：done；版本：v0.5；里程碑：M1；层：T1

运行这个 cfile，把里面的 width 换成 8 再跑一次

验收：

- 多行 cfile 建模 → 保存 → 重开，batch 与 session 各一次
- 数值与字符串参数替换（字符串参数禁止注入路径分隔符以外的命令）
- 中途某行失败时返回行号与 LSPP 报错
- 每个配方登记 runc= 与 c= -nographics 是否可用（来自 I10 矩阵）
- 4.8 / 4.10 / 4.13 回归子集通过

现有入口：`prepare_native_program`, `execute_native_program`

### A03 SCL 脚本

状态：done；版本：v0.5；里程碑：M1；层：T1

运行这个 SCL 脚本，读出所有节点坐标写成 CSV

验收：

- 读写数组并输出 CSV；结果与 A04 的同等 Python 任务一致
- 编译错误明确失败并返回行号
- 4.8 / 4.10 / 4.13 回归子集通过

现有入口：`prepare_native_program`, `execute_native_program`, `probe_scl`

### A04 应用内 Python 脚本

状态：done；版本：v0.5；里程碑：M1；层：T1

用 LSPP 内置 Python 读出每个 Part 的单元数和最大位移

验收：

- DataCenter / LsPrePost 调用；脚本参数传递；多文件依赖包
- Python 异常返回完整栈
- 大数组写 NPZ，返回路径、shape、dtype，不塞进 MCP 响应
- 4.13 全量、4.10 子集通过

现有入口：`prepare_native_program`, `execute_native_program`

### A05 原生宏执行

状态：partial；版本：v0.5；里程碑：M1；层：T1

运行这个 .mac 宏，参数 N1 取 103，拾取的节点用 Part 2 顶面节点

验收：

- 用户 .mac 文件（含 *macro begin/end、parameter 默认值、&name / &{name}、多宏块）在 batch 与 session 各运行一次
- 字符串与数值参数；表达式默认值按 LSPP 语义求值或明确拒绝
- (n/e/p) 拾取参数可由 Selector 结果绑定（拾取绑定验收随 G03 在 M3 完成）
- 不支持的语法（如 interactive 暂停）明确拒绝并给出行号，不静默删除
- 课程 / 教程中至少 5 个真实宏样例跑通

现有入口：`run_script`, `prepare_native_program`, `execute_native_program`, `query_entities`

缺口：

- 支持有界字符串与数值绑定，宏展开为 cfile。独立示例已在四版核对单块参数解释和选择，按名选块由主机完成。full 和 compact 可预览并执行用户 .mac 中受限的选择导出块。两份公开单块宏的材料与可见性变更、一个 PDF 转录宏的升序节点时程均经四版对照，4.13 在乱序原件上仍漏选。四版可在显式排序的简单壳结果副本回放，逆置换须逐卷恢复原字节。独立客户端对指定顺序和节点的坐标历程逐个复核轴、时刻和数值，在四版分别回放公开 HAT 与小模型。四版可核对此例旋转宏的 68 个四元数与四张图。4.11 的 FPS 文字差异使整图对照失败。自编 MATSUM 宏已对三份公开源复核内能与动能的原生曲线，仅螺栓覆盖四版。四版在合成输入上核对了 4a 报告截图转录的位移与截面力交叉图，缺原配输入。4.13 已用同一双块 .mac 核对批处理默认值、GUI 会话替换值、测距与输出文件名。两次均由主机选块并生成命令文件。仍缺原生 Macro/Exec 直接解释整份文件的验证与五个真实教程宏。表达式默认值、interactive 暂停、多命令分号和嵌套宏明确拒绝 公开测距教学片段经两种入口核对，保留末尾分号时拒绝准备。没有原始完整宏及配套模型，未计入五份教学样例。
- 允许将 query_entities 的唯一节点、壳或实体单元、部件作业绑定到 (n/e/p)。选择使用同一扁平 keyword 的参考几何。独立客户端可用已审阅的状态预览核对同一节点，四版均已读回 HAT 几何副本上的单块回放选择。装配和会话选择尚未验证。四个 Windows 版本已读回指定模型的选择
- create_native_macro / run_native_macro 实为自定义 JSON 模板，名称与原生宏混淆

### A06 宏安装与快捷键管理

状态：todo；版本：v0.6；里程碑：待排期；层：T1

把这个宏装到 LSPP 宏工具栏，并绑定到 Shift+F3

验收：

- 宏加载到会话宏面板、宏工具栏按钮、Shift+F 快捷键绑定、启动时自动加载
- 修改用户全局配置前备份，可一键恢复；不默默覆盖已有绑定

现有入口：无

### A07 命令录制转配方

状态：partial；版本：v0.5；里程碑：M4；层：T1

我刚在 GUI 里手工做了一遍出图流程，把它变成可以换参数重跑的配方

验收：

- 读取一次 GUI 会话的命令记录，剔除纯视图噪声，生成 cfile 或 .mac 配方
- 未识别命令原样保留并标记 unverified，不丢弃、不阻止回放
- 指定 2 个参数后批处理回放，产物随参数正确变化
- 生成的配方附带一个 L2 用例骨架

现有入口：`start_session_recording`, `stop_session_recording`, `import_command_recording`, `parameterize_workflow`

缺口：

- 已用批处理生成的原生测距记录验证双节点参数化、生成 L2 骨架及无图形回放。圆柱壳教程在四版恢复录制参数、移除视图命令并生成新网格，4.13 实跑生成的测试。另在 4.13 自建 GUI 会话完成螺栓出图录制、两种配置转换和两次独立回放。程序驱动的录制尚未覆盖人工交互。
- record_to_recipe 原样保留未知行并标记 unverified，允许用户显式调用 run_recipe 回放。旧的 import_command_recording 生成类型化 GUI 工作流，未映射步骤仍需复核，不能静默跳过。

### A08 配方库

状态：partial；版本：v0.5；里程碑：M1；层：T1

有没有现成的配方能做 Block Mesher 划网格？有就用它

验收：

- recipe.yaml 规范：名称、任务 ID、通道、参数 schema、输出合同、versions_verified、L2 用例
- find_recipe 按关键词 / 任务 ID / 通道检索；run_recipe 校验参数后执行
- M1 至少 5 个；v0.5 发布时至少 30 个，每个都有通过的 L2 用例
- 现有 JSON 模板迁入，旧工具名保留为别名

现有入口：`create_native_macro`, `run_native_macro`, `list_installation_assets`, `describe_installed_template`, `instantiate_installed_template`, `apply_keyword_filter`

缺口：

- 三十个内置配方已有各自的 L2。四版复核基础五项，修复 4.11 和 4.12 节点坐标导出。按文件版本标记已验证与已失败的启动方式，拒绝已知失败的批处理组合。新增壳的重复面、自由边与非流形边、角点质量和翘曲检查。可对照两种旧 JSON 的实际参数、源码和输出合同。两个历史生成器已经由 full、compact 对照新旧入口的准备产物，依赖包旧例已在四版逐一核对原生批处理输出与冻结资产，未实测模板在会话中的回放。旧手册的单宽度模板可迁移至 box_mesh，保留 mesh.k 名称，四版均验证默认值和覆盖值。安装资产已核对 4.13 过滤器和模板清单。该版 Taylor 模板两组速度已在四版重开、另存并核对几何和参数。尚未覆盖其他安装模板和全部旧模板

### A09 参数化批量

状态：partial；版本：v0.5；里程碑：M4；层：T1

弹速从 600 到 1000 m/s 每隔 50 跑一组前处理，生成 9 个 k 文件，并汇总结果

验收：

- 50 组参数表，BatchEngine 并行 N 进程执行，单组失败不影响其他组
- 中断后续跑不重复执行已完成组
- 汇总表（CSV）与对比曲线图
- 每组产物与参数的对应关系可追溯

现有入口：`run_workflow_sweep`, `create_workflow`, `run_workflow`, `inspect_workflow`

缺口：

- 旧工作流支持 1-20 组。配方客户端已验证 50 组串行执行、失败隔离、续跑、CSV 和曲线。另有九组 D3PLOT 输出间隔改参，四版重开和导出。薄壁管初速度两组各九例保持相对 INCLUDE，4.13 已重开。已验证三个壳模型的厚度与密度联动修改，包括 50 行参数表中断续跑和共享字段检查。已完成四版的指定样例重开和二维厚度密度表的主机并发、暂停恢复与名义面密度对比。已用七种控制与输出配方在两种接口并行扫描 50 组，核对恢复和失败隔离。尚缺统一工具入口、通用模型改参及原生并发 两主机线程实测 50 行中断恢复，同点行失败且不影响其他行。49 行的 196 个值已与历史原生串行结果核对。当前版本的原生并发仍待单独验证。

### A10 知识检索

状态：partial；版本：v0.5；里程碑：M1；层：T1

LSPP 里给 Segment 集加压力的命令怎么写？*CONTACT_ERODING 的 SFS 字段是什么意思？

验收：

- 可检索命令手册、Scripting API、关键字字段、用户指南章节、配方、KNOWN_ISSUES 六类
- 每条结果带来源、版本、证据等级（文档记载 / 有源码实例 / 本机验证）
- 私有资料索引放在仓库外，由环境变量指定路径
- 20 条典型查询的命中率评测（前 3 条结果含正确答案的比例）记录在案

现有入口：`search_commands`, `search_knowledge`, `search_workflows`, `list_pydyna_keywords`, `describe_pydyna_keyword`

缺口：

- 查询侧通用中英词表与排序已有；2a14d59 的公开索引历史B集13/24、旧24题14/24（历史16/24，HI02目标KI-052已从当前语料移除）。开发/旧20题为调优集，旧24题已暴露，B调优前独立性未证；不作完成依据
- holdout B 的独立性未经可复核证明：文件 blob e8d7728b 首次出现在 ecae976，与代码提交 3703de5 同一秒提交，Git 不能证明调优前冻结；以后的留出集须先公布哈希再调优
- I05 已用 Rev.11 脚本参考和七页 v271 指南在本机重建外置索引。首次实测时两种 MCP 模式各 20 个定向探针均在前三命中，不作为独立评测。公开索引 API 文档仍为 0，三套历史题 API 类 0/4、开发集 0/5。待补独立题集和指南 PDF 断词处理
- 不写关键字名的字段语义问题（holdout B HB09/HB11/HB12）仍未命中；holdout B 有 6 题答案目标与开发集重合，去除后 10/18

## 通用

### G01 视图控制

状态：partial；版本：v0.5；里程碑：M2；层：T1

换成前视图，放大 2 倍，居中到 Part 3

验收：

- 标准视图、缩放、平移、绕轴旋转、fit、居中到 Selector、命名视图保存 / 恢复
- 同一视图参数两次出图像素一致

现有入口：`set_gui_display`

缺口：

- 已在 4.13 的独立 GUI 会话内逐像素验证命名视图恢复。五版已核对单文件 K 模型的单部件平行取景，仍需核对多类选择和透视视图。
- fit（ac）在 4.13 headless perspective 下可重复但未框住全部部件，语义未证实

### G02 显示控制

状态：partial；版本：v0.6；里程碑：待排期；层：T1+T2

隐藏 Part 1 和 2，Part 3 改成半透明红色，显示单元编号

验收：

- 部件显隐 / 颜色 / 透明度、单元 Blank、实体标签各一个用例
- 显示状态变化不改变模型数据

现有入口：`set_gui_part_visibility`, `set_gui_entity_visibility`, `set_gui_display`

缺口：

- 缺颜色、透明度、标签、节点符号、Shrink

### G03 统一选择器

状态：partial；版本：v0.5；里程碑：M3；层：T1

选出 Part 2 外表面上 z>10 的节点

验收：

- Selector 支持 ID、Part、集合、盒、球、平面、外表面、特征角传播、布尔组合
- 参考坐标与指定状态的变形坐标两种模式
- 同一 Selector 在 keyword 与 d3plot 上解析结果一致（同一网格）
- 选择结果可直接被 P04 / P08 / Q03 / Q05 / A05 使用
- 选择操作不改变显隐状态（回归：pall 会重置 blank 的已知坑）

现有入口：`select_gui_entities`, `select_gui_nodes_by_box`, `select_gui_nodes_by_sphere`, `select_gui_nodes_by_plane`, `select_gui_shell_topology`, `combine_gui_selections`, `save_gui_selection_buffer`, `load_gui_selection_buffer`

缺口：

- 两种入口可用配对 K 文件解析 d3plot 节点集。已核对 Bolt B 的变形坐标，Q03、Q05 可直接消费选择器。4.13 和 4.14 图形会话均通过两个入口核对壳单元显隐标志。4.10.11 和 4.12 在选择前因模型目录不符中止。五版无图形路径已按原生坐标核对三帧变形选区。集合类型与宏拾取仍待独立复核。

### G04 实体识别 Identify

状态：partial；版本：v0.5；里程碑：M2；层：T1

节点 1001 的坐标和它在第 30 个状态的位移是多少？属于哪个 Part？

验收：

- 节点 / 单元 / Part 的 ID、坐标、连接、所属 Part / 材料、指定状态的结果值
- 结果值与 Q03 同一量一致

现有入口：`list_nodes`, `get_element_connectivity`, `inspect_gui_mesh`

缺口：

- 显式配对流程已核对角节点位移、多部件归属、声明材料、部件内能和目标单元应力。仅使用同一网格的声明，不推断求解时的实际材料，也不搜索同目录模型。待独立评审。
- query_entities 已用共享关键字引擎和 LASSO 实现只读节点/solid/shell/Part 查询，支持 Include、空白字段、同连接后缀、指定状态的标量值与变形坐标；d3plot 材料/截面关键字用户 ID 未存储时返回 null 和 partial，不猜测同目录 .k；beam/tshell、完整结果几何 Selector 与材料显式映射待补，任务保持 partial
- PR #98（反重力，2026-10-22 关闭未合，分支 antigravity/G04-entity-identify 保留）另写了按空白切分的关键字解析器：空白字段坐标读错，不处理 *INCLUDE 和 _THICKNESS 等后缀（公开 main.k 15390 个单元报 0 个仍 succeeded），d3plot 同目录任意 .k 被当作配套模型。重做时模型侧须用 domain/model 关键字引擎，结果侧复用 lasso_backend

## 基础设施

### I01 执行引擎 Engine（BatchEngine 默认 + SessionEngine 可选）

里程碑：M1

负责人：codex

状态：partial；验证：L1

证据：[src/ls_prepost_mcp/engine/batch.py](../src/ls_prepost_mcp/engine/batch.py), [src/ls_prepost_mcp/engine/session.py](../src/ls_prepost_mcp/engine/session.py), [tests/test_engines.py](../tests/test_engines.py), [tests/test_engine_native.py](../tests/test_engine_native.py), [docs/decisions/evidence/i01/report.md](../docs/decisions/evidence/i01/report.md), [docs/decisions/evidence/i01-followup/report.md](../docs/decisions/evidence/i01-followup/report.md), [docs/decisions/evidence/i01-staging/report.md](../docs/decisions/evidence/i01-staging/report.md), [docs/decisions/evidence/i01-batch-contract/report.md](../docs/decisions/evidence/i01-batch-contract/report.md), [docs/decisions/0009-panel-session-engine.md](../docs/decisions/0009-panel-session-engine.md), [docs/decisions/evidence/i01-panels/report.md](../docs/decisions/evidence/i01-panels/report.md), [docs/decisions/evidence/i01-process-lifetime/report.md](../docs/decisions/evidence/i01-process-lifetime/report.md), [docs/decisions/evidence/i01-atomic-process-start/report.md](../docs/decisions/evidence/i01-atomic-process-start/report.md), [docs/decisions/evidence/i01-log-decoding/report.md](../docs/decisions/evidence/i01-log-decoding/report.md), [docs/decisions/evidence/i01-include-diagnostics/report.md](../docs/decisions/evidence/i01-include-diagnostics/report.md), [tests/test_input_path_confinement.py](../tests/test_input_path_confinement.py), [tests/test_queue_backpressure.py](../tests/test_queue_backpressure.py), [tests/test_queue_backpressure_native.py](../tests/test_queue_backpressure_native.py), [docs/decisions/evidence/i01-queue/report.md](../docs/decisions/evidence/i01-queue/report.md), [tests/test_native_include_budget.py](../tests/test_native_include_budget.py), [docs/decisions/evidence/i01-reference-budget/report.md](../docs/decisions/evidence/i01-reference-budget/report.md), [docs/decisions/evidence/i01-host-preparation/report.md](../docs/decisions/evidence/i01-host-preparation/report.md), [docs/decisions/evidence/i01-recovery-gate-review02/report.md](../docs/decisions/evidence/i01-recovery-gate-review02/report.md), [tests/test_recovery_fail_closed_review03.py](../tests/test_recovery_fail_closed_review03.py), [docs/decisions/evidence/i01-recovery-fail-closed-review03/report.md](../docs/decisions/evidence/i01-recovery-fail-closed-review03/report.md), [docs/decisions/evidence/i01-recovery-profile-refresh/report.md](../docs/decisions/evidence/i01-recovery-profile-refresh/report.md), [tests/test_sessions_workflows.py](../tests/test_sessions_workflows.py), [src/ls_prepost_mcp/keyword_staging.py](../src/ls_prepost_mcp/keyword_staging.py), [tests/test_keyword_native_snapshot.py](../tests/test_keyword_native_snapshot.py), [tests/test_keyword_native_snapshot_native.py](../tests/test_keyword_native_snapshot_native.py), [docs/decisions/evidence/i01-keyword-snapshot/report.md](../docs/decisions/evidence/i01-keyword-snapshot/report.md), [tests/test_keyword_preflight_access_point.py](../tests/test_keyword_preflight_access_point.py), [docs/decisions/evidence/i01-preflight-confinement-review02/report.md](../docs/decisions/evidence/i01-preflight-confinement-review02/report.md), [src/ls_prepost_mcp/domain/results/family.py](../src/ls_prepost_mcp/domain/results/family.py), [tests/test_result_family_confinement.py](../tests/test_result_family_confinement.py), [docs/decisions/evidence/i01-result-family/report.md](../docs/decisions/evidence/i01-result-family/report.md), [docs/decisions/evidence/p11-family-refresh/report.md](../docs/decisions/evidence/p11-family-refresh/report.md)

- 现有 5 个批处理调用方与 GUI 会话统一到 Engine.run(job) -> JobResult
- 删除 gui_session_action 中运行时替换 _native 的做法
- 批处理与会话使用同一套配置隔离与日志读取

### I02 语义合同 core/contracts.py

里程碑：M1

负责人：codex

状态：done；验证：L1

证据：[src/ls_prepost_mcp/core/contracts.py](../src/ls_prepost_mcp/core/contracts.py), [tests/test_core_contracts.py](../tests/test_core_contracts.py), [tests/test_workflow_gates.py](../tests/test_workflow_gates.py), [tests/test_reference_workflow.py](../tests/test_reference_workflow.py), [src/ls_prepost_mcp/field_contract_adapter.py](../src/ls_prepost_mcp/field_contract_adapter.py), [tests/test_field_contract_adapter.py](../tests/test_field_contract_adapter.py), [docs/decisions/evidence/i02-field-adapter/report.md](../docs/decisions/evidence/i02-field-adapter/report.md), [tests/test_required_checks_review02.py](../tests/test_required_checks_review02.py), [docs/decisions/evidence/i02-required-checks-review02/report.md](../docs/decisions/evidence/i02-required-checks-review02/report.md)

- ModelRef、Selector、FieldSpec、CurveSpec、JobResult、Artifact 以 pydantic 定义
- JobResult.status 只有 succeeded / failed / partial / unverified 四种
- 工作流门槛只读 JobResult

### I03 命令构建器与版本能力表

里程碑：M1

负责人：codex

状态：partial；验证：L2

证据：[src/ls_prepost_mcp/native/commands.py](../src/ls_prepost_mcp/native/commands.py), [src/ls_prepost_mcp/native/versions.py](../src/ls_prepost_mcp/native/versions.py), [tests/test_native_commands.py](../tests/test_native_commands.py), [tests/test_version_resources.py](../tests/test_version_resources.py), [docs/decisions/evidence/i03-version-resource/report.md](../docs/decisions/evidence/i03-version-resource/report.md), [docs/decisions/evidence/i03/report.md](../docs/decisions/evidence/i03/report.md), [docs/decisions/evidence/i03-paths/report.md](../docs/decisions/evidence/i03-paths/report.md), [docs/decisions/evidence/i03-command-path/report.md](../docs/decisions/evidence/i03-command-path/report.md), [tests/test_engine_native.py](../tests/test_engine_native.py)

- genselect / fringe / anim 等命令只在 native/commands.py 生成，有黄金输出测试
- 版本差异集中在能力表，src 其他位置不出现版本判断

### I04 原生回归框架 pytest -m native

里程碑：M1

负责人：codex

状态：partial；验证：待记录

证据：[docs/decisions/evidence/i04-reader-validation/report.md](../docs/decisions/evidence/i04-reader-validation/report.md), [docs/decisions/evidence/i04-current-public100/report.md](../docs/decisions/evidence/i04-current-public100/report.md), [tests/test_d3plot_time_validation.py](../tests/test_d3plot_time_validation.py), [docs/decisions/evidence/i04-diagnostics/report.md](../docs/decisions/evidence/i04-diagnostics/report.md), [docs/decisions/evidence/i04-public-matrix/report.md](../docs/decisions/evidence/i04-public-matrix/report.md), [docs/decisions/evidence/i04-public-matrix/cases.json](../docs/decisions/evidence/i04-public-matrix/cases.json), [docs/decisions/evidence/i04-public-matrix/source-diagnostics.json](../docs/decisions/evidence/i04-public-matrix/source-diagnostics.json), [docs/decisions/evidence/i04-public-matrix/solid-peak.json](../docs/decisions/evidence/i04-public-matrix/solid-peak.json), [docs/decisions/evidence/a10-engineering-workflows/report.md](../docs/decisions/evidence/a10-engineering-workflows/report.md), [docs/decisions/evidence/a10-engineering-workflows/part-peak.json](../docs/decisions/evidence/a10-engineering-workflows/part-peak.json), [tools/check_force_runs.py](../tools/check_force_runs.py), [tools/verify_macro_models.py](../tools/verify_macro_models.py), [tests/test_check_force_runs.py](../tests/test_check_force_runs.py), [examples/workflows/solid_peak_history.py](../examples/workflows/solid_peak_history.py), [tests/test_solid_peak_history.py](../tests/test_solid_peak_history.py), [tools/keyword_diagnostics.py](../tools/keyword_diagnostics.py), [tests/test_keyword_diagnostics.py](../tests/test_keyword_diagnostics.py), [tools/diagnose_public_corpus.py](../tools/diagnose_public_corpus.py), [tests/test_public_corpus_diagnostics.py](../tests/test_public_corpus_diagnostics.py), [docs/decisions/evidence/i04/report.md](../docs/decisions/evidence/i04/report.md), [docs/decisions/evidence/i04-window/report.md](../docs/decisions/evidence/i04-window/report.md), [docs/decisions/evidence/i04-identity/report.md](../docs/decisions/evidence/i04-identity/report.md), [docs/decisions/evidence/i04-public100-preflight/report.md](../docs/decisions/evidence/i04-public100-preflight/report.md), [tools/native_regression.py](../tools/native_regression.py), [tests/test_public_corpus_native.py](../tests/test_public_corpus_native.py), [tests/test_public_corpus_manifest.py](../tests/test_public_corpus_manifest.py), [tools/public_corpus_manifest.py](../tools/public_corpus_manifest.py), [tests/test_transform_roundtrip_native.py](../tests/test_transform_roundtrip_native.py), [tests/corpus/public_cases.json](../tests/corpus/public_cases.json), [tests/test_native_acceptance.py](../tests/test_native_acceptance.py), [tests/test_native_regression.py](../tests/test_native_regression.py), [tests/test_native_remote.py](../tests/test_native_remote.py), [tests/test_native_input_preconditions.py](../tests/test_native_input_preconditions.py)

- 补测从 M0 转入的 13 个 UU 远程格（4.13/4.10 的 runc 五通道共 10 格，以及两版本 nographics 原生宏和 4.13 会话原生宏共 3 格），记录执行、PNG、MP4 结果与用户确认的断开时间窗
- 55 个 tools/run_* 收编为 57 个带 marker 的 pytest 用例，共享 fixture
- 一条命令生成 Markdown 报告；私有语料通过环境变量启用

### I05 知识库索引

里程碑：M1

负责人：codex

状态：partial；验证：L1

证据：[src/ls_prepost_mcp/knowledge_index.py](../src/ls_prepost_mcp/knowledge_index.py), [tools/prepare_lspp_references.py](../tools/prepare_lspp_references.py), [tests/test_prepare_lspp_references.py](../tests/test_prepare_lspp_references.py), [docs/decisions/evidence/i05-official-references/report.md](../docs/decisions/evidence/i05-official-references/report.md), [src/ls_prepost_mcp/keyword_documentation.py](../src/ls_prepost_mcp/keyword_documentation.py), [src/ls_prepost_mcp/data/keyword_fieldless_review.json](../src/ls_prepost_mcp/data/keyword_fieldless_review.json), [tools/build_knowledge_index.py](../tools/build_knowledge_index.py), [tests/test_knowledge_index.py](../tests/test_knowledge_index.py), [tests/test_keyword_index_coverage.py](../tests/test_keyword_index_coverage.py), [docs/decisions/evidence/i05-catalog/report.md](../docs/decisions/evidence/i05-catalog/report.md), [docs/decisions/evidence/i05-catalog/fieldless-review.json](../docs/decisions/evidence/i05-catalog/fieldless-review.json), [docs/decisions/evidence/i05-api-identifiers/report.md](../docs/decisions/evidence/i05-api-identifiers/report.md), [tests/test_knowledge_diagnostics.py](../tests/test_knowledge_diagnostics.py), [docs/decisions/evidence/i05-zero-hit-diagnostics/report.md](../docs/decisions/evidence/i05-zero-hit-diagnostics/report.md)

- 命令表、Scripting API、关键字定义、用户指南章节、配方、KNOWN_ISSUES 建立索引
- 公开部分可入仓库；私有课程资料的索引在仓库外

### I06 文档生成

里程碑：M0

负责人：codex

- tools/gen_docs.py 由 tasks.yaml 与 registry 生成 TASKS.md、TOOLS.md、COMPATIBILITY.md、README 能力表
- CI 检查生成物与源数据一致

### I07 raw-preserving 关键字引擎

里程碑：M3

负责人：codex

集成约束：Claude 在 claude/keyword-engine 开发，M3 经 PR 合入 main；代码在 src/ls_prepost_mcp/domain/model/，目标工具在 model_target_tools.py。

状态：done；验证：L1

证据：[docs/decisions/evidence/p02-typed-matching/report.md](../docs/decisions/evidence/p02-typed-matching/report.md), [src/ls_prepost_mcp/domain/model/matching.py](../src/ls_prepost_mcp/domain/model/matching.py), [tests/test_model_typed_compare.py](../tests/test_model_typed_compare.py), [src/ls_prepost_mcp/domain/model/deck.py](../src/ls_prepost_mcp/domain/model/deck.py), [tests/test_keyword_engine.py](../tests/test_keyword_engine.py), [tests/test_keyword_engine_formats.py](../tests/test_keyword_engine_formats.py), [tests/test_keyword_engine_parameters.py](../tests/test_keyword_engine_parameters.py), [tests/test_keyword_engine_long.py](../tests/test_keyword_engine_long.py)

- 按块解析、Include / INCLUDE_PATH / PARAMETER 树、定点写回、字节级往返测试
- 字段宽度取自关键字定义，不硬编码

### I08 工具迁移与别名

里程碑：M1

状态：done；验证：L1

证据：[docs/decisions/evidence/a10-engineering-workflows/report.md](../docs/decisions/evidence/a10-engineering-workflows/report.md), [src/ls_prepost_mcp/operation_registry.py](../src/ls_prepost_mcp/operation_registry.py), [src/ls_prepost_mcp/data/operations.json](../src/ls_prepost_mcp/data/operations.json), [tests/test_operation_registry.py](../tests/test_operation_registry.py), [tests/test_migration_discovery_metadata.py](../tests/test_migration_discovery_metadata.py), [tests/test_migration_discovery_evidence.py](../tests/test_migration_discovery_evidence.py), [docs/decisions/evidence/i08-client-migration/report.md](../docs/decisions/evidence/i08-client-migration/report.md), [docs/decisions/evidence/i08-render-fringe/report.md](../docs/decisions/evidence/i08-render-fringe/report.md), [pyproject.toml](../pyproject.toml)

- 全部现有工具逐一映射到 T1 工具 / 配方 / 别名 / 废弃
- 旧名作为别名保留至 v0.6；registry 生成 TOOLS.md

### I09 Agent 场景评测 L3

里程碑：M2-M4

负责人：codex

状态：partial；验证：L1

证据：[tools/run_l3.py](../tools/run_l3.py), [tests/test_l3_harness.py](../tests/test_l3_harness.py), [docs/decisions/evidence/i09/report.md](../docs/decisions/evidence/i09/report.md), [tools/l3/post_checks.py](../tools/l3/post_checks.py), [tools/l3/post_fixtures.py](../tools/l3/post_fixtures.py), [tests/test_l3_post_harness.py](../tests/test_l3_post_harness.py), [tests/test_l3_post_contract.py](../tests/test_l3_post_contract.py), [tests/test_l3_post_runtime.py](../tests/test_l3_post_runtime.py), [tests/test_l3_post_evidence.py](../tests/test_l3_post_evidence.py), [tools/l3/auto_checks.py](../tools/l3/auto_checks.py), [tests/test_l3_auto.py](../tests/test_l3_auto.py), [tests/test_l3_auto_evidence.py](../tests/test_l3_auto_evidence.py), [docs/decisions/evidence/i09-automation/report.md](../docs/decisions/evidence/i09-automation/report.md), [docs/decisions/evidence/i09-automation-refresh/report.md](../docs/decisions/evidence/i09-automation-refresh/report.md), [tests/l3/scenarios/auto/auto01_macro_preparation.yaml](../tests/l3/scenarios/auto/auto01_macro_preparation.yaml), [tests/l3/scenarios/auto/auto02_parameterize_recording.yaml](../tests/l3/scenarios/auto/auto02_parameterize_recording.yaml), [tests/l3/scenarios/auto/auto03_impulse_gates.yaml](../tests/l3/scenarios/auto/auto03_impulse_gates.yaml), [tests/l3/scenarios/auto/auto04_tensile_sweep.yaml](../tests/l3/scenarios/auto/auto04_tensile_sweep.yaml), [docs/decisions/evidence/i09-current.json](../docs/decisions/evidence/i09-current.json), [docs/decisions/evidence/i09-postprocessing/report.md](../docs/decisions/evidence/i09-postprocessing/report.md), [docs/decisions/evidence/i09-spc-native-refresh/report.md](../docs/decisions/evidence/i09-spc-native-refresh/report.md), [docs/decisions/evidence/i09-rbdout-refresh/report.md](../docs/decisions/evidence/i09-rbdout-refresh/report.md), [docs/decisions/evidence/i09-nodout-rotation-refresh/report.md](../docs/decisions/evidence/i09-nodout-rotation-refresh/report.md), [docs/decisions/evidence/i09-pr151-recovery-refresh/report.md](../docs/decisions/evidence/i09-pr151-recovery-refresh/report.md), [docs/decisions/evidence/i09-include-compatibility-refresh/report.md](../docs/decisions/evidence/i09-include-compatibility-refresh/report.md), [docs/decisions/evidence/i09-force-history-refresh/report.md](../docs/decisions/evidence/i09-force-history-refresh/report.md), [docs/decisions/evidence/i09-macro-picks-refresh/report.md](../docs/decisions/evidence/i09-macro-picks-refresh/report.md), [docs/decisions/evidence/i09-workflow-plans-refresh/report.md](../docs/decisions/evidence/i09-workflow-plans-refresh/report.md), [docs/decisions/evidence/i09-nodal-averaging-refresh/report.md](../docs/decisions/evidence/i09-nodal-averaging-refresh/report.md)

- 20 道自然语言任务（后处理 8、前处理 8、自动化 4），Claude 与 Codex 各跑一遍
- 记录成功率、工具调用次数、失败原因

### I10 执行通道实验与决策

里程碑：M0

状态：done；验证：L2

证据：[docs/decisions/0001-session-transport.md](../docs/decisions/0001-session-transport.md), [docs/decisions/0001-experiment-evidence.json](../docs/decisions/0001-experiment-evidence.json), [tools/experiments/run_remote_probe.py](../tools/experiments/run_remote_probe.py)

- E1-E5 实验记录（见评审方案 4.4）
- 通道矩阵：5 个通道 × (runc= / c= -nographics / session) × 是否可渲染 × 锁屏下是否可用
- ADR：会话传输方式的决定

### I11 回归语料清单

里程碑：M0

- tests/corpus/manifest.yaml 仅登记公开语料 ID 与相对统一根目录的路径；来源 URL、许可、SHA256、特征从外部 public-keyword/manifest.json 和 public-results/manifest.json 读取，覆盖任务由本文件 corpus 引用关联
- LSPP_CORPUS_DIR 指向包含 public-keyword、public-results、local-book 的统一根目录；local-book 作为受限语料只登记 ID 和相对路径，内容及派生数据不提交、不公开；私有 fangzhen/deployed_wings 仍仅登记 ID
- 必备语料：include_contact（含 Include 与接触的 keyword）、shell_d3plot、solid_d3plot、binout_forces（含 RCFORC/SECFORC）、mpp_binout、large_private
- 找不到公开语料的项明确标为缺口
