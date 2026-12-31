# 直接从壳单元创建有向 Segment 集合

在车身蒙皮或薄壁件上施加载荷时，可以直接把选中的壳单元写成 Segment 集。假设要让部件 20 上的平面壳面都指向 −Y，可将下面的参数传给 `create_entities`。把示例模型路径替换成自己的主文件路径。

```json
{
  "model": "D:/models/main.k",
  "entities": [
    {
      "op": "create_set",
      "kind": "segment",
      "sid": 803,
      "selector": {
        "entity_type": "shell",
        "predicate": {"kind": "parts", "ids": [20]}
      },
      "direction": [0, -1, 0],
      "angle": 1
    }
  ]
}
```

精简入口使用 `lspp_run_operation`，将 `operation` 设为 `create_entities`，`execution` 设为 `direct`，上述对象放入 `arguments`。先用 `query_entities` 查询相同的 `selector` 即可核对单元 ID 和节点顺序。创建成功后，`data.main` 指向副本。

壳选区按单元 ID 升序输出，每个单元对应一行。省略方向时保留原绕序。给出方向后，每个面都必须能在角度容差内朝向目标，默认容差为 30 度。翻面保留第一个角点，三角壳重复写入第三个角点。方向与法向垂直、面退化或任一面超出容差都会使整次编辑失败。弯曲表面可先用部件、位置或带种子的特征角缩小选区。

目前支持参考构型下的普通三角壳和四边壳，以及普通 INCLUDE。壳面即使与实体面重合，也只按指定壳单元创建一次。若要选实体外表面，沿用 `entity_type=node` 的角点筛选规则。带中间节点的高阶壳、变换实例模板和变形状态不在此路径内。