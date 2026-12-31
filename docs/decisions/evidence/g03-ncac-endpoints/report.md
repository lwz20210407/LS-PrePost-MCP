# G03 三车关键词选区的梁与离散单元归属复核

## 部件筛选变更后复测

在干净提交 `612b716bdc6fc79ab7f228a440b8d74fa89a3c64` 的 1,116 份源码文件快照上，重新用 full、compact 对三份原件执行只读查询。[六份新回执](part-scope.json)中的 Econoline、Silverado、Yaris 依次选中 12、15、14 个节点。逐个对照原件、选择条件、坐标、归属和缺失属性，均与下述集成轮一致。所有作业保留 `partial`，未将其余未知连接计入已核实归属。原件未改动，没有启动原生程序和求解器。

## 端点修复前后

这里复核 [D21 的漏项](../g03-p12-ncac-d21/report.md)。原模型来自 [NHTSA 发布的 NCAC 车辆](https://www.nhtsa.gov/crash-simulation-vehicle-models)，各车版本、署名、来源和成员散列沿用[原始记录](../g03-p12-ncac/observations.json)。在本机只读打开独立原件。归档不含模型、坐标、车辆节点号或刚体编号。

两轮都通过真实 stdio MCP 的 `query_entities`，每车各用 full、compact 查询一次。候选轮在 D21 上增加了端点代码与测试，Git 树为 `384ed2bd72e9a4da84f2bd101ba8a37ebbc90811`。集成轮采用干净提交 `20131ff2fbde4a017b1e871f561f9405f9fcb234`，对应 1,101 份源文件。两轮 `entity_query.py` 及端点测试均与各自 Git 对象按 LF 规范化后相同。[回执](observations.json)记录两轮不同的快照、作业编号及复核摘要。

| 车型 | 选中节点 | 归属变化的节点 | 补入部件 / 材料关系 | 尚未按连接解析的单元关键词后缀 |
| --- | ---: | ---: | ---: | --- |
| Econoline | 12 | 0 | 0 / 0 | MASS、SEATBELT_ACCELEROMETER |
| Silverado | 15 | 0 | 0 / 0 | MASS、MASS_PART |
| Yaris | 14 | 1 | 3 / 3 | MASS |

原选择谓词、选中节点和参考坐标逐一不变。独立读取器先复现 D21 的壳与实体归属，再按原卡逐行加入普通 BEAM 与 DISCRETE 的 N1、N2。梁方向节点及离散单元向量号不参与归属。Yaris 增加的三个部件和三个材料来自先前遗漏的离散单元端点。两轮与独立参考的全部观测行均相符。其余未覆盖的连接类型明确列出，12 次查询均保留 `partial` 与 `requested_properties=missing`。

集成轮的首次外部比对在读取完毕后未通过，原因是采集脚本直接比较内存中的警告元组和从 JSON 读回的列表。保留该轮失败及日志摘要。另行复核三轮原始请求和清单，统一按 JSON 比较警告，并独立重算目标行，确认并无警告内容差异。此结论仅覆盖上表选区，不替代整车运动副或求解器验证。全程未运行 LS-PrePost 或求解器。

## 参数校验变更后的回放

在干净提交「426616d8」上分别通过 full、compact 两个 stdio 入口查询 Econoline、Silverado 和 Yaris。两种入口分别返回 12、15、14 个节点。输入、选择条件、返回行、实体归属和缺项与[上一轮记录](reference-scope.json)逐项一致。六份[新回执](argument-scope.json)均保留 partial 状态，不能将未支持的连接关系视为已核实。本轮没有启动原生程序和求解器，也没有重新分发模型或节点明细。

## 卡片引用调整后的端点检查

在 `ee5d35c810e1eec60c47a9795940f082dfe33741` 的完整和精简 MCP 配置上分别读取 Econoline、Silverado 与 Yaris。与前次复测相比，选择条件、端点所属部件、警告及返回行摘要一致。两种配置仍逐项报告请求的属性缺失，6 次结果全部为 `partial`。Econoline 的部件与刚体编号重复情况原样保留。

[本轮记录](card-scope.json) 只包含主机查询摘要，保留前 54 次任务的比较链，没有复制车辆模型、原始坐标或完整查询结果。本轮未启动原生程序和求解器，不改变验收状态。

## 更新边界引用后的公开整车查询

在提交 `ac0032ef` 上对 Econoline、Silverado 和 Yaris 的原始关键字文件执行两种 MCP 入口的端点查询。[本轮记录](boundary-scope.json)核对了六次查询的筛选结果、属性缺项和归属。Econoline 中有 376 个编号同时属于部件和刚体，其中一个在请求范围内。

Silverado 的 compact 请求中途停止，未取得结果。保留当时的请求摘要和已完成的三个作业，确认源码和输入一致后，仅补跑剩余三个作业。六个新回执与[上轮](card-scope.json)的结果相同，均仍缺少部分属性。未启动原生程序或求解器。

## 引用校验复验

提交 `b4574709761d16d133ba3e86a6c622023f97fef5` 上重查 Econoline、Silverado 和 Yaris。每个模型分别通过 full 和 compact 提交端点查询，核对输入、参数、返回行和作业清单。6 次查询均完整返回，继续保留各模型的 partial 和属性缺失标记。见[本轮回执](reference-validation.json)和[上轮含中断的记录](boundary-scope.json)。未启动原生程序或求解器。

## 材料与截面参数检查后的端点复查

在提交 `2d5d432e0bab94fb94d7b771a25aef5d08738874` 上，通过 full 和 compact 各查询 Econoline、Silverado 和 Yaris 的连接端点。对照[上一轮](reference-validation.json)核查输入、参数、返回行和作业记录。6 份[新回执](property-fields.json)均保留 partial 及未解析的属性标记。未启动 LS-PrePost 或求解器。
