# P03 材料配方与 MCP 注册的离线复验

在干净提交 `4c0127043e33faf7cd5dab0c10f45aeb9de580e9` 上复跑原测试集，60 项通过，0 失败，0 跳过。测试名称逐项匹配此前记录。执行前后 1200 个源文件的字节快照一致，SHA-256 为 `b3701ed10dea9bfa74dff7ef0e65046f6b611e335f162c47b56d29c5e41c4be5`。

本次绑定 25 个产品文件、4 个测试或夹具文件及 5 个运行时依赖。执行命令使用 Python 3.11.15、ansys-dyna-core 0.12.1，pytest 缓存、JUnit XML 与临时产物均保存在检出目录之外。

```text
python -B -m pytest tests/test_model_recipes.py tests/test_model_recipe_knowledge.py tests/test_model_recipe_pins.py tests/test_model_recipes_mcp.py -q --basetemp <scratch>/test -o cache_dir=<scratch>/cache --junitxml <scratch>/result.xml
```

另以 Hatchling 离线构建同源 wheel，构建目录仅使用核对过字节的源码和打包输入副本，SHA-256 为 `05b294ce55d37b01aeffe3d1f5fa4c17e50ecf9f341b77b32d9a762b53b51309`，大小 1095602 字节。核对归档中全部 338 个成员和 RECORD，将源文件与 Git 对象逐个比较。隔离解释器从解包目录导入 163 个项目模块，拒绝来自 `23f152cc0935352d2ca050087d0ab8cda0e61ac2` 的 9 个旧引用。通过 Service 和 CompactTools 两个进程内接口分别执行新的 Elastic 和 Johnson–Cook 组合配方，共 4 次。验证了另存后的材料字段、引用以及输入文件不变。上述 wheel 检查未通过 pip 安装，原测试集的 full 与 compact stdio 检查使用检出源码。

本记录保留 partial / L1。用例与其他主机集合存在交叠，不能累加为独立覆盖。未启动 LS-PrePost、求解器或 GUI，未进行物理验收、大模型验证、A10 全量索引重建或完整检索回放。上一份记录保留在 `docs/decisions/evidence/include-transform-source-refresh/p03-host-segment-scope/evidence.json`，沿用原实际来源。
