# A08 两个历史 JSON 生成器的兼容审计

在提交 2a14d590cf132060ef9278d535a6fa5f024a17b4 上，分别经 full 和 compact stdio 调用旧接口和配方入口。目标是确认原有 JSON 可以沿两条路径准备出相同的程序，兼容期见 [ADR 0007](../../0007-recipes.md)。

## 核对范围

按 git rev-list --objects 从该提交向前检查 1,054 个可达提交，按列出的路径扩展名筛选了 5,002 个不同的 Python、JSON、Markdown、YAML、RST 和 TOML 对象。其中 667 个 JSON 对象未发现可直接作为顶层 kind=native_macro 读取的独立模板。再按 create_native_macro 调用文本回查，定位到以下两项历史验收工具。其余命中涉及方法定义、单元测试替身及[后来的内置模板对照](../a08-legacy-recipe-check/report.md)。这是有边界的源码检索，不能排除动态生成物、其他扩展名或仓库之外的用户模板。

| 来源 | 重新构造的模板 | 核对结果 |
| --- | --- | --- |
| [538a076 的验收工具](https://github.com/lwz20210407/LS-PrePost-MCP/blob/538a0761870f678ca7866c43b780921e8d1875c5/tools/run_program_acceptance.py) | box width，旧 JSON 没有 dependencies，宽度默认 2、改为 5，高和深固定为 3、4 | 输出 mesh.k，8 节点、1 单元。内置 box_mesh 输出 box.k，参数集也不同，拒绝把旧模板直接映射到该 ID |
| [699453f 的验收工具](https://github.com/lwz20210407/LS-PrePost-MCP/blob/699453fae22e7e731af8271c9cc06b83e1bdd216/tools/run_program_bundle_acceptance.py) | bundle scale，Python 程序依赖 pkg/helper.py、空的包初始化文件和 data/config.json。系数默认 2、改为 4 | 输出 value.json，预期 8 个节点。原始配置从 5 改为 99 后，两个入口用的仍是创建时冻结的 5。篡改冻结副本会在准备前被拒绝 |

## 旧名和新入口

- create_native_macro、run_native_macro 在两种工具配置中都保留为兼容入口，元数据标记至 v0.6。元数据中的 recipe 是迁移提示，migration_target_registered 为 false。可调用的新入口是 run_recipe，recipe 参数传入授权 JSON 文件的路径。旧 run_native_macro 使用 path 参数。
- 只有启用 include_candidates 才从当前作业工作区发现这些旧文件。它们仍为 candidate，未获内置配方的版本或 L2 身份。原有 JSON 文件不改写。对有冻结依赖的模板应保留同级 assets 目录。
- [实测记录](observations.json)保存原生成器 Git 对象、元数据和每组准备作业。每组的两个作业依次来自 run_native_macro、run_recipe。两种配置各完成 8 份准备，成对核对程序字节、输出和计数合同、冻结资产与执行摘要。修改参数后摘要变化，两条路径均拒绝未知参数。摘要对应本次 Windows 环境，Python 源文本落盘时的换行按平台处理。
- 测试在批处理执行函数或会话执行函数入口主动中止。会话分支只检查传入的数据，未连接真实会话、执行录制回放、启动 LS-PrePost 或解释模板中的 Python。以上证据只证明原有 JSON 的准备兼容性，不对所有旧文件作自动转换，也不推断真实模型输出。

在项目根目录运行以下命令复查。测试依赖项目和测试环境，不需要指定原生可执行文件。

~~~powershell
python -B -m pytest -q tests/test_legacy_recipe_history.py tests/test_legacy_recipe_check.py
~~~
