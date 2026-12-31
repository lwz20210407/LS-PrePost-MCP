# I08 脚本会话路由与客户端目录

在提交 `b4574709761d16d133ba3e86a6c622023f97fef5` 的独立 Git 导出目录中，依次通过 MCP 标准输入输出获取默认、full、compact 三种目录。采集前后和独立复核时，均检查 3,732 个 Git 文件及其中 1,349 个源码与测试输入。快照摘要为 `bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496`。

`run_script` 的内部注册记录新增 `session_route="script"`，其他 166 行和工作流别名保持不变。与[上次采集](../i08-command-help/report.md)逐字节对照，三份响应均与各自的历史记录一致。默认与 full 分别列出 167 个工具，compact 公开三个入口，四页列出 167 项操作。按名称和操作编号逐一查询，核对了 334 份直接调用说明、参数、必填项及迁移信息。

[采集记录](evidence.json)保留 21 个产品文件和 4 个测试文件的来源。复核程序仅使用 Python 标准库。本次仅测试客户端发现，不涉及脚本执行、原生作业或求解。保留完整 Git 历史时，可执行 `python -B -m pytest -q tests/test_migration_discovery_evidence.py` 复核。
