# P03.2 核查当前保存文件的材料与截面

[本轮记录](panel-d72.json)来自提交 `2d5d432e0bab94fb94d7b771a25aef5d08738874` 上的[材料编辑工作流](../../../../examples/workflows/material_bindings.py)。工作流将部件 2 关联到截面 41、材料 31 和状态方程 51。当前保存的 `impact.k` 与[上一次 Part Data 读回](part-data.md)所用文件存在字节差异。当前的 `MAT_098` 卡片末尾三个可选值留空，旧文件显式填写了这些值。

LS-PrePost 4.13.4 重新打开保存件，检查 77 个节点和 24 个实体单元。将该保存件复制到隔离目录，核对原始字节一致后，在独立桌面上打开 FEM → Model and Part → Part Data，依次执行 Show、All、None 和 Done。下表四列编号同时对照了主机编辑结果、原生导出和面板。

| 部件 | PID | SID | MID | EOSID | 单元 | 节点 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| plate | 1 | 1 | 1 | 0 | 16 | 50 |
| block | 2 | 41 | 31 | 51 | 8 | 27 |

表头、两行中的 24 个单元格和部件名称区域与历史人工读数的对话框逐像素一致。完整对话框共有 10 个像素不同。本轮不依赖 OCR 或 UI Automation 字段值。

原生日志仍保留一条 `Memory pointer … was not registered`，其他受检告警为零。自建进程正常退出，用户配置未变。此项只验证本例材料关联，未运行求解器或校准物性。验收状态未改。

复核命令为 `python -m pytest -q tests/test_material_panel_replay.py`。
