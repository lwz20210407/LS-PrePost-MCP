# 从 MCP 导出已核对的云图和场值

在安装时启用 results 依赖。服务进程须能读取完整的本地 d3plot 结果族，设置工作区和可执行文件。输入放在工作区内，或将所在目录列入允许读取的根目录。渲染默认使用独立的无图形批处理，不接受会话 ID。4.14.0.1 使用下述显式图形选项。

## 在 Windows 4.14.0.1 使用独立桌面

该版本的纯无图形模式会缺少原生图例。使用已初始化的 4.14 配置，并在 `render_fringe` 的请求中显式加入 `"render_mode": "private_desktop"`。服务在临时桌面创建独立的图形进程，结束后释放桌面，不切换到用户屏幕。创建失败时直接报错。未指定此选项时继续使用 `headless`。

以下请求已通过 full 与 compact。compact 将同一组参数放入 `lspp_run_operation` 的 `arguments` 并指定 `operation="render_fringe"`、`execution="direct"`。

~~~json
{
  "path": "uqpy/d3plot",
  "render_mode": "private_desktop",
  "family": "shell",
  "quantity": "von_mises",
  "state": 40,
  "layer": "mid",
  "stored_point": "auto",
  "units": "as_stored",
  "time_units": "as_stored"
}
~~~

该请求保留默认 MinMax。请求节点平均时指定 `"averaging": "nodal"`。指定壳部件时设置 `"averaging": "none"`。实体不传层和存储点。独立桌面目前支持实体或壳的 `von_mises`、`stress_x`、`stress_y`，仅接受已验证的 1657 × 767 原生布局。例图数值和限制见[4.14 实测](../q02-window-fringe/report.md)。节点位移、速度和厚度仍使用已验证的旧版入口。

## 按模型时间选择帧

在 full 模式调用 `render_fringe`。以下用弹丸穿板公开案例的输入目录举例，路径相对服务工作区。给出 `time` 与从 1 开始的 `state` 之一。单位声明沿用文件数值，不换算。相邻两帧等距时选择较早帧。时间超出结果区间会被拒绝。

~~~json
{
  "path": "d3plot_projectile/d3plot",
  "family": "solid",
  "quantity": "von_mises",
  "time": 70.02,
  "view": "right",
  "units": "as_stored",
  "time_units": "as_stored"
}
~~~

核对 `status`、`checks` 和 `artifacts`。仅在 `status=succeeded` 且 PNG 标为 `verified` 时使用交付文件。可以再比对字节数与 SHA-256。响应中 `data.state`、`data.time` 是实际状态和时刻，`data.time_offset` 等于实际时间减请求时间。检查 `data.alive`、`data.deleted`、`data.extrema` 与 `data.image` 可以确认读取范围、用户单元编号和图上刻度。子作业编号位于 `data.jobs`，包括结果概览、存活场量、全部场量和原生渲染。失败时不得将子作业中的诊断图当作合格结果。

## 按壳层和存储点出图

compact 模式调用 `lspp_run_operation`。下例在 UQPy 的第 40 态选择中层，使用默认 MinMax。换成 `"averaging": "nodal"` 可请求节点平均。两种显示方式只接受完整可见的四节点壳片、等轴测视图、缩放 1 和无删除的单元集合。程序按变形后几何和存储值预测各模式的色带，核对清晰的内部像素。样本不能唯一判定时拒绝交付。

~~~json
{
  "operation": "presentation.render_fringe",
  "execution": "direct",
  "arguments": {
    "path": "uqpy/d3plot",
    "family": "shell",
    "quantity": "stress_y",
    "state": 40,
    "layer": "mid",
    "stored_point": 1,
    "units": "as_stored",
    "time_units": "as_stored"
  }
}
~~~

- `layer` 是原生选择器，可选 `mid`、`inner`、`outer`。`stored_point` 可指定从 1 开始的读取位置，壳应力还可传 `"auto"`，按全部存活用户 ID 和[六分量自动判层](../q02-auto-point/report.md)。每个请求都须声明这两个参数。相同标量可能出现在多个位置，此时即使单次标量一致，也不足以确立普遍的壳层对应关系。另用[六分量核验](../q03-tensor-sampling/report.md)判断层序。如果只知道壳层名，使用[先判层再导出等效应力图的客户端](../q02-shell-layer/report.md)，可由当前状态的数据自动确定存储点并导出四列数值对照。
- 指定壳的 `part_id` 时使用 `"averaging": "none"`。例如 solid-int 的第 22 态，用户部件 3000，`stress_x` 外层与存储点 5。4.11 与 4.12 的这一请求使用 `zoom=1.2`。用户 ID 不能换成部件数组下标。
- 实体仅接受一个存储点，省略 `stored_point` 和 `layer`，使用无平均显示。支持 `isometric` 与 `right` 两种视图和 0.1 至 10 的缩放。等轴测壳图默认缩放 1。
- 实体和壳可选 `stress_x`、`stress_y`、`stress_z`、`stress_xy`、`stress_yz`、`stress_zx`、`von_mises`、`pressure`、`mean_stress` 或 `effective_plastic_strain`。平均应力使用派生名称。有效塑性应变通道的含义依赖材料，仅接受 `1`、`dimensionless` 或 `as_stored`，不转换为百分数。
- 图例按存活单元的原始场值确定上下界。校验包括逐 ID 数值、时间、原始模型标题或空白占位、场名、极值编号、11 个刻度与非空着色区。无平均的图像未逐像素建立单元归属。常量场、数据缺失、无法确认删除状态、图例被遮挡、未知字形或布局都会导致失败。
- 当前布局表覆盖文件版本 4.10.0.1、4.11.0.1、4.12.0.1、4.13.0.1。只接受已实测的 3300 × 2550 字形布局，已知模型标题字符集合很小。结果族最多 1,000 个文件、2 GiB，时间轴需能在结果概览中完整返回。独立客户端见[场量示例](../q02-field-entry/report.md)。

## 节点位移、速度与厚度

节点量使用 `family=node` 和 `quantity=disp_z`、`disp_magnitude` 或 `velo_z`。指定只含壳或只含实体的单个用户部件。选取存活单元连接的全部节点，按用户 ID 去重，最多 100,000 个。原生显示节点集合和存储连接不符时拒绝。位移相对于初始几何。以下在 full 模式对 solid-int 请求第 19 态的壳节点 Z 位移。

~~~json
{
  "path": "solid-int/d3plot",
  "family": "node",
  "quantity": "disp_z",
  "part_id": 3000,
  "state": 19,
  "units": "as_stored",
  "time_units": "as_stored"
}
~~~

成功后使用 `nodes.csv` 中的用户节点号、三分量、幅值与原生分量。节点可能由多个单元共用。`data.elements` 记录部件内的单元类型、总数和存活数，`data.selected` 记录相连节点数。不能用全模型节点总数减去选中节点数来推断失效节点数。

壳厚度是单元标量。部件最多包含 1,000 个壳，必须有存储的厚度和删除标志。目标帧须晚于首帧。以下在 compact 模式比较螺栓模型部件 20 的厚度。

~~~json
{
  "operation": "presentation.render_fringe",
  "execution": "direct",
  "arguments": {
    "path": "Bolt_B_Explicit/d3plot",
    "family": "shell",
    "quantity": "thickness",
    "part_id": 20,
    "time": 5,
    "units": "as_stored",
    "time_units": "as_stored"
  }
}
~~~

PNG 表示当前厚度。`thickness.csv` 的 `thinning_percent` 为 100 × (首帧厚度 − 当前厚度) / 首帧厚度，正值表示变薄。首帧厚度取自同一单元的已保存结果，不能推断为输入卡上的名义厚度。

四个量都要求等轴测视图，省略 `layer`、`stored_point` 和 `averaging`。默认不平均，缩放为 1.2。批处理只按请求出图。若文字受干扰，可按[四版测试记录](../q02-part-fields/report.md)另发请求调整缩放。检查返回的 PNG 和 CSV 均为 `verified` 后再使用。
