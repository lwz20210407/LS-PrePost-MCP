# 两个主文件共用属性时，改参、另存与原生读回

[plate_parameters.py](../../../../examples/workflows/plate_parameters.py) 演示如何按名称改主文件参数，保留共享 INCLUDE，再核对每个 Part 实际读到的材料编号、壳截面和厚度。模型来自公开的 [evtodorov/rfsmodels plate](https://github.com/evtodorov/rfsmodels/tree/HEAD/plate)。只接受[前次登记](../p11-shared-include/host.json)的两个主文件和五个子件。请保留上游字节、换行及 includes 目录，使用无链接的独立普通文件。这里不分发第三方模型或原生导出的副本。

| 案例 | 主文件 | 原 THK1 / THK2，mm | 改后 THK1 / THK2，mm | 原 MID → 改后 MID |
| --- | --- | --- | --- | --- |
| 043 | plate_2_20_20.k | 2 / 2 | 1.5 / 2.5 | 2 → 1 |
| 072 | plate_1_30_30.k | 3 / 3 | 3.25 / 2.75 | 1 → 2 |

同一主文件的两个 Part 使用相同的 MAT。Part 1 的 SECID 为 1，1,216 个壳使用 THK1。Part 2 的 SECID 为 2，1,215 个壳使用 THK2。两张截面的 ELFORM 均为 12。单位来自主文件的 KG-MM-MS-KN-GPA-J 声明。用两种不同的厚度能检出误用另一个 Part 厚度的错误。

## 运行

从仓库根目录使用安装了项目 pydyna 可选依赖的 Python。把 `$base` 指向上游 plate 目录。先检查主机改参结果，再将 `$exe` 设为已初始化的本地 LS-PrePost 可执行文件路径，按需调用第二条命令。输出选择已有父目录中的新目录，位于模型目录之外，建议本地短英文路径。每次都使用独立的 Python 进程串行执行。

```powershell
python -B -m examples.workflows.plate_parameters --base "$base" --output .\plate-preview
python -B -m examples.workflows.plate_parameters --base "$base" --output .\plate-check --native-executable "$exe"
```

两条命令分别从原件重新生成。自定义时两次传入同一组覆盖选项，例如 `--plate-043 2.125 1.75 1 --plate-072 3.5 3.125 2`。顺序为 THK1、THK2、MAT。此对照要求两厚度都改变、彼此不同且材料切换到已有的另一编号。厚度以正十进制输入，整数部分一到两位，小数部分最多三位。输入格式限制不代表这些尺寸具备工程合理性。

- 只做主机检查时查看 host.json。每棵树通过 edit_job 定位 `work/jobs/<edit_job>/deck/` 下的改参副本。P02 的三项 set_parameter 在一个作业内提交。按字节检查仅主文件第 6 行三个数值区发生变化，其余五个文件逐一比对 SHA-256。
- 启用原生检查时，两个根都成功才生成 verified.json。真正保留 INCLUDE 的另存结果在 `work/jobs/<save_job>/deck/`。两个 save-NNN.json 保留原始观测与检查明细。每个物理字段检查目录按 job_id 定位，里面的 numeric.k 仅用于测量，所有参数已展开。请保护本机日志和私有配置副本，分享时使用脱敏摘要。
- 若失败，保留现场并检查 process.json、lspost.msg 和保存回执。底层进程的 unverified 只表示它没有执行领域检查。退出码零也可能伴随读写失败。不得把残留文件当成已通过的另存结果。

## 怎样核对

1. 登记两个根，确认它们经同一路径引用 includes/plate_properties.k。主机端由 KeywordDeck 和 geometry 校验两棵树的参数引用、Part 与截面字段和壳单元连接。每个根单独编辑，源树前后摘要不变。
2. 对原件、改后待存件、另存重开件分别复制六个文件至独占作业目录，逐个比对摘要。每阶段新启一个无图形 LS-PrePost 进程，以相对文件名读入原始树。SCL 的 [Data Center](https://ftp.lstc.com/anonymous/outgoing/lsprepost/SCLexamples/lsppscripting.pdf) thickness 直接返回壳厚度。按内部下标取用户单元 ID，再查所属 PID。导出的 CSV 必须覆盖全部 2,431 个壳，ID 不重复、不漏点，PID 与来源一致。客户端逐个厚度的相对容差为 1e-6。此批默认值的独立复核为十进制精确相等。
3. 同一个原生进程执行 [Save Keyword](https://ansyshelp.ansys.com/public/Views/Secured/corp/v271/en/lsdyna_prepost/lspp_ug_cmd_index_basic_cmd.html)。使用 [Parameter names](https://ansyshelp.ansys.com/public/Views/Secured/corp/v252/en/lsdyna_prepost/lspp_ug_pd-settings.html) 数值输出模式，仅在本次作业的独立配置副本中设置 outdyna_parameter 为 0，调用结束恢复调用方的环境变量。要求导出件独立、无参数、无 INCLUDE。主机从原生写出的数字字段核对每个 PID 的 MID、SECID、ELFORM、T1 到 T4 与壳单元连接。MID 和 SECID 的证据来自原生数值化导出，未使用 SCL 直接查询它们。
4. 标准 save_model 另外执行两次 inspect_model。保存前使用规范化只读快照，重开时直接以另存根目录为工作目录，按原名读取真实六文件树。要求源树未变、保存字节一致、计数一致和 Part 集一致。在原生重开验证之外，再对已保存的同字节副本独立执行第 2、3 步。

## 范围和回归记录

[脱敏实测记录](readback.json)给出干净产品源码、外部工作流的 LF 摘要、模型摘要、原生命令日志版本、可执行文件摘要和逐阶段作业标识。四个版本的修订后批次共 8 次 P02 编辑、8 次 P11 保存、16 个 inspect_model 进程和 24 个物理字段检查进程。独立复核所有 58,344 条厚度、48 个 Part、192 个角点厚度槽，并检查每棵树的 2,546 个节点计数和两个 Part ID。同一改后工况的 SCL 厚度 CSV 在四版保存前与重开后均逐字节一致。命令日志记录的版本依次为 4.10.11、4.11.3、4.12.0、4.13.4。文件资源版本单独保留。

两个早期失败均有记录。4.13 对绝对导出名附加临时前缀，无法生成目标文件，改为固定相对文件名。4.10 用绝对路径打开子目录下主文件时按进程工作目录寻找五个相对子件，全部落空。修订后所有版本都把主文件与 includes 同放作业根目录，再按主文件名打开。失败作业没有纳入成功计数。

结论仅适用于这两个已登记的参考构形模型、这些参数和本次软件版本。没有调用 LS-DYNA 求解器。验证的是材料编号与截面引用、壳厚和网格连接。未检验材料本构常数、变形历程、单位换算、工况安全性或未登记装配，也不涉及 GUI 中尚未保存的更改。
