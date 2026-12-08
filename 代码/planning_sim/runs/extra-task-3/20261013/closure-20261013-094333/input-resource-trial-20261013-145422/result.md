# 新轮资源同步单订阅试验：有限范围PASS

固定三轮正式Apply及首StartTask原生跨缝全部通过，共987个物理采样，轮下/车身缺面与原始碰撞为0；原180秒候选启动失败回滚及旧epoch/bundle/候选拒绝通过。默认212条1/1/1.5恢复，实际world/epoch5/空闲制动和tracker健康回读一致。347源/347安装回归、28实际导入模块hash、真实Node缺帧/长缺口/停稳证明/取消闭合lease/冻结输入与真实空闲暂停门通过。

资源1Hz原始908条，最大采样间隔1.021秒，GPU CSV单位解析无失败；92条无engine，engine出现后的第93条缺对应GPU进程值，缺值未填补（resource-coverage-1.json）；GPU总占用采样峰6721MiB，owned实际CARLA engine采样峰5553MiB。在线汇总未去除MiB单位保留null，原始输出完整，经单独parser计算，不改raw。不能证明未采到峰值、无泄漏或旧崩溃原因。上一试验整体失败原样保留；本轮不关闭复杂几何/正式b170三次/现场UI。
