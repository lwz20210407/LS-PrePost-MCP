# I08 场数据与录制工具的目录复核

在提交 `bbd99685d45173795822b1aff599f5c12858c045` 的独立 Git 导出目录中，通过 MCP 标准输入输出分别采集默认、full 和 compact 三种目录。采集前、采集后和独立复核时共三次比对 3,526 个文件。1,322 个源码与测试输入的快照摘要为 `aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48`。

默认和 full 均列出 167 个工具，响应逐字节相同。compact 公开 3 个入口，四页分别列出 50、50、50 和 17 个操作。按短名与操作编号各查询一次，共核对 334 份描述。与[上次采集](../i08-contact-guidance/report.md)相比，只有 `extract_field` 和 `record_to_recipe` 的长说明发生变化，涉及 compact 的 4 次查询。所有摘要、参数表、必填项、输入结构、工具顺序与迁移信息均保持一致。

[本轮证据](evidence.json)保留原有 19 个产品文件和 4 个测试文件的身份，并增加了录制工具实现文件 `automation/recorded_recipes.py`。独立复核程序只使用 Python 标准库。检查范围限于目录声明，本次未执行工程操作、原生作业或求解。可在保留完整 Git 历史的检出目录运行 `python -B -m pytest -q tests/test_migration_discovery_evidence.py` 复核。
