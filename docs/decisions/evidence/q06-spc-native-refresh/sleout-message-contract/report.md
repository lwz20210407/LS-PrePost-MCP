# Q06 SLEOUT：诊断测试合同更新后的六个默认 host 来源刷新

状态 partial / L1。当前仅六个新 host 导出；没有 Native、求解器、GUI 或其他数据库重放。

实际干净提交 `c65f7a51c458448fffaaf166f004ff5cfc93405e`，完整 717 文件快照 `cb8b5ed52e379ecf14906272b3674e967e6a1edbbe36a82214a480784bffbdee`。
本提交只更新 SLEOUT 单测对不支持 native_check 的诊断断言：检查 native_check、supports explicit ASCII、
RCFORC/SECFORC/SPCFORC，明确 SLEOUT 不在支持列表；failed、空 artifacts、ASCII backend 和创建前拒绝断言保留。
生产报错文本、reader/wrapper/scanner、数学和数值未改。三项产品身份与此前 ff515 实际运行完全相同；四项测试/工具来源绑定新提交。

| 范围 | 实际提交 | 来源数 / host / 曲线 / 比较值 | 当前 / 历史 |
| --- | --- | --- | --- |
| 仅本次 SLEOUT | `c65f7a51c458448fffaaf166f004ff5cfc93405e` | 2 / 6 / 6 / 14490 | 当前 |
| 原默认读取联合捕获 | `ff5154421011c60aaa9c642ce1d155f6d2f5f778` | 原批 74 host，其中 SLEOUT 6 host / 14490 值 | 历史，原来源与数字保留 |
| SPCFORC Native 与 I09 | 原各自实际提交 | 本次未重跑 | 原证据身份和范围不变 |

不能把新六个 UUID 与原 74 批数字相加后当成同一次捕获，也不能把原记录改标为新提交。

| 既有登记源 | 帧 | 接口数 | 三分量比较值 | 非零值 |
| --- | ---: | ---: | ---: | ---: |
| result.jascott4427__PILLARS-LSDyna.Bolt_B_Explicit | 1001 | 3 | 9009 | 3868 |
| result.praveenvenky110395__LS-DYNA-Crimping-Simulation.results | 261 | 7 | 5481 | 2889 |

六个生产 Service 作业均成功，UUID 全新且各自绑定输入 SHA、具名分量、完整 CSV 与清单；
三列 side_a_energy、side_b_energy、frictional_energy 共 14490 值逐值精确等于独立原文扫描，6757 个非零值。
原始 slave/master 或 surfa/surfb/frictional 标签保留；接口 ID 不认证为 keyword CID/UI 映射。
raw/unmasked，删除有效性 unknown，没有 alive mask；单位仅声明，不转换或认证守恒。

捕获前后完整源码、两个原件完整 SHA/stat/namespace/catalog、复制的私有支持脚本均相同。
两个 checkpoint 各三项检查与三项最终守卫全部通过。子进程明确拒绝 Service._native、native_results.run_batch、
runner.run_batch、BatchEngine.run，实际零次入口尝试；这是同一 host Python 内的入口守卫，不声称 OS 全进程监控。
第一次意外失败即停；本次首次执行成功，没有重试。原件、CSV、目录清单和完整日志均保留私有。

## 可移植复跑命令

从独立干净 checkout 执行，使用已有项目环境、既有只读登记语料和仓库外的新输出；不下载或复制语料。
以下命令只复跑 SLEOUT 六个默认 host 作业；私有捕获 wrapper 的源码/输入/四入口拒绝守卫以其脚本 SHA 单独归档，
不能声称下列裸 CLI 自动等价于整套私有来源守卫。

```powershell
$env:PYTHONPATH = "<worktree>/src;<worktree>"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONOPTIMIZE = "0"
$env:PYTEST_ADDOPTS = ""
$env:LSPP_CORPUS_DIR = "<existing-registered-corpus>"
$env:TEMP = "<owned-existing-private-temp>"
$env:TMP = $env:TEMP
python -B tools/verify_ascii_sleout_corpus.py --corpus "$env:LSPP_CORPUS_DIR" --output "<fresh-private-parent>/sleout"
python -B -m pytest tests/test_ascii_sleout_database.py tests/test_ascii_sleout_parser.py tests/test_ascii_sleout_corpus.py -k "not registered_sleout_all_three_energy_columns" --basetemp "<fresh-private-parent>/unit" -p no:cacheprovider -q
```

实际旧 f9 断言产生 1 failed / 4 passed / 13 deselected；修改后相关本地 101 passed / 2 registered cases deselected。
相关本地单测在提交前与已提交测试字节相同的工作树执行；六个公共文件生产导出另在上述干净新提交实际执行。
两个登记 pytest 用例未再跑，避免另造重复六个 host。完整 CI 由 Root 后续执行，不在这里提前宣称。

原始新捕获 proof SHA256：`505f6af750e4219261efd279e669345dcd323362e9a1b1421384bfbc0dc1d90b`。
实际 verifier report SHA256：`8c4c2beaa609a8fd6105a976ddce92d68593384f7729dbca916cdd36842ccba8`；与历史数字相同是独立重放输出相同，不是旧作业复用。
原 SLEOUT ff515 记录、联合 74-host 捕获和此前历史/审计字节与 SHA 保留，不能据本次测试断言更新扩大任务状态或 Native 支持。
