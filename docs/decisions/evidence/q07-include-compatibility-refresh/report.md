# Q07 两版曲线滤波对照

干净提交 abcf220 分别运行 test_butterworth_filter_native.py 与 test_curve_filter_native.py。每版均使用独立配置来源，原始曲线按导出节点逐点比较，保留端点，尾参数固定为 0。

| 可执行程序 | Butterworth | SAE | 失败 | 跳过 |
|---|---:|---:|---:|---:|
| 4.13 | 16 | 4 | 0 | 0 |
| 4.10.11 | 16 | 4 | 0 | 0 |

四类输入波形、两个频率及秒和毫秒共 16 种 Butterworth 组合。SAE 另用固定合成波形。仅覆盖这组测试的时间、精度和参数约定。未认证其他滤波约定或任意采样输入。

[本次观测与来源](evidence.json)保留最大误差、容差、输入输出摘要及进程标识。[原始记录](../q07-butterworth-native/evidence.json)按历史版本保留。
