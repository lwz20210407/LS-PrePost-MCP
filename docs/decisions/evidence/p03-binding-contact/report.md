# 配方引用更新后的材料绑定检查

在提交 `426616d8770b2c9db0ccd2f9e13104891230b436` 上用 [material_bindings.py](../../../../examples/workflows/material_bindings.py) 按 mm、t、s 单位完成六个材料、两个状态方程及一次部件装配。与[前版绑定结果](../p03-binding-persistence/report.md)相比，参数校验模块发生变化，九个配方的旧引用需要更新。

[独立主机复核](host-review.json)读取 157 份原件。full 与 compact 各提交九个旧引用，均在创建作业前被拒绝。重新查找后按顺序调用九次 `run_recipe`，逐步生成的关键词文件与前一版分别相同。两种入口的作业与文件另见[主机比对](../p02-p03-material-routing/contact-report.md)。

## 五版读取、重开与导出

| 可执行文件版本 | 入口 | 原生作业编号前八位 |
| --- | --- | --- |
| 4.13.0.1 | full | `ae34106e`、`81bb7369`、`b55c34d2` |
| 4.14.0.1 | compact | `b5223fa2`、`af1de8ee`、`a601136f` |
| 4.10.0.1 | full | `5db6947a`、`c29731e7`、`9b75d31d` |
| 4.11.0.1 | compact | `f25eb564`、`04c1cb8d`、`6931ac71` |
| 4.12.0.1 | full | `c72198ea`、`25355e2f`、`a2ab9b4f` |

五版各有九次材料编辑、一次保存、两次读模和一次导出。计入两组主机编辑后共 83 个独立作业，其中 15 个启动原生进程。保留引擎报告的 `unverified`，另按节点、连接关系、材料和部件字段核验读回值。每版均读回 77 个节点与 24 个实体单元。按 PID、SECID、MID、EOSID 排列，两组引用分别为 `[1,1,1,0]` 和 `[2,41,31,51]`。

4.13、4.14 在同一实体截面关键字下写出两条记录，其余三版分两处。4.10.11 的文件资源记为 4.10.0.1，导出时部件先于节点。按同版本比较时，导出的两条部件关系、截面和去除前两行后的文件内容均与前版记录相同。此次未核实 Part Data 面板或材料力学响应，未运行求解器。

在有完整 Git 历史的工作区运行 `python -m pytest -q tests/test_material_host_routes.py tests/test_parameter_binding_replay.py`，逐项对照[本轮证据](evidence.json)与[测试逻辑](../../../../tests/test_parameter_binding_replay.py)。
