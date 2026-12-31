# A08 轴对称圆棒拉伸输入与夹具运动复核

[installed_tensile.py](../../../../examples/workflows/installed_tensile.py)用于生成试验输入并在求解前检查两端夹具。使用者提供目标工程应变百分数和名义应变率，客户端核对时间尺度、运动方向及网格，给出由速度曲线积分得到的两端相对位移。试件标距应变、应力曲线、材料适用性和试验标准符合性仍需独立评估。未运行求解器。

## 运行

从代码仓库根目录使用包含 PyDYNA 的项目环境。`$templates413` 指向本机已获授权的 LS-PrePost 4.13 安装中的 `templates` 目录。`$exe414` 代表待验证的 4.14 可执行文件。每次输出使用安装目录外的新文件夹。

```powershell
python -m examples.workflows.installed_tensile --template-root "$templates413" --strain-percent 20 --rate-per-s 10 --profile compact --output local-tensile-20
python -m examples.workflows.installed_tensile --template-root "$templates413" --strain-percent 10 --rate-per-s 20 --profile full --output local-tensile-10 --native-executable "$exe414"
```

第一行只在主机生成模型。第二行在主机核对通过后，额外使用指定安装串行调用 `inspect_model` 和 `export_keyword`。输出目录中的 `summary.json` 给出参数、运动量和作业编号。`work/jobs/<generation>/model.k` 与旁边的 `parameters.json` 是生成的输入及其参数。原生另存的模型在 `work/jobs/<native.jobs.export_keyword>/model.k`。安装资产、派生模型和原始日志均留在本机。

## 约束和核对方法

- 沿用[安装资产适配](../a08-installed/report.md)。客户端经 `list_installation_assets`、`find_recipe`、`describe_installed_template` 比较相对路径身份、模板与使用说明的两个文件摘要，以及新旧入口的七个参数，再以固定内容摘要的引用调用 `run_recipe`。只允许已核对的 4.13 模板 `template-c68cce6e99ea8f8b`，不套用其他版本同名模板。运行程序版本可以与模板来源不同。
- 安装说明的单位为 mm、ms、kg。输入 1 至 30 的整数应变百分数，除以 100 得到 `MAXE`。输入 1、2、5、10、20、25、50 或 100 s⁻¹，除以 1000 得到以 ms⁻¹ 表示的 `SRATE`。这是本示例的数值范围。负值和任意小数不在范围内。探查中 25.1% 和 111 s⁻¹ 虽能生成文件，复读 ELOUT 时却未通过 PyDYNA 的 DT 字段一致性检查。
- 模板按 `1.05 × MAXE / SRATE` 计算终止时间。用 `KeywordDeck` 重新核对终止卡、曲线横纵向缩放、五个输出间隔及 D3PLOT 的 NPLTC。每个间隔应为终止时间的万分之一。NPLTC 是输入设定，实际输出帧数未验证。
- 上下两个节点集各有 15 个节点。两组沿 Y 的规定速度大小相同、方向相反。曲线终点位于终止时间的两倍处，积分在终止时间处截断，最后一个被截断的线性区间按两端速度计算。相对位移为单侧行程的两倍。这些值描述规定运动，不能直接当作试件变形结果。

| 请求 | 终止时间 ms | 每侧行程 mm | 夹具相对位移 mm |
|---|---:|---:|---:|
| compact，20%，10 s⁻¹ | 21 | 5.3865 | 10.773 |
| full，10%，20 s⁻¹ | 5.25 | 2.69325 | 5.3865 |

## 实测范围

[主机记录](observations.json)来自源码 `b017fa74d917a125c60bd52605eeee14b0807165`。表中两项通过实际 MCP stdio 执行。另用安装适配器的 `render_template` 与客户端的 `inspect` 逐个验证 30 × 8 个参数组合，240 份模型摘要各不相同，全部通过字段和夹具检查。两版客户端本地复读结果相同。汇总摘要按百分数、应变率递增排列，每行拼接两项整数、Windows 下生成文件的 SHA-256，以制表符分隔，每行末尾保留 LF。该组合扫描仅覆盖主机。

[原生补充记录](native.json)来自源码 `c2c26ff3e1dbb299c0ad536a7e4790727daa1249`，继续使用 4.13 模板。最初客户端只允许 4.10 至 4.13，第一次请求 4.14 在启动前被拒绝，没有生成作业。补充客户端只增加了与本次文件摘要匹配、三个版本资源均为 4.14.0.1 的这一份程序，保留执行时的 `best_effort` 标识。两个客户端各自的 SHA-256 见记录。

4.13.0.1 使用初版客户端，4.14.0.1 使用补充客户端，分别执行表中两项。四份生成模型均与对应的主机记录逐字节相同。八次原生调用均为无图形批处理，读到 769 个节点、662 个单元、1 个状态和部件 1。四份导出由主机复读壳连接、材料与截面引用、节点集、规定运动、时间和曲线，节点坐标最大差均为零。字段值由主机读取原生另存文件确认。模板继续按候选处理，未据此认定其他模板、其他安装或求解流程通过。
