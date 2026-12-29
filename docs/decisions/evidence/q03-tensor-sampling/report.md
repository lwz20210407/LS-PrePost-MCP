# Q03 按单元用户 ID 核对原生应力层

在三个公开结果族上，把 LS-PrePost 原生 SCL 导出的应力六分量逐单元与所有候选存储点比较。对每个请求，仅当每个原生选择器各自匹配一个存储点，且各选择器命中不同存储点，才报告对应关系。本次没有根据层名、元素位置或积分点总数预先指定顺序。

## 实测范围

LS-PrePost 4.10、4.11、4.12 和 4.13 的下列三组结果一致。存储点从 1 编号，只适用于表中状态、单元和分量。成功匹配处的六分量最大绝对差为 0。

| 结果族与选择 | 存活单元数 | 存储点数 | 实测匹配 |
|---|---:|---:|---|
| [UQPy](https://github.com/chiaraf10/uqpy_test/tree/46f7206dd52c1d60e83e1abc8d81b9a2193bb3f4/dyna_test_2023_03_08_01_53_113621/run_0/InputFiles) 壳，状态 40，全体 | 75 | 3 | mid → 1，inner → 2，outer → 3 |
| [LASSO solid-int](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) 壳，Part 3000，状态 22 | 8 | 5 | mid → 1，inner → 2，outer → 5 |
| 同一结果族的实体，Part 1000，状态 22 | 8 | 8 | 原生编号 1 → 1 |

4.13 另外运行了三组探针。五点壳状态 22 的数字选择器 1 至 5 分别命中同号存储点。以下两组按预期拒绝。

- 五点壳状态 1 的应力为零，mid 同时命中全部五点。
- [HAT](https://github.com/Renumics/mesh2vec/tree/4b4b95ea465ea33a853728947fb34d374f5181e9/data/hat) 壳 Part 1，状态 3。读取器导出 3,800 个存活单元的 20 个存储点。对指定 8 个用户 ID，原生 mid 没有匹配任何一点。下文复核了四个面内高斯点的影响。

同一实体不同点的等效应力可能非常接近。例如单元 11 的第 1 和第 5 点 von Mises 分别约为 315.000039 和 315.000552。若仅比较等效应力，两点对该 Part 的全部 8 个 ID 都满足本次容差。单元 11 的 yz 剪应力分别为 −79.249077 和 +79.249229，六分量校验排除了第 5 点。等效应力仅供离线诊断。

[逐项结果](observations.json)记录 15 次客户端请求，其中 13 次获得唯一对应，2 次按预期拒绝。共包含 35 个原生作业和 94 次逐点 CSV 与 NPZ 导出。成功组按版本、状态和选择器重复计入 1,068 行、6,408 个应力分量，不能当作独立单元数。4.10 文件版本为 4.10.0.1，固定版本字段为 4.9.0.1。保留该差异及各版本清单中的可执行文件大小和修改时间。

## HAT 中层失配复核

本次复用了 4.13 作业 `0a8ada96` 的[原生六分量表](hat-native-mid.csv)，按用户 ID 对齐[八个单元的全部存储点](hat-slots.csv)。原始两卷的 SHA-256 与[输入清单](observations.json)一致。LASSO 读出的头部同时给出 `has_shell_four_inplane_gauss_points=true` 和 `n_shell_tshell_layers=20`。据此将每个单元的 20 个点按四组、每组五点排列，分别对四组中相同位置的点求六分量算术平均。

| 计算方式 | 与原生 mid 精确相等的分量数 | 双精度计算的最大绝对差 |
|---|---:|---:|
| 1、6、11、16 号点平均 | 48 / 48 | 1.863 × 10⁻⁹ |
| 2、7、12、17 号点平均 | 0 / 48 | 0.318031 |
| 3、8、13、18 号点平均 | 0 / 48 | 0.189672 |
| 4、9、14、19 号点平均 | 0 / 48 | 0.189672 |
| 5、10、15、20 号点平均 | 0 / 48 | 0.307600 |

精确相等按原始单精度计算，逐个核对 8 个 ID 的 6 个带符号分量。第一组的平均值与原生输出逐位相同。单独选取任何一个存储点时，8 个 ID 仍全部超差。对这次采样，四个面内高斯点对应位置的平均值能解释 `mid` 与单点的差异。此结论限于 HAT 的 Part 1、状态 3、这 8 个单元及这次构建。未将它推广为自动选层规则，原有单点拒绝结论保持不变。

[独立复核脚本](../../../../examples/workflows/hat_mid_review.py)可直接读取两张表，并将原生表还原为原始换行格式核对两个已归档的 SHA-256。指定公开结果文件后会核验原始文件、头部和逐点数值。本地另用保留的 20 个读取作业，将每种格式的 76,000 行分别与原始 3,800 个单元的 20 个点比对，CSV 与 NPZ 均一致。原生比对仍限于上述 8 个单元。本次仅离线复读，未重新启动 LS-PrePost。

~~~powershell
python -B examples/workflows/hat_mid_review.py
python -B examples/workflows/hat_mid_review.py --d3plot "$cases/hat/d3plot"
# 有历史作业目录时，还可比对当时保存的全部 CSV 和 NPZ
python -B examples/workflows/hat_mid_review.py --d3plot "$cases/hat/d3plot" --jobs "$out/h20/work/jobs"
~~~

## 复验方法

按 [输入清单](observations.json) 中每个结果族的 datasets 条目准备单独的本地目录，核对每个主文件和续卷的 SHA-256，文件名取 path。HAT 的原文件名前缀在本地去除。将干净检出的 src 和项目根目录加入 PYTHONPATH，安装项目读取器依赖。指定可执行文件时，使用该版本独立的 LSPP_CONFIG_SOURCE。每次使用新的外部输出目录。

~~~powershell
$client = "examples/workflows/tensor_sampling.py"
python -B $client "$cases/uqpy/d3plot" --family shell --state 40 --output "$out/s3" --native-executable $exe
python -B $client "$cases/solid-int/d3plot" --family shell --state 22 --part-id 3000 --output "$out/s5" --native-executable $exe
python -B $client "$cases/solid-int/d3plot" --family solid --state 22 --part-id 1000 --selectors 1 --output "$out/so8" --native-executable $exe
python -B $client "$cases/solid-int/d3plot" --family shell --state 22 --part-id 3000 --selectors 1 2 3 4 5 --output "$out/numbered" --native-executable $exe
python -B $client "$cases/solid-int/d3plot" --family shell --state 1 --part-id 3000 --selectors mid --output "$out/zero" --native-executable $exe
python -B $client "$cases/hat/d3plot" --family shell --state 3 --part-id 1 --selectors mid --entity-ids 1000001 1000502 1001004 1001505 1002009 1002517 1003019 1003521 --output "$out/h20" --native-executable $exe
~~~

省略 --native-executable 只检查原始数组、读取器和两种导出，不运行 LS-PrePost。原生请求调用既有 extract_native_fields 接口，按同一状态和用户 ID 提取六个带符号分量，核对实际 SCL、命令回显、输入文件族和导出行。读取端逐点调用 extract_field，沿用共享导出器和删除掩码。每个候选点的每个分量都要满足相对容差 2×10⁻⁵，另加该原生分量最大绝对值的 10⁻⁶。第 5、6 条命令预期退出码为 2，原因和逐点差异写入 comparison.json。

采集使用核心源码提交 6101b1989e563b864760452e253db94e09db0b39，示例客户端当时位于仓库外，单独记录文件身份。读回使用原始单位和存储坐标，不解释 CMPFLG。实体原生积分点 2–8 仍由现有合同拒绝。本轮未证明通用层序、任意坐标转换或其他后端的等价性。Q03 保持 partial。
