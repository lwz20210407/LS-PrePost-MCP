# P10 控制卡配方离线复验

干净提交 95f7e356d56f1896468b786e1fdaf83bcbaf603b，源码快照 b61f3dfbb2c0321bacc78f42577568bffd13661bd5d1119ccbca2e2c19f3bb2d。本次在三份原测试文件上运行 pytest，108 项通过，零失败、零跳过。JUnit 用例名称逐项对照原 108 项清单。运行前后 1444 份源码身份相同，跟踪文件差异为空。

| 范围 | 复验内容 |
|---|---|
| 控制卡配方 | 目录发现、固定版本引用、显式参数、历史引用拒绝和原子编辑 |
| MCP | full 与 compact 的真实 Python stdio 调用，使用 keyword 通道 |
| 回读合同 | 自有八卡夹具与错误条件测试，模拟作业只用于断言合同 |

使用干净检出的 src 和根目录作为 PYTHONPATH，将临时文件和 JUnit 输出放在仓库外的独立目录。

~~~sh
python -B -m pytest tests/test_control_model_recipes.py tests/test_control_model_recipes_mcp.py tests/test_control_roundtrip_contract.py -q -p no:cacheprovider --basetemp "$OUTPUT/pytest" --junitxml "$OUTPUT/junit.xml"
~~~

JSON 保留 48 个产品来源与 4 个测试或夹具来源的 Git blob、实际文件 SHA-256 和换行统一为 LF 后的 SHA-256。[历史主机报告](../p10-host108-assembly-guard/report.md)保留其原始提交与结果。

主机证据保持 partial / L1。该组没有运行原生程序或求解器，不能与其他组相加计算独立覆盖。原生作业另见[两版显式定义回读](../p10-control-shell-segments/report.md)。
