# P06 接触问题复验

本次按审查编号保留 20 组问题的复现条件、实际结果和适用边界。D62 为 `426616d8770b2c9db0ccd2f9e13104891230b436`。两种 MCP 配置均使用 stdio。本次未启动 LS-PrePost 或求解器。原生观察来自前期串行作业，每份记录保留实际来源。这里没有改变任务验收状态。

[观测数据](observations.json) 含源码摘要、请求、原始回执摘要、反例和原生作业标识。[复核测试](../../../../tests/test_contact_review_replay.py) 对照 Git 原件，重建几何输入并校验下列结果。可从仓库根目录执行 `python -m pytest -q tests/test_contact_review_replay.py`。另对观测中 `tests.passed` 列出的 23 个测试文件执行 `-m "not native"`，447 项通过，1 项未选入。

## 逐组观察

| 编号 | 复现与结果 | 适用边界或复核位置 |
|---|---|---|
| P0-1 | compact 把 `native_contact` 和 `contact_geometry` 错放在顶层，或误放 `dry_run`，均收到 MCP 错误，新增作业为 0。 | `stdio.current.compact` 的 extra 和 dry。未把参数错误算作完成检查。 |
| P0-2 | 只在反向存在穿透的例子沿 X 平移 −0.3 后，正反向从 0/2 变成 0/4。写候选成功，但检查失败且仍有穿透。 | `adversarial.correction.reverse`。对照 supported 从 9/1 变为 0/0。 |
| P0-3 | 沿 Z 平移 500 后两实心块分离，双向从 9/1 变为 0/0。 | `separated`。仅对全实心、可证明在包围盒外的节点作排除，未知近场不作零穿透结论。 |
| P0-4 | 密集例共 265 行，正反向为 144/121，内联仅 100 行。核对完整导出后，显式修正使两向均归零。 | `correction`。保留 4.13 最初的深度精确比较失败，详见下文。 |
| P0-5 | 任一侧类型 6 均按豁免集取补集。原例排除远场后仍有共享节点，标为未评估。再排除自身后，交换两侧均检出 4 个节点。 | `adversarial.geometry` 的 original6、correct6 和 slave6。 |
| P0-6 | `*SET_PART_ADD` 的子集合号与另一个 Part 同号，仍按集合展开并检出 4 个节点。开放段投影在边界外、边上和面内时分别检出 0、1、1。 | partADD、outside、edge 和 inside。开放面结果只作几何筛查。 |
| P0-7 | 段的节点号 999 未定义和 −1 非法各自给出未评估原因，均未抛出数组越界。 | missing 和 negative。完成度为假，计数为空。 |
| P0-8 | 布尔数值、错误身份、非法面类型和错误目标均有负例。旧引用工具遗漏实际错误，修正后和 `check_model` 逐案交叉核对。 | `test_contact_definition_guards.py`、`test_contact_target_identities.py` 和下文的引用核对。 |
| P1-1 | 历史输出覆盖科学计数、较大深度、接近输出分辨率、间隙和超长向量。保留原生小量打印差异。 | `archived_formats` 和 `test_contact_check_numeric_formats.py`。仅解析成功不表明与解析几何值相等。 |
| P1-2 | 五种创建配方通过带源摘要的 `contact:` 引用执行，双档各验证 33 个合法建卡组合及 16 个拒绝。 | `recipe_links`。单面自动接触、偏置绑定接触、混合面、壳、多接触和 INCLUDE 组合未由本次原生检查覆盖。 |
| P1-3 | 显式零默认值、三角段、编号和侵蚀选项各有预检。CID 为 0 的创建成功，无法可靠绑定此编号的原生路径在启动前拒绝。 | `test_contact_check_options.py`、`test_contact_check_numeric_formats.py` 及历史 cidzero。合法建卡范围大于原生识别范围。 |
| P1-4 | 三个侵蚀开关的越界值、非法标题、重复正 CID、错误盒约束均拒绝。 | `test_contact_option_inputs.py` 和 `test_contact_edit_metadata.py`。不支持的可选卡字段如 `soft` 仍拒绝。 |
| P1-5 | 非对象 params、值为 null 的未知字段、错拼阈值均拒绝。旧变换误收接触参数或错拼的平面公差，双档重放仅保留失败作业，未生成模型。 | `adversarial.create` 和 `stdio.current` 的 threshold、move、plane。 |
| P1-6 | SAST 偏移、未知关键词、反转实体、无法保存的微小位移均拒绝。输出别名另在库层检查。 | `adversarial.correction` 的 offset、unknown、inverted、micro 及 `test_save_as_output_aliases.py`。 |
| P1-7 | 旧 full 兼容工具静默接收 `native_contact`，compact 已拒绝。复测两档都拒绝，新增作业为 0。 | `stdio.current` 的 legacy。旧 schema 与已声明参数的转换规则保留，运行时收紧未知参数。 |
| P2-1 | 26 份旧检查结果经当前入口合成，逐份全字段相等，仅去除误列的未执行接触检查。 | `correction.replayed`。仍列出尚未执行的关键字检查和求解器验证。这里注入的是存档配方响应。 |
| P2-2 | 内联建集失败时恢复此前修改，显式指定的 file 同时用于依赖集合和接触卡。 | `test_contact_include_transaction.py`。 |
| P2-3 | 单面模型旧检查漏报面信息，两档现均返回 SSID 为 2、SSTYP 为 3。 | `stdio.current` 的 single 和 `test_contact_inspection_sides.py`。 |
| P2-4 | 旧作业交付的两个文件都叫 before.k。现在主作业交付 before.k 与 after.k，角色、摘要与检查输入一致。 | `stdio.current` 的 normal 及 `correction.host`。保留子作业原始路径。 |
| P2-5 | 两档各 57 次请求。五种创建配方可显式发现，过期摘要和错配不产生作业。精确检索裸名及物理关键词不再误配原生检查。 | `recipe_links.search` 和 `test_contact_creation_discovery.py`。创建候选须启用 `include_candidates`，没有据此推断所有手册或外部客户端已更新。 |

## 引用与写入

每档用 14 个独立模型分别调用 `validate_model_references` 和 `check_model`，共 56 次。旧样本中 9 个确定的错误和 1 个未覆盖分支曾被当作有效。原输入不变，另加尾列节点号和缺少子集合两个反例。新样本每档检出 11 个错误，2 个对照通过。最后一个分支未获支持，旧引用工具返回 `valid_within_scope=false`，错误数为 0，`check_model` 同时返回 `ok=true`、`complete=false`。此时不能推断引用完整。

每档对 33 个已建卡模型再分别调用这两个入口，合计 132 次。每个模型都有一张被完整识别的接触卡。相同输入的两档 SHA-256 一致。前期两份未单独保存执行上下文的负样本仅作问题复现依据，见 `original_unpinned` 和 `prior_only`。它们不提供原生或版本兼容证明。

## 原生记录与离线回放

- 格式样本实际来源为 D57 的 `2b639faf`，本表只含安装标签 4.10、4.13、4.14。每个标签保留 11 个原生执行标识、对应准备作业和清单摘要，另有 CID 为 0 的预检拒绝。4.10 文件版本字段为 4.10.0.1，固定资源却为 4.9.0.1。三组均未获取运行时版本确认，不能据此认证具体补丁级版本。
- 名义深度 0.00000005 的原生最大值为 0.00000995。密集样本解析几何深度为 0.125，原生值为 0.12499。后者曾触发 4.13 的精确比较失败，仍记录在 `correction.initial_assertion`。节点匹配检查保留这两种不同的数值来源。
- 修正回放使用 D59 的 `648be4db`。小模型五个安装标签的两种配置各有前后检查，密集模型取 4.10 full、4.13 full、4.14 compact。13 对报告共绑定 39 个历史原生作业。小模型与后两组密集模型可对照 `2bb9f809` 的历史文件，4.10 密集例单独保留原始审核摘要。
- D62 重新通过 stdio 对两套输入分别执行两种配置的主机修正，显式关闭原生。小例移动 27 个节点，密集例移动 288 个，修正前后文件逐字节匹配相应历史输入。检查组合的回放在禁止启动进程的环境中读取历史配方响应，未作为新原生执行计数。
