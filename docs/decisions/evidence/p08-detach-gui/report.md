# P08.4 分离一个内部壳单元

这份[三行三列壳网格](../../../../examples/native/detach_shell/initial.k)用于核对 LS-PrePost 的 Detach 操作。工况只有一个部件，九个四节点壳共用十六个节点。选择中心的 105 号壳后，将新节点的起始编号设为 17。分离前后应当保持所有节点的空间位置，且相邻八个单元的连接不能被改写。

## 通过 MCP 重放

将[模型](../../../../examples/native/detach_shell/initial.k)、[配方](../../../../examples/native/detach_shell/recipe.yaml)和[命令模板](../../../../examples/native/detach_shell/template.cfile)复制到同一空工作区。启动已指定 4.13 和私有配置副本的 MCP 服务。以下请求使用相对于该工作区的文件名。

full 模式调用 `run_recipe`，传入

```json
{
  "recipe": "recipe.yaml",
  "parameters": {"shell_id": 105, "first_node": 17},
  "model": "initial.k",
  "file_type": "keyword"
}
```

compact 模式调用 `lspp_run_operation`，传入

```json
{
  "operation": "run_recipe",
  "execution": "direct",
  "arguments": {
    "recipe": "recipe.yaml",
    "parameters": {"shell_id": 105, "first_node": 17},
    "model": "initial.k",
    "file_type": "keyword"
  }
}
```

检查返回的 `job_id` 及其作业目录中的 `detached.k`。配方只检查编号类型和范围，不会自动选择空闲起始号。这里的 17 是针对随附模型确定的。现有 `mesh:detach_shells` 走主机关键字编辑通道，支持显式单元列表。此处的外部 YAML 只处理一个壳，走 LS-PrePost 的命令文件通道，保留 `user_definition_unverified` 身份。两条路径的验证范围分别记录。

## 读回结果

| 检查对象 | 输入 | GUI 与两次 MCP 原生重放 |
|---|---|---|
| 节点数 | 16 | 20 |
| 105 号壳的连接顺序 | 6、7、11、10 | 17、18、20、19 |
| 自由边数 | 12 | 20 |
| 其他壳的连接 | 8 个 | 逐个不变 |
| 原节点坐标 | 16 组 | 逐组不变 |

在提交 `95f7e356d56f1896468b786e1fdaf83bcbaf603b` 上，私有桌面中通过 FEM → Element Tools → Detach 选择 105 号壳后，依次操作 Detach、Accept、Done。通过 DataCenter 读取坐标和连接，另存模型并独立读回。退出时还会出现二次保存提示。驱动核对进程、桌面、标题、按钮、提示图像以及导出的完整关键字后，在这个自建进程中拒绝再次保存。原始模型和配置未变，进程正常退出。

打开工具时，LS-PrePost 会自动记录 `genselect target shell`。应用分离时它还会自动记录 `genselect clear`。首轮重放把这两条也当成用户输入，产生了重复的回显。模板中去掉这两条自动生成的记录后，full 和 compact 的原生命令回显逐条对上了 GUI 录制。两次引擎退出码均为 0，导出的文件从 `*KEYWORD` 起逐字节等同 GUI 另存件。私有桌面实录和主机编辑也得到相同的坐标与连接。

[核查记录](evidence.json)保留六类失败及其摘要，包括启动器父进程、绝对路径另存失败、二次保存对话框引发的超时、控件消息超时、退出提示观测和重复命令回显。失败记录均未计为通过。

## 复现检查

从仓库根目录执行离线检查。测试会核对原始证据、输入文件、参数拒绝、连接、自由边及异常退出。

```powershell
python -m pytest -q -m "not native" tests/test_detach_shell_recipe.py
```

可选的[原生测试](../../../../tests/test_detach_shell_recipe.py)使用 Windows 上的文件版本 `4.13.0.1`，需要原生可执行文件、独立初始化的 `lsppconf` 副本和可读写关键字的测试环境。将 `LSPP_ENGINE_EXECUTABLE` 与 `LSPP_CONFIG_SOURCE` 指向这两份文件，在没有其他 LS-PrePost 或求解器作业时串行执行。两个测试各自使用独立临时工作区。

```powershell
python -m pytest -q -m native tests/test_detach_shell_recipe.py --run-native --native-strict --native-executable "$env:LSPP_ENGINE_EXECUTABLE"
```

本次覆盖 4.13 自建 GUI 实录和无图形 `c` 模式，未运行求解器。其他版本、`runc`、多单元、边界壳、混合网格和外部节点引用均未据此验收。
