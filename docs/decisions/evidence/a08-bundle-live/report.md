# 旧版 bundle scale JSON 在无图形批处理中的复核

这项对照检查历史模板迁移到 run_recipe 后能否保留冻结依赖、参数覆盖和输出数值。[源工具 699453f](https://github.com/lwz20210407/LS-PrePost-MCP/blob/699453fae22e7e731af8271c9cc06b83e1bdd216/tools/run_program_bundle_acceptance.py) 原来依赖一个已经建好网格的可见会话。[本例](../../../../examples/workflows/bundle_scale.py) 只重建其中已审阅的 bundle scale JSON 和三个文件。它自行写入一份 8 节点、1 个六面体单元的关键字输入，边长 2、3、4。不启动 GUI，不调用旧验收工具，不加载用户提供的脚本、宏、依赖或模型。

## 使用方法

在可信的项目根目录，使用安装了项目依赖的 Python。选择本机短英文路径，在受控父目录下使用全新的输出目录。请保留原有 LS-PrePost 安装配置。执行内嵌 Python 需要该安装已正确配置 Python 主目录。

```powershell
python -B -m examples.workflows.bundle_scale --output .\bundle-preview
python -B -m examples.workflows.bundle_scale --output .\bundle-run --native-executable "$exe"
```

第一条命令通过实际 full 和 compact stdio 分别创建 JSON、发现候选项并准备两份程序。它只启动 MCP 服务，生成 prepared.json。第二条命令再次独立准备，并将同一份冻结 JSON 分别交给 run_native_macro 的 path 和 run_recipe 的 recipe 参数。旧别名的默认 graphics 为 false，两个入口均不传 session_id。只使用 c 启动方式加 -nographics，按顺序运行 8 个独立原生进程。

原生模式仅接受[既有无图形安装记录](../p11-shared-include/native.json)中的四个 Windows 可执行文件摘要，另检查文件版本。其他安装即使版本号相同也会被本例拒绝。这个限制适用于教学复核客户端。4.10 和 4.11 的固定版本资源仍显示 4.9.0.1，文件版本字符串分别为 4.10.0.1 和 4.11.0.1。4.12 保持 best_effort 策略。命令日志中的具体版本与这些资源字段分开核对。新目录需要避免其他程序或用户同时写入，内嵌 Python 具有本机应用权限，文件摘要检查不提供操作系统隔离。

## 判据

| 表达式 | 创建时的 base | 创建后源配置文件中的 base | 预期 value.json |
| --- | --- | --- | --- |
| 默认 factor = 2 | 5 | 99 | 10 |
| 显式 factor = 4 | 5 | 99 | 20 |

1. 通过 create_native_macro 创建旧 JSON 与同级 assets 目录。pkg/helper.py、空文件 pkg/__init__.py 和 data/config.json 都需匹配，额外文件也会被拒绝。只改本例新建的源配置文件。冻结副本保留 5。find_recipe 必须用 include_candidates 才能发现该用户定义，记录的 tier 为 candidate，未赋予内置版本认证。
2. 核对准备和真实执行阶段的 program.py、三个依赖、输出声明、节点计数合同及完整执行摘要。Windows 使用的两个摘要与历史程序准备记录一致。客户端检查模板和源模型在执行前后保持原值。
3. 每个批处理作业核对实参、无图形标志、独立进程记录、命令文件与原生回显，要求执行结束且没有原生错误。内嵌 Python 返回成功且 SCL 读到 8 个节点、1 个单元、1 个状态。原始 K 文件和 input_data 字节一致。
4. 输出只接受相应的整数 JSON 字节，按独立乘法重算并与返回的文件摘要比对。即使节点计数正确，错用新的 99、字符串、浮点数或错误结果也不能通过。

成功时查看 verified.json。每组结果在对应 profile 目录的 `jobs/<job>/value.json`。主机和原生回执可能含本地路径，分享时只使用脱敏摘要。原程序只把配置基数乘以系数，模型用于检验批处理上下文。此例不验证求解、模型物理量、GUI 录制重放、原生 .mac 或任意 Python 项目。

## 这批实测

[脱敏记录](native.json)覆盖 4.10.11、4.11.3、4.12.0 和 4.13.4。每个版本都在 full 和 compact 下从空工作区创建 JSON，并分别经两个入口运行两个因子。独立复读了 8 份模板、16 个预审作业、32 个执行前准备作业和 32 个原生执行作业，共 88 个独立作业标识。每版两种配置中的旧入口返回执行清单，新入口返回 JobResult 并标记 legacy_json 和 candidate，产物与数值一致。16 项默认值结果均为 10，16 项覆盖值结果均为 20。

审计依据包含原生成器 Git 对象、当时已核对的 Windows 程序及依赖摘要、干净产品源码提交与快照、本次外部客户端 LF 摘要、各次程序身份、命令回显和产物摘要。先前对准备阶段的核对单独保留。进程层的 unverified 表明底层只执行和记录进程，最终结论还取决于模型、程序、依赖和结果的逐项核对。资格仅限这一个 JSON 模板和两组参数，旧名保留期限遵循项目的兼容方案。
