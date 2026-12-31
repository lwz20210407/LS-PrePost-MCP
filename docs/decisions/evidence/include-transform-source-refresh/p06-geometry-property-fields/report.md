# P06_geometry 接触几何报告的离线复验

在干净提交 `2d5d432e0bab94fb94d7b771a25aef5d08738874` 上复跑测试集，90 项通过，0 失败，0 跳过。保留此前全部用例。执行前后 1353 个源文件的字节快照一致，SHA-256 为 `d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5`。

本次绑定 39 个产品文件、4 个测试或夹具文件及 5 个运行时依赖。执行命令使用 Python 3.11.15、ansys-dyna-core 0.12.1，pytest 缓存、JUnit XML 与临时产物均保存在检出目录之外。

```text
python -B -m pytest -m 'not native' tests/test_contact_geometry_report.py tests/test_contact_geometry_mcp.py tests/test_keyword_engine_contact.py tests/test_keyword_engine_properties.py -q --basetemp <scratch>/test -o cache_dir=<scratch>/cache --junitxml <scratch>/result.xml
```

本记录保留 partial / L1。用例与其他主机集合存在交叠，不能累加为独立覆盖。未启动 LS-PrePost、求解器或 GUI，未进行物理验收、大模型验证、A10 全量索引重建或完整检索回放。上一份记录保留在 `docs/decisions/evidence/include-transform-source-refresh/p06-geometry-reference-validation/evidence.json`，沿用原实际来源。
