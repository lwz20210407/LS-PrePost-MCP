# Q06 冲孔翻边算例的刚体位移

2026-12-27 在干净提交 `8efc07c5290709cfabffbe11b0b29e7fccf75ac0` 上复测。输入来自 Korenek 等人发布的 [Data4Collar V1.0.0](https://zenodo.org/records/18400421)，[DOI 10.5281/zenodo.18400421](https://doi.org/10.5281/zenodo.18400421)。从 `simulation.7z` 按字节范围读取目录及所需压缩块，取出 `simulation/V01-XX.7z` 内的 `V01-XX/V01-01/binout`。仅核验了这一成员，未校验完整外层压缩包。原始数据未入库。

| 核对项 | 实测值 |
|---|---|
| 文件大小 | 104,315,871 字节 |
| 成员 CRC32（十进制） | 3990087143 |
| 输入 SHA256 | `bd61adee2b9ed07d6ed18cc192f9c7cf0234e0786aafe4d1be999d0a29523387` |
| compact 作业 | `18b756d1c28a41df874a5b22f2429d5d` |
| full 作业 | `729a6bdec3af49bba7c3b6a84c282f3c` |
| 两份 CSV 的 SHA256 | `bb155529109aa7f57fd16988b35a3b3c98b10311773a880cd62e315361132709` |

## 失败与修复

在 `28a911e` 上，`extract_database` 以三列位移对应 30,003 个存储 ID 为由拒绝读取，未生成产物。该文件在每个状态单独存储刚体 ID，10,001 组 ID 的顺序均为 2、3、4。修复后先核对各状态的 ID，再将三列位移与刚体对应。不能由第一行推定其他文件的状态顺序恒定。

[公开数据回归测试](../../../../tests/test_rbdout_collar.py) 在两个独立工作目录通过 MCP 调用 `extract_database`，指定 `database=rbdout`、`component=global_dy`、`entity_ids=[2,3,4]`。以底层 LSDA 逐状态读取的 `time`、`ids`、`global_dy` 为参照，绕开上层数组拼接逻辑。每个入口输出 30,003 个数据行，逐行转回数值后全部相等。两个入口均保持输入摘要不变。

刚体 2、4 的该方向位移全程为零。刚体 3 有 10,000 个非零值，末状态时间为 0.0021980160000058782，位移达到最大值 11.100000021092827。时间、长度沿用模型单位，未推定秒或毫米。

## 复测

在仓库根目录将 `LSPP_COLLAR_V01_BINOUT` 设为解压后原件的绝对路径，使用安装了 LASSO 和 MCP 的项目环境运行下列命令。

```powershell
python -B -m pytest -q tests/test_rbdout_collar.py tests/test_rbdout_binout.py
```

本次 12 项通过。未提供原件时，公开数据测试会跳过。本项验证主机侧的 MCP 提取和逐状态读回，未运行 LS-PrePost，不能用来判定五版原生兼容性。
