# P06 五种单接触形式的原生初始穿透检查

## 直接检查模型

对只含下表中一组接触的实体模型，可直接调用 `check_model(model="assembly.k", native_contact=True)`。程序从卡片读取关键字及两侧类型和编号，在无图形模式下检查初始构型。默认不启动原生检查。多接触、非平铺模型或无法确认的接触形式会明确报错。

读取 `data.contact_check.native_count`、`max_depth` 和 `nodes` 查看穿透数、最大深度和节点向量。深度使用模型坐标单位。若 `nodes_truncated` 为真，完整节点表在本次作业的 `nodal-penetrations.txt` 中。检查执行成功时仍可能存在穿透，此时 `initial_penetrations` 为 `failed`，`data.ok` 为假。检查过程中不修改模型。

在干净提交 `6b5baf01ebd042d0d9962f0a6f2cb607f285869d` 上，使用与下表互换的 full 和 compact 配置，执行 `tests/test_contact_check_recipe.py::test_check_model_native_contact`。每个版本都核对五种输入及各自的间隙、穿透两种位置。[两种入口的对照记录](entry.json)包括 50 对结果和 150 个互不重复的原生作业，其中 75 个来自下文的显式配方记录。输入、命令、计数、峰值和节点表逐对相同。穿透向量分量与预设位移的最大偏差约为 `1.0 × 10⁻⁵`，小于 `1.1 × 10⁻⁵` 的测试限值。

反向几何估算仅搜索了 50 个节点中的 18 个，其余 32 个未搜索。原生双侧报告与主机估算分别保留。可执行文件的完整 SHA-256 在启动前及复验时单独读取，大文件作业清单只记录大小与修改时间。

## 显式选择配方

在 `find_recipe(task_id="P06")` 返回的配方中，按模型中已有的接触关键字、双方集合类型和实际编号选择。下表给出[自建模型](../../../../examples/workflows/fixture_roundtrip.py)的复现输入。模型采用平铺单文件、单接触、实体单元和已记录的默认接触检查选项，单位沿用模型。关键字后的两个数字分别为接触卡中 A、B 的面类型。

| `run_recipe` 的 `recipe` | 关键字末段与面类型 | `parameters` | MCP 配置 | 穿透 A / B 节点数 | 峰值 |
| --- | --- | --- | --- | ---: | ---: |
| `contact_check_parts` | AUTOMATIC_SURFACE_TO_SURFACE 3 / 3 | `{"slave_part":42,"master_part":21}` | full | 9 / 1 | 0.399997 |
| `contact_check_nodes` | AUTOMATIC_NODES_TO_SURFACE 4 / 3 | `{"node_set":31,"master_part":21}` | compact | 9 / 0 | 0.399997 |
| `contact_check_eroding` | ERODING_SURFACE_TO_SURFACE 3 / 3 | `{"slave_part":42,"master_part":21}` | full | 9 / 1 | 0.399997 |
| `contact_check_part_sets` | AUTOMATIC_SURFACE_TO_SURFACE 2 / 2 | `{"slave_part_set":71,"master_part_set":83}` | compact | 9 / 1 | 0.399997 |
| `contact_check_segment_sets` | AUTOMATIC_SURFACE_TO_SURFACE 0 / 0 | `{"slave_segment_set":71,"master_segment_set":83}` | full | 9 / 1 | 0.4 |

例如，对已定义两个显式部件集合的模型调用 `run_recipe`。

~~~json
{"recipe":"contact_check_part_sets","model":"<model.k>","parameters":{"slave_part_set":71,"master_part_set":83},"launch_mode":"c"}
~~~

## 如何解释穿透

[复现用例](../../../../tests/test_contact_check_recipe.py)通过 stdio 的 `mesh_ops` 把部件 1、2 改为 21、42，使用 `create_entities` 建立接触及所需集合。原间隙为 1，各次原生检查均返回零穿透。随后用 `mesh_ops` 将部件 42 沿 Z 平移 −1.4，构造重叠量 0.4。检查过程保持两份输入的字节不变。

在 `data.contact_check` 中核对 `native_count`、`max_depth`、`nodes` 和按方向分列的对照。正数触发另一个串行原生作业，导出并核对 `nodal-penetrations.txt`。检查成功执行且检测到穿透时，领域检查结果为 `check_status=failed`。只在完整通过日志、计数和向量复核后保留报告。原生执行和领域检查分别记录。

* A 到 B 的主机候选与原生结果逐一对应，101–109 号节点均沿 −Z。节点集检查覆盖显式 9 个节点，四种面接触检查覆盖 A 侧 26 个外表面节点。
* 四种面接触还报告 B 侧节点 38，方向为 +Z。这解释了早期主机单方向 9 个候选与原生 10 个节点的差异。B 到 A 的主机近场计算只评估 50 个节点中的 18 个，另外 32 个未搜索。虽与原生节点 38 一致，`complete=false` 仍保留，不对未搜索节点作无穿透判断。节点集对部件不输出反向估计。
* 各方向向量误差均在 1.1e−5 以内。面片集合读数为 0.4，其他三种面接触的反向读数为 0.399994。各配方的五版向量文件分别逐字节相同。

## 原生记录与复现

在隔离桌面中的 4.13 图形界面，针对新增的三种形式逐一选中既有接触 1，启用 Penet，关闭 Crossed Edges，仅执行 Check。未添加第二条接触、修改接触或执行修复。界面记录中的侵蚀接触使用部件 2 / 1，另两种接触使用集合 1 / 2。先按原编号独立导出向量，再将已核实的两处编号参数换为表中数值。两次结果相同。界面标题为 4.13.4，文件版本为 4.13.0.1。[复核记录](recipes.json)的 `gui_records` 保留原命令、选项、截图摘要、输入和向量摘要。该组观察与后续五版配方运行分别计数。

每版独立指定可执行文件及空目录，串行运行以下目标可复测全部五种形式。

~~~text
python -m pytest tests/test_contact_check_recipe.py::test_contact_check_native -m native --run-native --native-strict --native-executable "<LS-PrePost.exe>" --native-output "<new-dir>"
~~~

仅复测[先前两种形式](../p06-contact-recipes/report.md)时，使用两个目标 `"tests/test_contact_check_recipe.py::test_contact_check_native[parts]"` 和 `"tests/test_contact_check_recipe.py::test_contact_check_native[nodes]"`。当前文件另有 `check_model` 的单独测试入口，本批仅计 `run_recipe`。

五次实测采用干净提交 `2ff49dce12ec213b0e5f0959ad4149cbeb2840ef`、树 `e4ebdd9b261fb986ec138cd0a6b6cbdc3e9f4dd0`。每版 5 个建模流程、10 次检查、15 个串行原生作业，五版共 75 个原生作业，另有 75 个程序准备和 75 个模型编辑作业。均通过独立 Windows Job，以 `c -nographics` 运行。可执行文件大于 64 MiB，作业清单记录大小与修改时间。归档的 SHA-256 来自核实清单身份后再次完整读取文件，并与执行前计划及前次实测逐版核对。三个新增的配方仅在复核后更新执行模式和版本声明。

文件版本为 4.10.0.1、4.11.0.1、4.12.0.1、4.13.0.1 和 4.14.0.1。首版安装目录标为 4.10.11。前两版固定字段为 4.9.0.1，保留冲突与 `runtime_verified=false`。结果限于表列输入、显式集合和向外的实体外表面。没有验证 RUNC、任意多接触、其它面类型组合、壳厚、实际侵蚀过程、自动修复或求解器行为。
