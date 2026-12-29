# P06_identity 接触目标身份的离线复验

在提交 `081ffd6a2a36467ff82427853b5eeefcf9b36db4` 的干净检出目录重跑测试集，87 项通过，0 失败，0 跳过。保留此前全部用例。执行前后 1484 个源文件的字节快照一致，SHA-256 为 `f9f61a82334c974916da6aba0c3342b48f31255bdaac6b4e08daaba1016d1254`。

本次绑定 35 个产品文件、4 个测试或夹具文件及 5 个运行时依赖。执行命令使用 Python 3.11.15、ansys-dyna-core 0.12.1，pytest 缓存、JUnit XML 与临时产物均保存在检出目录之外。

```text
python -B -m pytest -m 'not native' tests/test_contact_target_identities.py tests/test_keyword_engine_contact.py tests/test_keyword_engine_properties.py -q --basetemp <scratch>/test -o cache_dir=<scratch>/cache --junitxml <scratch>/result.xml
```

本记录保留 partial / L1。用例与其他主机集合存在交叠，不能累加为独立覆盖。未启动 LS-PrePost、求解器或 GUI，未进行物理验收、大模型验证、A10 全量索引重建或完整检索回放。上一份记录保留在 `docs/decisions/evidence/include-transform-source-refresh/p06-identity-shell-segments/evidence.json`，沿用原实际来源。
