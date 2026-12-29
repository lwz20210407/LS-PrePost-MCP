# A10 配方校验与保存逻辑改动后的外置检索复测

提交 `a6dde2a55e0040b92b77af25596cbc47468134ff` 的[公开索引](../a10-recipe-validation/summary.md)含 68,385 条记录。在本地重新处理同一批八份授权资料后，外置索引共 68,604 条，另有脚本 API 193 条、命令 16 条和用户指南 10 条。原件和提取文本的摘要均与[前次复核](../a10-external-identifiers/report.md)相同。33 份产品文件中只有 `automation/recipes.py` 和 `domain/model/persist.py` 变动。

完整接口和精简接口分别运行[首轮 48 次请求](../a10-external-coverage/calls01-requests.json)与[追加两次请求](../a10-external-coverage/calls02-requests.json)，每个接口分别核对 67 条和 24 条返回记录。按接口、批次和原始序号逐项与前次复核比较，100 份请求和响应记录字节均未改变。开发用的 20 个固定检索目标仍全部进入前三。手册中 `get_data` 所在的第 180 页仍排第二，先前未进入前三的反例及名次变动记录保留。

[核对记录](evidence.json)仅收录摘要、位置和计数，原文、检索结果片段、索引与本地路径均留在本机。本次没有新增独立留出题，没有运行 LS-PrePost 或求解器。复测保持 L1，不改变正式验收状态。
