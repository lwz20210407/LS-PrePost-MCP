# A09　模型读取和保存变更后的断点恢复

冻结版本 `ee5d35c8` 上使用 [Example 14](https://lsdyna.synopsys.com/example-14/) 及[原有 50 组参数表](../a09-serial-grid/observations.json)，在 keyword 后端用两个工作线程复测。四次 MCP 调用均未启动 LS-PrePost 或求解器。保留[本轮收据](deck-observations.json)、[汇总表](deck-summary.csv)和[此前的对照记录](contact-report.md)。

full 接口先完成 13 组。compact 接口在 `c25` 已写入距离但尚未写入收据时退出，保留 25 份收据。full 续跑核对已有测量，补完收据并处理其余 24 组。compact 再次续跑时，99 个单组文件均保持原摘要和写入时间。

49 组成功，`c24` 故意给出相同的起止节点 161，单组失败且没有生成距离。与历史串行原生测距相比，四个测量量的最大绝对差约为 4.33 × 10⁻¹⁰，单位沿用原模型。六次主机执行各有独立作业和计划摘要，移除已验证的计划摘要列后，其余各列完全一致。复核命令为 `python -m pytest -q tests/test_sweep_host_grid.py tests/test_a09_publication_evidence.py`。
