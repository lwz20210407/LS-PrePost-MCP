# 4.14 注册前的关键字读写验证

在 Windows 上用 LS-PrePost 2027 R1 验证 I03、I04 和 P11。**单文件壳网格读写通过，带变换的共享 INCLUDE 另存失败。** 这是提交 `c2c26ff3e1dbb299c0ad536a7e4790727daa1249` 的历史基线。该版本的能力表允许尝试批处理，`policy=best_effort`、`runtime_verified=false`。两种 stdio 入口都没有请求原生会话。没有测试求解、云图或 GUI。

[观测摘要](observations.json)保留干净源码快照、独立客户端、暂存桥接代码、可执行文件和模型的 SHA256，以及 24 个原生进程和 9 个保存操作的作业标识、状态及清单摘要。实际运行文件资源为 `4.14.0.1`，程序每次输出的版本行均为 `2027 R1 (v4.14) - 06Nov2026`。两者能核对主次版本，输出行本身不能证明补丁号。每次均用 `c=` 和 `-nographics`，独立复制配置，保留源配置。脚本、日志、模型、配置和本机路径等原始作业材料留在仓库外。

## 在本机复现单文件验证

按[安装说明](../../../INSTALL.md)准备含模型解析依赖的 Python 环境和已初始化的可信可执行文件。使用[点焊示例](https://lsdyna.synopsys.com/spotweld-iii/)的 `plates.spot.k`，从[公开输入清单](../a08-part-sets/models.json)核对 `spotweld-iii` 的压缩包及成员 SHA256。另一个便于试用的输入是仓库内的[单片壳](../../../../examples/native/macro_pick/plate.k)，省略 `--model` 即可使用。

在仓库根目录运行[客户端](../../../../examples/workflows/keyword_compatibility.py)。PowerShell 的 `$exe` 和 `$model` 分别指定程序与输入文件的绝对路径，`$out` 是安装目录外的独立工作目录。各子目录必须尚不存在。如需指定已有配置，附加 `--config-source` 并提供匹配的 `lsppconf`。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
foreach ($profile in 'compact','full') {
    python -m examples.workflows.keyword_compatibility --profile $profile --model "$model" --executable "$exe" --output "$out/preview-$profile"
    if ($LASTEXITCODE -ne 0) { throw "Metadata check failed" }
}
```

预检用 MCP `list_installations` 读取指定程序的能力和版本信息，并检查模型。它不会启动 LS-PrePost。查看每个输出目录的 `compatibility.json`。两份预检都没有作业，`headless_status` 保持 `unverified`。文件资源识别不提供发行签名或授权验证。确认安装和许可可用后，按需显式运行以下原生验证。

```powershell
foreach ($profile in 'compact','full') {
    python -m examples.workflows.keyword_compatibility --profile $profile --model "$model" --executable "$exe" --output "$out/flat-$profile" --run-native
    if ($LASTEXITCODE -ne 0) { throw "Native check failed" }
}
```

每个入口通过 `run_on_version` 分别启动四个进程，依次读取原始节点、导出关键字、重开导出件、读取导出件节点。程序核对执行文件、配置、输入副本、进程参数、引擎回执和产物。主机将两份文件按节点和单元用户 ID 对齐，核对参考坐标、壳部件及四角点顺序。实际两组 70 节点、48 壳、部件 1 和 2 完全一致。所有坐标最大绝对差为零，保留原模型单位。两组导出的文件字节差异仅为第二行创建时间。

客户端限于单文件普通壳模型，最多 10,000 个节点和 64 MiB。坐标容差为绝对值 `1e-8`、相对值 `5e-6`。应只传入可信输入。成功时才会给出 `verified_flat_shell_roundtrip`。结论只涵盖这些网格属性，材料、约束、接触和其他卡片的物理等价性仍需专门核对。运行异常时检查独立工作目录的作业清单，不能仅凭进程退出码判定成功。

## 单独核验 INCLUDE

沿用[共享壳板变换基准](../i04-transform-batch/report.md)和现有原生测试。使用新的输出目录，串行执行。

```powershell
python -m pytest -p no:cacheprovider -q --tb=short --run-native --native-strict --native-executable "$exe" --native-output "$out/tree" tests/test_transform_roundtrip_native.py tests/test_transform_stdio_native.py tests/test_transform_fault_native.py
```

该次 pytest 返回 1，共 2 项通过、7 项失败。16 个原生进程都返回零，仍有 8 个保存前读数异常，其中一个与重复截面诊断同时出现。

| 场景 | 测试结果 | 最后可核对的事实 |
|---|---|---|
| 普通 INCLUDE | 通过 | 主文件和子文件保留相对关系。重开前后均为 4 节点、1 单元，坐标与基准完全一致。 |
| 重复截面 | 通过 | 返回预期的 SECTION 1 重复诊断并拒绝另存。底层响应还记录了相同的单元 ID 读取异常。 |
| 自由格式、定宽格式 | 2 失败 | 保存前检查失败，无保存产物。 |
| 共享壳板变换 | 失败 | 独立 SCL 读到 8 个节点。普通查询读到 2 单元、部件 301 和 601。按节点 ID 核对平移及旋转，最大绝对坐标差约为 1.19 × 10⁻⁷。保存前检查失败。 |
| stdio full、compact | 2 失败 | 两种入口均在保存前失败。 |
| 坐标漂移、连接顺序漂移 | 2 失败 | 未进入重开阶段，未执行注入，不能用此次拒绝证明能识别漂移。 |

7 个失败案例都在 `scoped_mesh_state` 的 `get("element_ids", type=kind)` 收到 `SystemError`，消息为 `<built-in function get_data> returned NULL without setting an exception`。已有日志不能确认具体单元类型或异常是否来自空域。未对空数组、数量或类型做任何兜底。

[离线用例](../../../../tests/test_keyword_compatibility.py)覆盖版本冲突、假文件名、参考节点身份、缺漏和非有限坐标、连接及部件差异。[历史摘要校验](../../../../tests/test_keyword_compatibility_evidence.py)锁定实际成功与失败的分类，后续版本变动应另存新证据。
