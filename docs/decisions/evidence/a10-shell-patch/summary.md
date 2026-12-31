# A10 当前公开索引重放（L1）

题集原样保留；这不是新独立留出集，也不是原生或工程正确性验证。

| 题集 | 性质 | f04843a 历史命中 | 本次命中 | API 命中 | 有效性 |
|---|---|---:|---:|---:|---|
| legacy_20 | historical_tuning | 14/20 | 18/20 | 4/4 | 登记修订/索引有效 |
| dev | historical_tuning | 22/30 | 23/30 | 2/5 | 登记修订/索引有效 |
| holdout_24 | previously_exposed_historical_evaluation | 16/24 | 17/24 | 3/4 | 登记修订/索引有效 |
| holdout_b | independence_unproven_historical_evaluation | 13/24 | 13/24 | 0/4 | 登记修订/索引有效 |

公开 API 索引含 25 条项目源码中的调用实例（source_example）。行号和版本哈希指向项目文件，不能据此断言厂商文档内容或本机版本可用性。

## 评分变化

| 题集/题号 | 历史命中→当前命中 | 首个正确名次变化 | 稳定引用比较 | 有效性 |
|---|---|---|---|---|
| legacy_20/A05 | False→True | None→1 | True | 历史对比 |
| legacy_20/A06 | False→True | None→1 | True | 历史对比 |
| legacy_20/A07 | False→True | None→1 | True | 历史对比 |
| legacy_20/A08 | False→True | None→1 | True | 历史对比 |
| dev/DA06 | False→True | None→1 | True | 历史对比 |
| dev/DA10 | False→True | None→1 | True | 历史对比 |
| dev/DK11 | True→True | 1→2 | True | 历史对比 |
| dev/DR22 | True→False | 1→None | 历史位置缺失，无法断言 | 历史对比 |
| dev/DI26 | True→True | 2→1 | 历史位置缺失，无法断言 | 历史对比 |
| dev/DI27 | True→True | 2→1 | 历史位置缺失，无法断言 | 历史对比 |
| holdout_24/HC03 | True→True | 1→2 | True | 历史对比 |
| holdout_24/HA01 | False→True | None→1 | True | 历史对比 |
| holdout_24/HA02 | False→True | None→1 | True | 历史对比 |
| holdout_24/HA03 | False→True | None→1 | True | 历史对比 |
| holdout_24/HR02 | True→True | 1→2 | 历史位置缺失，无法断言 | 历史对比 |
| holdout_24/HR03 | True→False | 1→None | 历史位置缺失，无法断言 | 历史对比 |
| holdout_24/HI02 | True→False | 1→None | 历史位置缺失，无法断言 | 历史对比 |
| holdout_24/HI04 | True→True | 2→1 | 历史位置缺失，无法断言 | 历史对比 |
| holdout_b/HB02 | True→True | 2→1 | True | 历史对比 |
