# 保存前核对节点集的原生顺序

当后续操作依赖成员次序时，使用 [native_node_order.py](native_node_order.py) 检查现有集合。工作流读取目标 SID 对应的实际卡片。ADD 仍引用原有子集合，显式 LIST 仍保存逐项编号。两种定义分别检查，不会自动转换。普通 `save_model` 和 `create_entities` 的语义保持原样。

## 试用自建模型

[六节点样例](../native/node_order.k)中的 101 号 LIST 包含 121、37，202 号 GENERATE 包含 11、37、89。下表列出按引用顺序取首次出现的成员。501 是独立校验用的全节点 LIST。

| SID | 源卡 | 预期次序 |
| --- | --- | --- |
| 303 | ADD，依次引用 101、202 | 121、37、11、89 |
| 304 | ADD，依次引用 202、101 | 11、37、89、121 |
| 305 | 显式 LIST | 121、37、11、89 |

在项目根目录使用完整依赖、指定的 4.13 构建和独立输出目录。三个命令应逐个执行，最后一个用于检查顺序不一致的情形。

```powershell
python -B -m examples.workflows.native_node_order --run-native --executable "$env:LSPP_EXECUTABLE" --model examples/native/node_order.k --witness-sid 501 --sid 304 --expected 11 37 89 121 --output "$env:TEMP\order-304"
python -B -m examples.workflows.native_node_order --run-native --executable "$env:LSPP_EXECUTABLE" --model examples/native/node_order.k --witness-sid 501 --sid 305 --profile full --output "$env:TEMP\order-305"
python -B -m examples.workflows.native_node_order --run-native --executable "$env:LSPP_EXECUTABLE" --model examples/native/node_order.k --witness-sid 501 --sid 303 --profile full --output "$env:TEMP\order-303"
```

## 如何读结果

1. 先从原始定义计算有序成员。如果提供 `--expected`，逐项核对给定的用户 ID。
2. 从同一原生进程取完整节点表和双向 ID 映射，再读取见证集合及目标集合的原始槽位。要求每个用户 ID 均可往返，独立的 501 号 LIST 还必须按声明的次序还原全部节点。
3. 首次原生顺序不符时，命令以非零状态退出并写入 `rejected.json`，不会调用 `save_model`。原始模型和失败观测保留。若工程需要固定顺序，可以另行调用 [ordered_node_sets.py](ordered_node_sets.py) 创建独立 LIST 快照。快照不会随原有子集合更新。
4. 首次检查通过后才另存副本。原生直接重开后，重新核对保存件的定义、文件字节、注册表和成员槽位。成功时 `summary.json` 中的 `main` 给出相对于输出目录的保存路径。只将带有成功记录的文件用于后续操作。

## 适用边界

本工作流对经过二进制摘要核验的 LS-PrePost 4.13 构建开放。限自建的单文件节点模型和简单的 LIST、ADD、LIST_GENERATE 定义，不含单元、其他物理卡片或 INCLUDE。模型须有 2 至 10,000 个正整数短格式节点 ID，另有一张未按 ID 升序排列的全节点 LIST，每个节点恰好出现一次。该校验不会把任意构建返回的槽位直接当成用户 ID。其他模型和版本仍需单独验证。
