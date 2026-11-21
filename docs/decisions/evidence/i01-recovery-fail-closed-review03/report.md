# I01 宿主面板失败恢复：保留存活进程请求

当前安全修复由干净提交 `70aa9bc2efaca351b834bd132ca83ee1e82474e7` 执行验证。I01 仍为 **partial / L1**，不改变任务验收、里程碑或发布状态。完整 733 文件执行快照 SHA-256 为 `95e201fb34e37eace28514db682ba3bb1847bdd271f90597013bead46a313297`；本次整理开始、结束均复核相同源码及干净工作树。产品、测试的 Git blob、工作树原始字节及 LF 字节身份见 [evidence.json](evidence.json)。

关联的 host-preparation 失败记录存在且原拥有进程仍存活时，恢复始终返回 `blocked`，保留 `active_request`、可信检查点及原始失败记录，模型保持 uncertain/dirty、`requires_host_validation=true`。恢复路径不调用 Win32，不派发或重放命令，也不隐式关闭、重开或推进模型身份。诊断保留 `host_error`，另给 `NativeCompletionUnconfirmed` 和可检查的 reason。`dispatch_submitted=false` 指后续原生命令/回读请求未派发，不表示此前没有执行面板 Apply。原拥有进程已退出时，才允许终结该失败请求。

| 当前验证 | 实际结果 | 范围 |
|---|---|---|
| 独立三项回归，同一测试 SHA | clean a1f9c196（树与 main 3fb2a8bc 相同）及 clean 旧 PR 4a6db68 各 2 failed / 1 passed | 两项暴露 live 请求误释放或不必要的 Win32 交互；退出进程控制项通过。实际执行提交不冒写为 3fb2a8bc |
| 新 clean 70aa9bc 窄相关套件 | 78 passed / 1 skipped，13.49 秒 | 无 Native/GUI；原生测试正常跳过，完整源码身份前后相同 |
| Ruff | 相关产品与测试通过 | 无缓存运行；代码提交前检查，不冒称独立外部审阅 |
| 4.13 真实 owned GUI | 1 passed，25.71 秒 | 一次执行，无重试；两个自有会话均退出，结束进程清单无原生残留 |

GUI 使用自有四节点、一壳单元模型及已有初始化配置的私有副本。测试通过真实 Renumber 面板发送 Apply，实际 BM_CLICK 返回后注入宿主异常，验证恢复仍 blocked、请求和原始失败记录保留、检查点字节不变；随后显式关闭该自有会话且确认原进程身份退出，在新会话重开可信检查点并逐项核对节点、单元和部件身份。测试不替代 Renumber 全功能验收，也未在恢复时读取不确定模型。

可执行文件为 `lsprepost4.13.exe`、版本族 4.13，SHA-256 `ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414`。源码、可执行文件及私有配置前后身份相同；Roaming/Local 的 LSTC 全局偏好仅被动读取指纹，前后相同。这是本次观察结果，不宣称全局写入隔离已经获证。没有更改或恢复用户全局配置。

**`busy_apply_observed=false`。** 注入点位于真实 Apply 调用返回之后，不是 Apply 正在执行的时段。WM_NULL 的响应不能证明 Apply 或后台模型工作已停止；现有实现没有可认证的 live quiescence/完成握手。因此安全修复对全部存活宿主失败强拒绝，以阻止新命令交错；自动恢复存活会话和真正 Apply-busy 时序验证仍是明确缺口。显式 owned close 后新进程重开可信检查点是本次已验证的恢复路线。

| 历史记录 | 保留方式 |
|---|---|
| 原 34221ef 的 75 passed / 1 skipped 与旧 PR 4a6db68 的响应探测方案 | 原 `i01-recovery-gate-review02` evidence/report 字节及哈希保留；不重绑为本次原生结果 |
| 提交前 78 passed / 1 skipped | 保留为 merge 36dbebb 后 dirty 工作树结果；测试运行期间曾调整原生测试 import 排序。不能冒称 clean 70aa9bc；本次另有干净头新运行 |
| 首轮相关套件 77 passed / 1 failed | 原始输出保留；失败来自仍按旧语义读取 recovery.json 的断言，修正后重新验证，不能算当前通过证据 |

原始日志、controller 前后快照、两份 session 身份和原生 verified/report 留在私有任务证据中，本可移交摘要仅登记哈希与必要的脱敏事实，不包含私有绝对路径、模型数据行或厂商资料。I09 等其他 current 证据由对应真实复验单独登记，本报告不替换它们。整理结束复核源码仍为上述实际干净提交与 733 文件快照。
