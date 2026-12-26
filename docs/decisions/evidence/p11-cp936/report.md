# P11 中文主文件名的直接读回

本机的 Windows ANSI 代码页为 936。LS-PrePost 4.13 在常规 Python 接口收到带空格的 UTF-8 中文名时，两个公开模型均未读入。原生消息为 “The file cannot open or does not exist!”。同一路径换成含空格的 ASCII 主名后，两例均能读回。独立示例使用 CP936 顶层命令文件按中文原名打开副本。它不修改现有 save_model 工具的行为。

## 模型与验收

| 来源 | 目标主文件名 | 文件 / 有序引用 | 节点 / 单元 | Part 用户 ID |
|---|---|---:|---:|---|
| [原 LSTC 2bagstrim 存档](https://web.archive.org/web/20240110133159id_/https://ftp.lstc.com/anonymous/outgoing/hao/sale/models/meshtrim/2bagstrim.tar) | 气囊 装配.k | 5 / 5 | 797 / 690 | 3、4、1001 |
| [Bolt A Explicit](https://lsdyna.synopsys.com/wp-content/uploads/2022/12/Bolt_A_Explicit.zip) | 螺栓 样例.k | 4 / 3 | 1946 / 1341 | 10、20、100 |

[输入和逐项核对结果](native.json)记录压缩包与输入树摘要、原生命令字节、回执和版本。气囊样例的 mesh_lag.k 在普通 INCLUDE 与含编号偏移的 INCLUDE_TRANSFORM 中各出现一次。每次打开必须同时命中节点 ID、坐标、连接和部件归属四个历史指纹。[气囊参考](bag.json)来自 [026 的四版读回](../i04-transform-batch/recovered-cases.json)，[螺栓参考](bolt.json)的树身份与计数来自同一记录，Part 另对照 [P11 既有的 public-include](../p11-typed-writes-refresh/evidence.json)。参照值先于本次读回固定。

独立脚本先按指定名称复制主文件，保留其余相对路径、全部字节和引用顺序。执行阶段每个样例启动一个独立无图形进程。进程在目标目录内使用 CP936 原名，前后各记录当前目录和解析出的文件名。验收同时要求原生回放文件与日志中的命令字节一致、载入记录与该版本的日志格式一致、响应属于本作业、所有指定值一致，且源树与副本均未被改写。新增的原生 lspost.db 会单独保留到作业目录。只有验证回调产生的成功状态和已通过的检查可签发 verified.json。诊断探针的 unverified、失败或缺少响应均不计入通过。

## 运行记录

实测采用干净的 6101b1989e563b864760452e253db94e09db0b39 源码和独立客户端，源码桥接文件按字节校验。在四个受测版本中，两组模型分别获得一次新的严格验收，总计 8 次完整通过。4.10 采用字符串版本 4.10.0.1，固定版本字段 4.9.0.1 的现有差异保持原记录。可执行文件完整摘要在审计时读取。

| 原生回放程序头 | 读入日志要求 | 气囊装配 | 螺栓样例 |
|---|---|---|---|
| 4.10.11 | 读文件耗时、处理单元耗时、唯一完成行 | 通过 | 通过 |
| 4.11.3 | 同上 | 通过 | 通过 |
| 4.12.0 | 同上 | 通过 | 通过 |
| 4.13.4 | 同名主文件起止行、唯一完成行 | 通过 | 通过 |

历史对照单列。常规工具的 4.13 两个中文名失败，两组 ASCII 空格对照通过。6 次独立编码诊断的引擎均为 unverified，包含 CP936 直读取得数值、UTF-8 直读失败、Python 传 bytes 未获响应、Python 内部调用子命令文件未获响应等。首轮验收只接受 4.13 的逐文件起止行，导致 4.10 至 4.12 的 6 次作业虽收到数值仍被拒绝，4.13 两次通过。这些历史状态如实保留。第二轮给较旧版本单独绑定可执行文件版本与完整回放程序头，严格检查两行耗时、命令顺序和唯一完成行，再实际重跑全部 8 例。

## 复验

从项目根目录运行。将 src 和项目根绑定在 PYTHONPATH，按安装版本设置私有 LSPP_CONFIG_SOURCE。下例中的 $bag、$bolt 分别指向解压后的 main.k 和 mainboltaexpl.k，$out 为源目录外的 ASCII 路径，$exe 为待核验版本。每次指定未使用的新输出目录。

~~~powershell
$script = 'examples/workflows/save_named_tree_936.py'
$proof = 'docs/decisions/evidence/p11-cp936'
python -B $script $bag --name '气囊 装配.k' --output "$out/bag" --reference "$proof/bag.json" --native-executable $exe
python -B $script $bolt --name '螺栓 样例.k' --output "$out/bolt" --reference "$proof/bolt.json" --native-executable $exe
python -B -m pytest -q tests/test_save_named_tree.py tests/test_save_named_tree_936.py
~~~

省略 --native-executable 仅复制到新目录并生成预览。保存副本位于 named，确认成功应查看 verified.json，并按 job_id 检查 work/jobs 下的响应与引擎检查。常规对照脚本为 examples/workflows/save_named_tree.py。两个测试文件在三个本机 Python 环境各通过 65 项。没有运行求解器或 GUI，未覆盖任意 Unicode、其他 Windows 代码页、外部绝对依赖、未保存编辑或其他输入树。
