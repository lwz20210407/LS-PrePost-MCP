# 静态悬架装配的选区保护

[Ansys Yaris 静态悬架模型](https://github.com/ansys/example-data/tree/main/ls-dyna/yaris_stat_shock_absorber_loading)将节点和其余模型分别放在两个引用文件中。主文件第 33、40 行均使用 `*INCLUDE_TRANSFORM`，变换 1 沿 Z 方向平移 50 个模型长度单位。节点 2000000 在模板中位于原点，应用平移后应位于 (0, 0, 50)。

在原点附近用三轴范围均为 −0.01 至 0.01 的盒选取节点，要求沿 Z 再平移 0.25。如果按模板坐标判断，节点 2000000 会错误入选。

在提交 `3b497c60` 的 full 和 compact 两个 stdio 入口分别调用 `mesh_ops`。两次都在编辑前返回失败，报告具体操作、主文件名和第 33 行。未生成候选模型和输出制品。两次调用前后逐一核实了五个输入文件的摘要。要继续执行这类网格编辑，需先取得已解析到装配坐标的模型。本次只验证保护行为，没有验证装配变换的写回。

[核对记录](observed.json)列出原始文件的 Git 对象标识和 SHA-256、两次请求和回执摘要。原始文件与 [Ansys 目录对象](https://api.github.com/repos/ansys/example-data/git/trees/c0249e961f191439a0828f3024805efe10c9c88a)逐一相符。使用的是静态加载模型的副本，未运行求解器，也未启动 LS-PrePost。

[回归测试](../../../../tests/test_yaris_assembly_protection.py)核对选区、变换位置和两次拒绝。[小模型测试](../../../../tests/test_mesh_assembly_scope.py)另覆盖重复引用、自动偏移和普通多级引用。
