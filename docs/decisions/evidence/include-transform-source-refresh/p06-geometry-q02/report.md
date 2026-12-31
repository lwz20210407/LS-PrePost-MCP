# P06_geometry 接触几何报告的离线复验

在干净提交 `a67a31de85ef87a8a75208967d5b7c5092e7c799` 上复跑原测试集，90 项通过，0 失败，0 跳过。测试名称逐项匹配此前记录。执行前后 876 个源文件的字节快照一致，SHA-256 为 `f40f5a88a734c62f2cb5df37d32774f886e0e83131570a8485c0d1642000d39b`。

本次绑定 39 个产品文件、4 个测试或夹具文件及 5 个运行时依赖。执行命令使用 Python 3.11.15、ansys-dyna-core 0.12.1，pytest 缓存、JUnit XML 与临时产物均保存在检出目录之外。

```text
python -B -m pytest tests/test_contact_geometry_report.py tests/test_contact_geometry_mcp.py tests/test_keyword_engine_contact.py tests/test_keyword_engine_properties.py -q --basetemp <scratch>/test -o cache_dir=<scratch>/cache --junitxml <scratch>/result.xml
```

本记录保留 partial / L1。用例与其他主机集合存在交叠，不能累加为独立覆盖。未启动 LS-PrePost、求解器或 GUI，未进行物理验收、大模型验证、A10 全量索引重建或完整检索回放。上一份记录保留在 `docs/decisions/evidence/include-transform-source-refresh/p06-geometry/evidence.json`，沿用原实际来源。
