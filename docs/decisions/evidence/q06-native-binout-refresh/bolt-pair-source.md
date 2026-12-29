# Bolt B 的输入与并行求解来源

[语料清单](../../../../tests/corpus/manifest.yaml)把 `mpp_binout` 指向 Bolt_B_Explicit。核对同工况单机结果前，需要先区分模型输入、并行求解输出和同一结果的其他副本。

## 已核对的原件

- [官方显式模型](https://lsdyna.synopsys.com/explicit-bolt-type-b/)的[下载包](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_B_Explicit.zip)仅包含四个 K 文件。解压后的主文件 `mainboltbexpl.k` 和 `includes.k`、`bolted_connection_b.k`、`control_explicit.k` 均与[公开求解目录](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit)逐字节一致。官方算例介绍中的 R9.2 双精度指输入示例的测试环境。
- 公开求解目录的 [d3hsp](https://github.com/9AE52/editOpeniGame/blob/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit/d3hsp#L5385) 与 [mes0000](https://github.com/9AE52/editOpeniGame/blob/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit/mes0000#L698) 均记录了 R12.1-190-gadfcdf9018、单精度 I4R4、8 个 MPP 进程和正常结束。编号 0000、0004、0005、0007 的四个 binout 和[五版核对记录](binary-56.json)使用相同的文件散列。该目录的 glstat 也标记为 MPP。
- [同一仓库的模型目录](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/Examples/Models/Bolt_B_Explicit)只包含 103 个 d3plot 族文件。每个文件的 Git blob 标识都与求解目录中的同名文件相同。检查的三个公开分支也指向同一份求解目录。

## 尚缺的对照

这些来源能确认该工况的输入和 MPP 输出，未提供可与之配对的独立 SMP 原始结果。把已有分片拼成一个文件、使用同一求解的 glstat，或更换模型都无法检验同工况的求解结果是否一致。

[来源清单](bolt-pair-source.json)保留了输入归档、关键文件标识、并行求解日志行号及所查分支的固定提交。单机参考仍为空。此次复核未启动求解器，未改变 Q06.3 的状态。
