# G04 检查部件范围和法向量后的三角壳查询

本轮从干净提交 612b716bdc6fc79ab7f228a440b8d74fa89a3c64 执行。相对[上轮记录](../g04-set-inventory/report.md)，九个受检产品文件中，domain/model/operations.py、domain/model/selectors.py、entity_query.py 有变化，三个测试文件均未变化。四次测量均为 1,116 个文件，摘要 85f36d1c03402f719fd277fe48f967d5066e4ff84140e69efca63fed4d9668bb。保留[最早的八项失败](../g04-keyword-triangles/report.md)。

查询三角壳 41 时，第四个连接位置为零、空白或重复第三节点均应得到同一组三个角点。缺失实际角点或引用不存在的第四节点时，应返回错误。正常安装下三组测试 46 项通过，仅跳过无 SDK 的对照项。

另一次独立进程拦截 Ansys 导入。无 SDK 对照通过，依赖 SDK 的 30 项跳过。查询结果为 Unsupported，数据为空，未加载 Ansys 模块。这次模拟只验证指定导入路径。两次运行均阻止原生调度，未调用求解器或原生进程。G04 保持 partial / L1。
