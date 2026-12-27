# G01 视图控制覆盖矩阵

`set_view` 是 G01 目标工具，返回 JobResult/v1。实现见 `src/ls_prepost_mcp/view_tools.py` 和 `src/ls_prepost_mcp/view_state.py`；旧入口 `set_gui_display` 保持原签名和行为至 v0.6。

## 语义

- 命令顺序：标准视图 → 投影 → 全局 X/Y/Z 增量旋转 → fit（`ac`）→ 绝对 zoom → 绝对 pan，复用 `gui_controls.camera_commands` 的类型和边界（zoom 0.01..100，pan ±100，角度 ±360）。
- `zoom_scale` 是原生绝对缩放，不是倍数；"放大 2 倍"必须给出绝对值。`pan_xy` 是原生视图偏移，不是模型长度。
- 只有显式标准视图和投影的请求标记为 `replayable`；fit 依赖当前显示内容，标记为 `content_dependent`。
- `context=session` 只使用已存在的会话，经既有 `gui_display` 路由下发，从不启动会话。返回 `camera_state=applied_unverified`：没有相机矩阵读回。
- `context=batch` 默认只生成经审阅的 cfile/PNG 程序（`prepare_native_program`），不启动原生进程，结果为 `unverified`/`preparation`。显式 `execute=True` 时经既有 `execute_native_program` 以 `graphics=False`、`c= -nographics` 启动一个独立进程（从不启动 GUI 或会话），要求执行成功、恰好一份通过校验的 PNG、暂存输入哈希等于准备时的模型哈希，否则 `failed` 且不保存预设；成功为 `succeeded`/`execution`，`camera_state=applied_unverified`。每次批处理都是新进程，视图从打开的模型开始，不承接前一次调用。
- 命名预设（`ViewPreset/v1`）只保存可重放请求，`kind=request_preset`、`native_camera_captured=false`。会话绑定到会话 ID 和模型代次。批处理绑定到模型字节，有安装时还对整个可执行文件计算 SHA-256。预设原子创建，名称大小写不敏感，不覆盖已有文件。损坏、改写、模式版本或绑定变化均拒绝。
- 批处理可用 `center_on` 对单文件 K 模型的 1 至 16 个已定义部件取景。要求参考构型、平行投影、无平移，每个目标都有壳或实体单元。先解析 `Selector`，再用 `m` 临时显示目标，执行一次 `ac`，用 `pall` 恢复全部部件。其他部件可能挡住目标。恢复命名预设时按相同模型字节重新解析选区，核对编号和命令。已有 GUI 会话和 d3plot 不执行这组命令。
- 像素一致性：`compare_png_pixels` 对解码后的 RGBA 做逐像素零容差比较，同时记录文件和像素哈希；尺寸不同或非 PNG 不判一致。

## 验收格

提交 `5dc6dfc` 对五个安装版本逐一保存预设，再分别尝试五次恢复。[25 组主机检查](preset-builds.json)中，5 组同版本恢复成功，20 组跨版本均被拒绝。检查只生成待执行程序。此前通用作业指纹对超过 64 MiB 的可执行文件只保留大小和时间，预设中的摘要为空。回归用例在文件大小和修改时间不变的情况下改写最后一个字节，确认无法恢复旧预设。离线创建或旧版生成的空摘要预设不能直接在有安装的环境中恢复，可用原请求和新名称重新保存。

| 验收项 | 离线（L1） | headless 4.13（批处理） | GUI 会话 | 状态 |
|---|---|---|---|---|
| 标准视图 | 命令/顺序/拒绝 | front、isometric 执行成功，PNG 可重复 | 待实测 | headless 已执行；无相机读回 |
| 缩放、平移 | 绝对语义与边界 | zoom 2、pan 0.1 -0.05 执行成功，PNG 可重复；top+zoom 0.5 产生不同画面 | 同上 | headless 已执行；无相机读回 |
| 绕轴旋转 | X→Y→Z 顺序 | rx 15、rz -30 执行成功，PNG 可重复 | 同上 | headless 已执行；无相机读回 |
| fit | `ac` 位置，content_dependent | isometric/perspective 后 `ac` 可重复，但画面仍有部件超出边框 | 同上 | 可重复；fit 是否框住全部内容未证实 |
| 居中到 Selector | 部件、集合、布尔组合、空选区和身份核对 | 部件 3 与部件 1 分别居中 | 未执行 | 五版已核对单部件正视图 |
| 命名视图保存 / 恢复 | 请求预设的身份、碰撞、损坏、绑定 | 预设 save→扰动→restore，restore 与 save 0 差异像素 | 待实测 | 保存的是请求参数，原生相机状态未读回 |
| 两次出图像素一致 | 零容差比较器 | A、B 各两次独立进程 0 差异像素 | 待实测 | headless 批处理已满足；会话未测 |

## 平行投影下的部件取景

```json
{"model":"solids.k","view":"front","projection":"parallel","zoom_scale":2,"center_on":{"entity_type":"part","predicate":{"kind":"parts","ids":[3]}},"save_preset_name":"right","execute":true}
```

在 [原生测试](../../../../tests/test_view_selector.py)中先对部件 3 取景，切到部件 1，然后恢复 `right`。每次都启动独立的无图形进程。4.10.11、4.11、4.12、4.13 和 4.14 的结果相同。画幅为 3300 × 2550，部件 3 的正面占 760 × 1140 像素，部件 1 占 1140 × 1140 像素。两个矩形中心均与画幅中心重合，恢复后的整幅图像逐像素相同。五个版本的 [逐次记录](centering.json) 保留了命令、构建标识、色块范围和图像摘要。

首轮用边长不同的两个立方体，误以为分别适配画幅后仍可跨图比较边长。两个面均占 1140 × 1140 像素。4.10.11 的彩色背景还会混入按色度统计的区域。复测保留了首轮结果，改用宽高比为 2∶3 和 1∶1 的两个正面，逐一检查中心像素所在颜色的面积、完整边界与宽高比。输入程序含 `zoom 2`，原生回显未列出这条命令，未断言实际放大倍数。

## headless 4.13 证据（2026-10-08，lease G01-001）

[headless-4.13.json](headless-4.13.json)：4.13.0.1，`c=<作业>/commands.cfile -nographics`，graphics=false，原创 M0 合成关键字夹具，7 个串行独立进程，均退出码 0、未超时、诊断为空，运行后无残留 LS-PrePost 进程。prepared 与实际执行的 program.cfile 哈希一致，暂存输入哈希等于源哈希。PNG 为 3300×2550 RGB，比较解码后 RGBA 像素：A1/A2、B1/B2、预设 save/restore 均 0 差异像素；对照组扰动 5,031,517 像素不同，说明比较器能检出差异。

结论只覆盖“同一请求在新进程中重放得到相同像素”，不证明相机矩阵、原生命名视图或 fit 语义。仓库内的复现入口为 `tests/test_view_native.py` 的 headless 用例（需 `--run-native --native-executable`）；该入口本身尚未在 lease 下运行，本次证据来自同一路由 `set_view(context="batch", execute=True)` 的 lease 探针。

## 剩余缺口

- 原生相机矩阵读回、真实命名视图捕获/恢复（不得猜命令语法）。
- 多部件组合的原生取景、节点或单元选区、结果文件和既有会话的居中仍需验证。
- fit 在 perspective 下未框住全部部件，语义未证实。
- 4.10.11 的其他批处理视图、GUI 会话用例、UU 远程尚未完成。
