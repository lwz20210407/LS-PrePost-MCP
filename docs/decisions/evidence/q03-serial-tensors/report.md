# Q03 一次调用核对整组应力张量

在干净提交 `76a39ca33175919c4687caa6ad59f5d7af8fdf6f` 上，使用本机 LS-PrePost 4.10.11、4.11、4.12、4.13、4.14 串行实测。可执行文件报告的版本依次为 4.10.0.1 至 4.14.0.1。[脱敏记录](observations.json)按文件版本保存输入族、执行程序、原生子作业、有效掩码和逐批数值。相同案例在五版上的原生六分量表一致，成功交付的 CSV 和 NPZ 也分别逐字节一致。

## 使用方法

从[蜂窝压溃算例](https://github.com/trailblazingfive/honeycomb-crushing/tree/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd/ls-dyna-model)按记录准备原始三卷结果。选择运行配置和可执行文件后，在 full 配置下直接调用 `extract_field`。将路径换成许可目录内的实际入口。输出模型原有应力单位，数值保留原有坐标系，不执行单位换算或局部坐标转换。

~~~json
{
  "path": "honeycomb/d3plot",
  "family": "shell",
  "quantity": "stress",
  "state": 7,
  "part_ids": [1],
  "mask": "alive",
  "units": "as_stored",
  "output_format": "both",
  "native_check": true,
  "stored_point": "auto",
  "native_sampling": "mid"
}
~~~

对 [Ansys 穿板结果](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)准备全部 17 卷。compact 配置的调用入口为 `lspp_run_operation`。

~~~json
{
  "operation": "extract_field",
  "execution": "direct",
  "arguments": {
    "path": "d3plot_projectile/d3plot",
    "family": "solid",
    "quantity": "stress",
    "state": 16,
    "mask": "alive",
    "units": "as_stored",
    "output_format": "both",
    "native_check": true,
    "stored_point": 1,
    "native_sampling": "mid"
  }
}
~~~

实体样本只存一个点，`mid` 在这里表示原生默认实体取值。命名壳层仍需根据当前模型、状态、部件和全部六个分量实际匹配，每次重新判定。

## 五版共同结果

| 原始数据范围 | 每版进入完整结果的行数 | 每版实际读取的原生行数 | 每版实际原生批次 | 最大绝对差，模型单位 |
| --- | ---: | ---: | ---: | ---: |
| 蜂窝 Part 1，第 7 态 | 10,200 | 10,200 | 11 | 7.961053565144539 |
| 穿板全部实体，第 16 态 | 5,050 | 5,050 | 6 | 1.7748099517822524 × 10⁻⁹ |
| [qd-cae 拉伸初态](https://github.com/qd-cae/qd-cae-python/tree/805e19645c2acaf8725194a0803e2e86fda7201d/test) | 0 | 1,000 | 1 | 三点同值，拒绝 |

每版蜂窝 61,200 个应力分量、穿板 30,300 个应力分量与原生读取都有非零数值差。按每批每个分量计算，容差为存储值绝对值的 2 × 10⁻⁵ 加该批原生分量最大绝对值的 10⁻⁶。两例的最大差值与对应容差之比均小于 0.00553。蜂窝各批和全体只匹配点 1，点 2 和点 3 各有 10,200 行失配。穿板 5,664 个实体中有 614 个在该状态已删除，按共享物理删除掩码排除。原生批次只申请留存的用户 ID。完整输出按读取器的原始 ID 顺序排列。

拉伸反例共有 4,696 个存活壳，计划分 5 批。首批 1,000 行的三组候选应力均为零，无法唯一识别。每一版都返回失败，`error.native_batches` 记录第 1 批及其子作业，后四批未启动。父作业没有数据预览、CSV 或 NPZ。全体 d3plot 候选值另用离线读取确认均为零。

## 资源和失败处理

一次调用只处理一个状态，每批最多 1,000 个用户 ID，合计最多 100,000 行。所有批次原始输入副本合计不得超过 1,000 个文件或 2 GiB，启动前还检查暂存空间。蜂窝 11 批的输入副本合计 333,504,512 字节，穿板 6 批合计 92,282,880 字节。该预算只涵盖输入副本，磁盘还需容纳日志和导出件。

只消费 `status="succeeded"`、核对项通过的父作业 `artifacts`。子作业保留在 `jobs.tensor_batches`，便于定位失败。每批绑定输入副本、脚本、回显、原生 CSV、标准 CSV 和回执。经过全部复核后，同目录下暂存的文件通过一次目录重命名发布。缺行、重复 ID、跨批点号变化、先前批次文件被改动或第二种格式写入中断都必须阻止发布，见[故障注入测试](../../../../tests/test_tensor_batches.py)。

## 标题警告与核验边界

只有蜂窝输入触发 LASSO 2.0.4 的标题警告。入口文件偏移 1,012,632 处的 90000 号记录有 72 字节副标题，索引 34 是无效的 UTF-8 起始字节 `0xbf`。解码器读取 `title2` 时捕获异常，每次完整请求在重复读取中留下 28 条警告。原始输入未改写，未猜测字符编码。副标题内容及其图像显示均未验证。

较早的 90001 号记录位于偏移 1,012,456，两条 Part 记录的编号和标题原始字节均与读取器返回值相同。数值 Part 1 和 3 分别拥有 10,200 和 1,443 个壳，七态应力数组形状为 `(7, 11643, 3, 6)`。此次选择依据文件族摘要、物理掩码、数值编号和时间，不依赖标题文本。

独立复核直接读取各版原生及标准 CSV，再按用户编号与 d3plot 取值比较，逐行解析导出 CSV 并禁用 pickle 读取 NPZ，同时核对各分量极值、ID、元数据和掩码。复核与产品共享 LASSO 解码器，原生对照使用 LS-PrePost SCL。另见[五版小选择及五点歧义](../q03-automatic-layer/report.md)和[记录回归](../../../../tests/test_serial_tensor_receipts.py)。
