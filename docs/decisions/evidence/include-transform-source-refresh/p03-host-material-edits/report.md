# P03 材料配方与 MCP 注册的离线复验

在干净提交 `bbd99685d45173795822b1aff599f5c12858c045` 上复跑测试集，83 项通过，0 失败，0 跳过。保留此前全部用例。新增 23 项配方引用与曲线输入检查。执行前后 1322 个源文件的字节快照一致，SHA-256 为 `aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48`。

本次绑定 25 个产品文件、4 个测试或夹具文件及 5 个运行时依赖。执行命令使用 Python 3.11.15、ansys-dyna-core 0.12.1，pytest 缓存、JUnit XML 与临时产物均保存在检出目录之外。

```text
python -B -m pytest tests/test_model_recipes.py tests/test_model_recipe_knowledge.py tests/test_model_recipe_pins.py tests/test_model_recipes_mcp.py -q --basetemp <scratch>/test -o cache_dir=<scratch>/cache --junitxml <scratch>/result.xml
```

另以 Hatchling 离线构建同源 wheel，构建目录仅使用核对过字节的源码和打包输入副本，SHA-256 为 `dad38c6c8dffefd1702a01e075474a6292e0ff2d42408ce38a0e304d871b1db4`，大小 1145326 字节。核对归档中全部 348 个成员和 RECORD，将源文件与 Git 对象逐个比较。隔离解释器从解包目录导入 168 个项目模块，拒绝来自 `23f152cc0935352d2ca050087d0ab8cda0e61ac2` 的 9 个旧引用。通过 Service 和 CompactTools 两个进程内接口分别执行新的 Elastic 和 Johnson–Cook 组合配方，共 4 次。验证了另存后的材料字段、引用以及输入文件不变。上述 wheel 检查未通过 pip 安装，原测试集的 full 与 compact stdio 检查使用检出源码。

本记录保留 partial / L1。用例与其他主机集合存在交叠，不能累加为独立覆盖。未启动 LS-PrePost、求解器或 GUI，未进行物理验收、大模型验证、A10 全量索引重建或完整检索回放。上一份记录保留在 `docs/decisions/evidence/include-transform-source-refresh/p03-host-argument-validation/evidence.json`，沿用原实际来源。
