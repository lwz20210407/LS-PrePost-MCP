# P06_geometry 接触几何报告的离线复验

在干净提交 `426616d8770b2c9db0ccd2f9e13104891230b436` 上复跑原测试集，90 项通过，0 失败，0 跳过。测试名称逐项匹配此前记录。执行前后 1295 个源文件的字节快照一致，SHA-256 为 `fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7`。

本次绑定 39 个产品文件、4 个测试或夹具文件及 5 个运行时依赖。执行命令使用 Python 3.11.15、ansys-dyna-core 0.12.1，pytest 缓存、JUnit XML 与临时产物均保存在检出目录之外。

```text
python -B -m pytest -m "not native" tests/test_contact_geometry_report.py tests/test_contact_geometry_mcp.py tests/test_keyword_engine_contact.py tests/test_keyword_engine_properties.py -q --basetemp <scratch>/test -o cache_dir=<scratch>/cache --junitxml <scratch>/result.xml
```

本记录保留 partial / L1。用例与其他主机集合存在交叠，不能累加为独立覆盖。未启动 LS-PrePost、求解器或 GUI，未进行物理验收、大模型验证、A10 全量索引重建或完整检索回放。上一份记录保留在 `docs/decisions/evidence/include-transform-source-refresh/p06-geometry-contact-guards/evidence.json`，沿用原实际来源。

两次复测在不同分支采集，使用相同的原始对照。[上轮记录](../p06-geometry-contact-transaction/report.md)保留先前提交的检查结果。
