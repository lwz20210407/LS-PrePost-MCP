# G04 增加特征角选择器后的三角壳查询

本轮从干净提交 8efc07c5290709cfabffbe11b0b29e7fccf75ac0 执行。相对[上轮记录](../g04-part-scope/report.md)，九个受检产品文件中，core/contracts.py、domain/model/selectors.py 有变化，三个测试文件均未变化。四次测量均为 1,143 个文件，摘要 1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a。保留[最早的八项失败](../g04-keyword-triangles/report.md)。

查询三角壳 41 时，第四个连接位置为零、空白或重复第三节点均应得到同一组三个角点。缺失实际角点或引用不存在的第四节点时，应返回错误。正常安装下三组测试 46 项通过，仅跳过无 SDK 的对照项。

另一次独立进程拦截 Ansys 导入。无 SDK 对照通过，依赖 SDK 的 30 项跳过。查询结果为 Unsupported，数据为空，未加载 Ansys 模块。这次模拟只验证指定导入路径。两次运行均阻止原生调度，未调用求解器或原生进程。G04 保持 partial / L1。
