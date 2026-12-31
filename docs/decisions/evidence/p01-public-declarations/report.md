# P01 公开模型的集合清单与 INCLUDE 树

工程师打开双面渐进成形模型时，需要找到上下工具对应的弹簧、阻尼单元及接触面。修复前，`model_info` 只列出 18 个集合，漏掉 8 条声明。修复后可按文件名、行号和集合编号定位全部 26 条。完整和精简两种 MCP 配置返回的模型数据一致。

| 来源 | 主文件数 | 单元 | 核对结果 |
|---|---:|---:|---|
| Newell Moser 的[双面渐进成形漏斗模型](https://data.mendeley.com/datasets/bprm9mpdnb/1) | 1 | 364,704 | 9 个部件、5 种材料、4 个截面、2 个接触、26 个集合。7 个子文件中，5 个用 `*INCLUDE` 引入，2 个用 `*INCLUDE_TRANSFORM` 引入 |
| Isaac Patrick Mulumba、Petr Máca、David Sandmann、Duy Vo、Birgit Beckmann 的[纺织增强混凝土拉伸与卸载模型](https://data.mendeley.com/datasets/zz4k82w7bs/1) | 17 | 19,532 | 各模型修复前后的返回数据逐项相等，包括 4 个敏感性分析模型。共 49 个集合 |

两套数据均取第 1 版，许可为 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[核对记录](observations.json)列出输入文件的 SHA-256、压缩包内的相对路径、前后两次代码快照和每次查询耗时。此处只记录清点结果。

## 从源文件复核

1. 对成形模型使用 `main_compliant.k` 及同目录的 7 个子文件。对混凝土模型逐一读取发布包内 `03_LS-DYNA_input` 下的 `main.k`，保留子目录结构。用发布方提供的摘要校验下载内容。
2. 在 `c40b085` 和 `8ccb9f3` 上分别以 `full` 和 `compact` 调用 `model_info(model=主文件路径)`。每轮读取前后复核全部 25 个 K 文件的 SHA-256。两次提交各自的双配置数据一致，四轮输入摘要均未改变。
3. 独立逐行统计这批模型中行首为星号的关键字，逐块清点单行单元记录。材料附加失效条件 `*MAT_ADD_EROSION_TITLE` 单独计数。按源文件、行号和关键字核对每条集合声明，逐一核对相对引用及解析出的子文件。
4. 对成形模型，`*SET_DISCRETE` 的 43、44、53、54 各有 4 个成员。节点集合 2244、3355 和面片集合 980、981 按规则生成，返回 `member_form=general`、`members=null`，仍列入 `unchecked_blocks`。工具没有展开规则，也没有推断实际成员数。

修复后成形模型单次查询耗时为 1.674 秒和 1.683 秒。这是公开模型的主机实测。指定私有大模型的时限和 LS-PrePost Keyword Manager 的独立比对仍需分别验证，P01 保持部分实现。
