# 修正 MATSUM 部件头后重读原生结果

提交 `ba182e30` 修改了 ASCII MATSUM 对部件头及续行的处理。针对实际使用该读取器的请求，另行[通过两种 MCP 入口复测](boundary-d73.md)。以下两组在提交 `2d5d432e` 上运行过 LS-PrePost，现用修正后的程序重读原始文件、生成批处理命令并核对存档结果。本次复核未启动新的原生作业。

| 既有原生作业 | 不经过修改处的原因 | 本次离线核对 |
| --- | --- | --- |
| [五版 ASCII GLSTAT](../q12-sliding-ratio/direct-d72.md) | 15 个请求均关闭部件读取。原生 ASCII 核对拒绝带部件的请求。 | 重读 116,765 个点，核对程序、通道标题、XY、CSV 和主机能量表。[回执](ascii-offline-d73.json) |
| [五版双入口 binout](../q12-sliding-ratio/binary-d72.md) | 20 个请求从二进制文件族读取 GLSTAT 与 MATSUM。 | 重读 527,620 个点和 82,880 行部件表，核对分片归属、原生表、命令和主机表。[回执](binout-offline-d73.json) |

复核时禁止调用 ASCII 的部件读取函数。对照存档 SCL 时仅替换两个暂存路径，随后逐字节核对脚本。[范围验证](../../../../tests/energy_reader_evidence.py)对比两个提交的源文件，检查能量工具分派不变，并重建部件读取器的四处确切差异。[反例](../../../../tests/test_energy_reader_evidence.py)覆盖额外代码行、其他读取器和请求参数变化。
