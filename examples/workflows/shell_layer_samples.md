# Q02 离线核对多存储点壳的上、中、下层

同一部件在同一状态有多组 [tensor_sampling](tensor_sampling.py) 原生采样时，使用
[shell_layer_samples](shell_layer_samples.py) 复核三层各自对应的存储点。全程只读，不启动
LS-PrePost，不运行求解器，不出图。需要项目的 `results` 和 `pydyna` 依赖。

## 准备输入

- 指定原始关键字主文件、完整 d3plot 主文件及续卷、采样时的 LS-PrePost 文件和文件版本。
  保留采样时的路径和原始文件。程序只读取可执行文件以核对身份。
- 至少两组已保存的采样目录。每个目录需保留 `comparison.json` 和 `work/jobs` 原始作业，
  包括输入副本、脚本、命令回显、掩码和两张六分量表。只有读取器导出的数据不能判层。
  程序直接重读 d3plot，不依赖旧的读取器 CSV 或 NPZ 判层。
- 所有采样使用相同的 `--family shell`、`--part-id`、`--state` 和完整的
  `--selectors mid inner outer`。各组 `--entity-ids` 是互不重叠的用户单元号，
  合并后恰好覆盖该部件本态的全部存活壳。总数为 2 至 1,000。单组可有候选并列，
  即原记录可以是因并列而产生的 `rejected`。缺少作业、单组无匹配或混用不同状态均会失败。
- 限单一网格、显式用户编号、有效删除标记和普通线性壳。完整参考网格须能与关键字文件按
  用户号核对，包括已删除的壳、节点坐标、节点顺序和部件归属。选定部件需有唯一的材料及
  壳截面声明、明确的正整数 NIP 和 MAXINT，二者与结果头及实际存储点数完全相同，范围
  4 至 99。暂不支持面内四高斯点、需要折算的积分规则或相邻态时间容差重叠的情形。

## 用法

在项目根目录运行。以下变量换成本机原始输入、原始采样目录和对应的实际版本。状态和存储点从 1 开始。
示例中的部件号和状态号只演示参数写法。

~~~powershell
python -B -m examples.workflows.shell_layer_samples "$case/d3plot" `
  --model "$deck/input.k" --part-id 17 --state 2 `
  --binary "$exe" --version 4.13.0.1 `
  --sample "$archive/group-a" --sample "$archive/group-b"
~~~

成功时标准输出为 JSON。失败时命令返回非零退出码，不输出合格映射。先核对
`family_sha256`、`deck_sha256`、`file_version`、`state`、`time`、`part_id`、
`live_user_ids` 和 `excluded_user_ids`，再查 `mapping`。上、中、下是沿壳面方向使用的
原生选择器 `outer`、`mid`、`inner`，不表示全局高度或积分点顺序。应力、时间均保留
`as_stored`。比较原生 DataCenter 与存储坐标下的六个带符号分量，不旋转坐标，不解释 CMPFLG。

## 如何判定

每组按用户号对齐所有行，逐分量使用原容差
`1e-6 × 该组该原生分量的最大绝对值 + 2e-5 × 当前存储值的绝对值`。
例如两组的 `outer` 分别匹配第 1、2 点和第 2、3 点，交集只有第 2 点。
另外两层也必须各自唯一，且三层命中不同点。再对全体存活壳独立执行产品的六分量判定，
要求三层均唯一且与交集一致。全零并列、单一分量超差、交集为空、全体复查并列或同点冲突都拒绝。
`samples` 和 `full_part` 保留两级比较，`receipts` 保留各组原始状态、作业号和文件摘要。

映射仅适用于本次结果族、程序版本、部件、状态和存活壳。其他状态需另行验证。
使用 [render_fringe](../../docs/decisions/evidence/q02-auto-point/report.md) 出图时仍须执行原有
标量、图名、图例极值和零刻度检查。离线匹配不能证明图片合格。
