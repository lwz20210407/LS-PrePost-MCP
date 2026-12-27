# A08 主机接触配方的检索、失效引用与回读

这五项 P06 接触创建配方通过 `find_recipe(task_id="P06", channel="keyword", include_candidates=true)` 查询，由 `run_recipe` 在副本上写卡。证据级别为 L1，未执行原生程序或求解。它们不增加 A08 的 30 项原生配方计数，也不改变验收状态。

## 两次独立的 stdio 采集

| 干净提交 | 每种入口的请求数 | 实际核对 |
| --- | ---: | --- |
| `648be4db083f78f8b7304190093100e4593787ae` | 7 | 五个完整引用均命中。侵蚀面面接触错误使用普通滑动接触参数，传入整数 `erosop=1` 被拒绝，未产生作业。 |
| `30f363f00baa08c38dd398f96190c5188e34c8d3` | 42 | 五个新引用命中，五个旧引用查无结果且执行被拒绝。每个开关分别拒绝负值、2、浮点 1、字符串 1、布尔值和空值。普通面面接触拒绝侵蚀开关。上述 24 次失败均未写出作业。 |

每轮分别采集 full 和 compact。十个绑定文件中只有 `automation/contact_recipes.py` 改动，五个引用全部更新，只有侵蚀接触的参数结构发生变化。保存旧引用的调用者需重新检索。

## 写出与已有证据的关系

每种入口新建七个独立主机作业。前五份使用[接触创建请求](../p06-contact-creation/evidence.json)中选定的单面、绑定、滑动、侵蚀和点面接触，分别与[既有五版本重开记录](../p06-contact-creation/reopen.json)对应的模型 SHA-256 一致。这里验证的是新配方产生相同的输入字节，本轮未重跑历史原生任务。

另外两份把 `isym`、`erosop`、`iadj` 分别设为 `1 0 1` 和 `0 1 0`，按每列十字节独立读取。原始输入、重编号输入和准备好的集合输入均保持不变。首次离线检查误将写卡清单的动作预期为 `edit_keywords`，已保留检查器摘要。复核按实际入口 `create_entities` 逐一比对完整的 `add_contact` 请求、模型、作业号和输出路径。

[审计摘要](observations.json)绑定原始采集文件和回读脚本。可在带完整 Git 历史与 PyDYNA 的环境运行 `python -m pytest -q tests/test_contact_keyword_discovery.py tests/test_contact_recipe_reopen_inputs.py`，复核旧引用、二进制开关和五种重开输入。
