# 026 跨装配结构单元归属核对

[原 LSTC 2bagstrim 存档](https://web.archive.org/web/20240110133159id_/https://ftp.lstc.com/anonymous/outgoing/hao/sale/models/meshtrim/2bagstrim.tar) 的 5 个源文件含重复装配、编号偏移与平移。相同的单元 ID 1 分别出现在壳和实体中。要回答它属于哪个 Part，必须先确定结构类型。

## 核对结果

[四个版本的复核记录](observations.json)中，每版分别执行一次空模型 SDK 类型测量和一次参考坐标读取，共 8 次新原生作业。LS-PrePost 4.10、4.11、4.12、4.13 都读到壳和实体类型编码 2、3。每版实际读回 797 个节点的用户 ID 和参考坐标。与源卡展开候选值比较，最大绝对误差均为 4.768371586472142×10⁻⁸ 模型长度单位，预设上限为 10⁻⁶。

结构归属表由源卡与该算例明确的装配偏移重组得到。逐版重新计算完整节点 ID、参考坐标、连接和带类型的部件归属摘要，四项均与[同一版本已验证的原生整模指纹](../p11-cp936/native.json)一致。690 条是重组结果，原生并未逐单元返回这些归属记录。四版共用同一份输入，不能累加为独立单元数。底层进程合同均保留 unverified，外层操作均为 succeeded。另行核对了原始响应、命令文件、作业身份、安装版本、配置、输入树、测量值和指纹。

| 从 main.k 第 3 行进入 mesh.k 后的引用 | 节点数 | 结构单元 | 全局 Part |
|---|---:|---:|---:|
| 第 2 行 → mesh_sale.k | 7 | 0 | 不判断 ALE |
| 第 11 行 → mesh_lag.k | 305 | 294 壳 | 3 |
| 第 16 行 → mesh_lag.k | 305 | 294 壳 | 4 |
| 第 23 行 → mesh_dummy.k | 180 | 102 实体 | 1001 |

mesh_lag.k 第 14 行的局部壳单元 1 经两条不同引用边产生壳单元 1 和 1001。对应节点分别为 9、1、2、10 与 1009、1001、1002、1010。mesh_dummy.k 第 15 行的局部实体单元 1 仍为实体单元 1，连接节点为 2001、2002、2008、2007、2037、2038、2044、2043。壳与实体共有 102 个重叠单元编号。

## 如何解释原模型检查

在 6101b1989e563b864760452e253db94e09db0b39 上，model_info 的源 Part 卡片包含两次局部 PID 3。它将 mesh_sale.k 第 5 行和 main.k 第 116 行的 SET_PART_LIST 中的 4 标记为悬空，check_model 则报告节点 ID 不唯一。结构归属核对找到了包含 294 个壳单元的装配 Part 4。这里只证实集合所引用的结构部件存在，保留了源卡片检查结果。未验证原生集合成员表、ALE、约束语义、材料截面或求解器响应。

## 复验

指定存档中原始 main.k 和已登记的二进制版本，使用相同私有配置输入。按项目约定将当前树的 src 与根目录加入 PYTHONPATH，准备新的本地输出路径。示例会启动两个无图形进程。省略 --family 对编号 1 的查询会在启动前因歧义而拒绝。

~~~powershell
$script = 'examples/workflows/assembly_026.py'
python -B $script $main --native-executable $exe --output "$out/first" --element-id 1 --family shell
python -B $script $main --capture "$out/first" --output "$out/second" --element-id 1 --family solid
python -B -m pytest -q tests/test_assembly_026.py
~~~

本轮实测先用独立采集脚本调用相同的 run_script 和 list_nodes 接口，再以示例的 --capture 路径复核四版原始收据。--capture 读取原机完整作业目录和原安装，不新建原生进程。elements.json 提供全部结构归属，verified.json 标明证据性质及所选单元。离线测试覆盖跨类型冲突、交换部件、连接顺序、坐标细微变动、重复节点与跨版本错配。示例固定到该 026 树和原生参考，未扩展到未知装配。
