# P03.2 在 Part Data 对照材料绑定

[本轮记录](panel.json)对应[五版重开的 4.13 作业](evidence.json)。从保存作业 `0cc7fb11b0e84912a18576c4f23b7058` 的输出复制 `impact.k` 到自建独立桌面的专用目录，模型字节与保存件一致。文件版本为 4.13.0.1，运行日志显示 4.13.4。打开 FEM → Model and Part → Part Data，使用 Show 和 All，核对两个部件后依次选择 None 和 Done，关闭自建进程。

| 名称 | 类型 | PID | SID | MID | EOSID | HOURGID | 单元数 | 节点数 | 单元编号范围 | 节点编号范围 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| plate | Solid | 1 | 1 | 1 | 0 | 0 | 16 | 50 | 1–16 | 1–50 |
| block | Solid | 2 | 41 | 31 | 51 | 0 | 8 | 27 | 101–108 | 101–127 |

以[前两次已人工读数的面板](../p03-native-bindings/observations.json)为对照。820 × 650 像素对话框的表头、两行和 24 个单元格逐像素相同。对话框整体有 17 个像素不同，差异限于标题栏。独立复核了本次截图的数值与部件名称。该读数使用原始 RGB 区域，未依赖 OCR 或 UI Automation 字段值。两行的 PID、SID、MID、EOSID 同时与主机清单和原生关键字导出一致。

原生日志仍有一条 `Memory pointer … was not registered`。未发现其他受检告警，退出码为 0。保留该诊断，结论限于本次表格读回。未运行求解器，也未确认材料参数的物理适用性。

复核命令为 `python -m pytest -q tests/test_material_panel_replay.py`。
