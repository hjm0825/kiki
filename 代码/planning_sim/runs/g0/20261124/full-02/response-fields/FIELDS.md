# 路网原值与 GP 实际响应逐字段核对

数据为本批 OFF 原包的 CDR 解码值。ON 原包和两个插桩版本的全部业务消息字段逐项相同。为便于横读，数值最多展示八位有效数字。完整浮点数、字段层级与各模式断言保存在 [逐字段机器记录](compare-01/deb-off-01.json)。

## 曲线与路段限制

每列按原边 SA / AB 展示，反走响应中的实际顺序为 AB、SA。SA 为三采样点的预录线，AB 为圆弧。两边各自设角度、左右车道数和报警/控制等字段。此接口仅提供车道宽度和两侧车道数量，没有分别命名的左右宽度标量。

| 字段 | 地图 SA / AB | 正走 SA / AB | 反走 SA / AB |
|---|---|---|---|
| Curve.id | SA / AB | SA / AB | SA / AB |
| Curve.name | edge-name-1 / edge-name-2 | edge-name-1 / edge-name-2 | edge-name-1 / edge-name-2 |
| Curve.type | 1 / 3 | 1 / 3 | 1 / 3 |
| Curve.points | [(0, 0, 0), (3, 0.25, 0), (10, 0, 0)] / [] | [(0, 0, 0), (3, 0.25, 0), (10, 0, 0)] / [] | [(10, 0, 0), (3, 0.25, 0), (0, 0, 0)] / [] |
| Curve.orientations | [(0, 0, 0.049979169, 0.99875026), (0, 0, -0.099833417, 0.99500417), (0, 0, 0.14943813, 0.98877108)] / [] | [(0, 0, 0.049979169, 0.99875026), (0, 0, -0.099833417, 0.99500417), (0, 0, 0.14943813, 0.98877108)] / [] | [(-0, 0, 0.98877108, -0.14943813), (0, 0, 0.99500417, 0.099833417), (-0, 0, 0.99875026, -0.049979169)] / [] |
| Curve.params | [1, 2, 3] / [15, 0, 5] | [1, 2, 3] / [15, 0, 5] | [1, 2, -3] / [15, 0, -5] |
| NavLimit.id | 311 / 312 | 311 / 312 | 311 / 312 |
| NavLimit.name | limit-name-1 / limit-name-2 | edge-name-1 / edge-name-2 | edge-name-1 / edge-name-2 |
| NavLimit.plan_type | 0 / 1 | 0 / 1 | 0 / 1 |
| NavLimit.control_type | 1 / 3 | 1 / 3 | 1 / 3 |
| NavLimit.direct | 109 / 109 | 3 / 3 | 2 / 2 |
| NavLimit.chassistype | 10 / 20 | 10 / 20 | 10 / 20 |
| NavLimit.obstype | 1 / 2 | 1 / 2 | 1 / 2 |
| NavLimit.left_lanenum | 1 / 2 | 1 / 2 | 4 / 5 |
| NavLimit.right_lanenum | 4 / 5 | 4 / 5 | 1 / 2 |
| NavLimit.lanewidth | 2.1 / 2.6 | 2.1 / 2.6 | 2.1 / 2.6 |
| NavLimit.runtype | 1 / 2 | 1 / 2 | 1 / 2 |
| NavLimit.maxthrottle | 0.72 / 0.73 | 0.72 / 0.73 | 0.72 / 0.73 |
| NavLimit.minthrottle | 0.22 / 0.23 | 0.22 / 0.23 | 0.22 / 0.23 |
| NavLimit.maxbrake | 0.82 / 0.83 | 0.82 / 0.83 | 0.82 / 0.83 |
| NavLimit.minbrake | 0.32 / 0.33 | 0.32 / 0.33 | 0.32 / 0.33 |
| NavLimit.maxsteer | 0.62 / 0.63 | 0.62 / 0.63 | 0.62 / 0.63 |
| NavLimit.minsteer | -0.52 / -0.53 | -0.52 / -0.53 | -0.52 / -0.53 |
| NavLimit.maxgear | 5 / 6 | 5 / 6 | 5 / 6 |
| NavLimit.mingear | 1 / 2 | 1 / 2 | 1 / 2 |
| NavLimit.maxspeed | 0.54 / 0.57 | 0.54 / 0.57 | 0.54 / 0.57 |
| NavLimit.minspeed | -0.23 / -0.25 | -0.23 / -0.25 | -0.23 / -0.25 |
| NavLimit.maxtheta | 0.64 / 0.65 | 0.64 / 0.65 | 0.64 / 0.65 |
| NavLimit.mintheta | -0.44 / -0.45 | -0.44 / -0.45 | -0.44 / -0.45 |
| NavLimit.rotatevel | 0.36 / 0.37 | 0.36 / 0.37 | 0.36 / 0.37 |
| NavLimit.xy_tolerance | 0.16 / 0.17 | 0.16 / 0.17 | 0.16 / 0.17 |
| NavLimit.theta_tolerance | 0.26 / 0.27 | 0.26 / 0.27 | 0.26 / 0.27 |
| NavLimit.slowdis | 1.6 / 1.7 | 1.6 / 1.7 | 1.6 / 1.7 |
| NavLimit.followdis | 2.6 / 2.7 | 2.6 / 2.7 | 2.6 / 2.7 |
| NavLimit.obscost | 3.6 / 3.7 | 3.6 / 3.7 | 3.6 / 3.7 |
| NavLimit.obstime | 4.6 / 4.7 | 4.6 / 4.7 | 4.6 / 4.7 |
| NavLimit.replantime | 5.6 / 5.7 | 5.6 / 5.7 | 5.6 / 5.7 |
| NavLimit.pathfile | pathfile-1 / pathfile-2 | pathfile-1 / pathfile-2 | pathfile-1 / pathfile-2 |
| NavLimit.type | limit-type-1 / limit-type-2 | limit-type-1 / limit-type-2 | limit-type-1 / limit-type-2 |
| NavLimit.linetype | line-type-1 / line-type-2 | line-type-1 / line-type-2 | line-type-1 / line-type-2 |
| NavLimit.other | [key=limit-key-1 value=limit-data-1] / [key=limit-key-2 value=limit-data-2] | [key=limit-key-1 value=limit-data-1] / [key=limit-key-2 value=limit-data-2] | [key=limit-key-1 value=limit-data-1] / [key=limit-key-2 value=limit-data-2] |
| Curve.resolution | 无对应的边级同类型字段 | 0.050000001 / 0.050000001 | 0.050000001 / 0.050000001 |
| Curve.curs | 无对应的边级同类型字段 | [] / [] | [] / [] |
| Curve.vels | 无对应的边级同类型字段 | [] / [] | [] / [] |
| Curve.llanenum | 无对应的边级同类型字段 | [] / [] | [] / [] |
| Curve.rlanenum | 无对应的边级同类型字段 | [] / [] | [] / [] |
| Curve.lanewidth | 无对应的边级同类型字段 | [] / [] | [] / [] |
| Edge.start_node_id | 0 / 1 | 曲线无此字段 | 曲线无此字段 |
| Edge.end_node_id | 1 / 2 | 曲线无此字段 | 曲线无此字段 |
| Edge.start_id | p_0 / p_1 | 曲线无此字段 | 曲线无此字段 |
| Edge.end_id | p_1 / p_2 | 曲线无此字段 | 曲线无此字段 |
| Edge.weight | 11.5 / 16.5 | 曲线无此字段 | 曲线无此字段 |
| Edge.roadwidth | 5.9 / 6.9 | 曲线无此字段 | 曲线无此字段 |
| Edge.radius | 9.5 / 10.5 | 曲线无此字段 | 曲线无此字段 |

两边反走时选择方向 2。限速开关单独启用时，SA/AB 的实际 (minspeed,maxspeed) 均为 (-0.5,0.5)。其余输出字段与关时相同。

## 曲线实际端点

按原图 S / A / B 排列。A 在每条路线的两条相邻曲线各出现一次，下表按实际消息比较两处。正走次序为 S→A→B，反走为 B→A→S。

| 节点字段 | 原图 S / A / B | 正走 S / A / B | 反走 S / A / B |
|---|---|---|---|
| id | p_0 / p_1 / p_2 | p_0 / p_1 / p_2 | p_0 / p_1 / p_2 |
| name | node-1 / node-2 / node-3 | node-1 / node-2 / node-3 | node-1 / node-2 / node-3 |
| num | 101 / 102 / 103 | 101 / 102 / 103 | 101 / 102 / 103 |
| point.x | 0 / 10 / 20 | 0 / 10 / 20 | 0 / 10 / 20 |
| point.y | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| point.z | 0.1 / 0.2 / 0.3 | 0.1 / 0.2 / 0.3 | 0.1 / 0.2 / 0.3 |
| gpspoint.x | 119.1 / 119.2 / 119.3 | 119.1 / 119.2 / 119.3 | 119.1 / 119.2 / 119.3 |
| gpspoint.y | 31.2 / 31.4 / 31.6 | 31.2 / 31.4 / 31.6 | 31.2 / 31.4 / 31.6 |
| gpspoint.z | 3.5 / 4 / 4.5 | 3.5 / 4 / 4.5 | 3.5 / 4 / 4.5 |
| orientation.x | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| orientation.y | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| orientation.z | 0.054972275 / 0.1097783 / 0.16425233 | 0.054972275 / 0.1097783 / 0.16425233 | 0.054972275 / 0.1097783 / 0.16425233 |
| orientation.w | 0.99848788 / 0.9939561 / 0.98641836 | 0.99848788 / 0.9939561 / 0.98641836 | 0.99848788 / 0.9939561 / 0.98641836 |
| gpsorientation.x | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| gpsorientation.y | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| gpsorientation.z | -0.074929707 / -0.14943813 / -0.22310636 | -0.074929707 / -0.14943813 / -0.22310636 | -0.074929707 / -0.14943813 / -0.22310636 |
| gpsorientation.w | 0.99718882 / 0.98877108 / 0.97479411 | 0.99718882 / 0.98877108 / 0.97479411 | 0.99718882 / 0.98877108 / 0.97479411 |
| limit.id | 141 / 142 / 143 | 141 / 255 / 143 | 141 / 255 / 143 |
| limit.name | point-limit-1 / point-limit-2 / point-limit-3 | point-limit-1 / point-limit-2 / point-limit-3 | point-limit-1 / point-limit-2 / point-limit-3 |
| limit.direct_fix | false / true / false | false / true / false | false / true / false |
| limit.task_id | 31 / 32 / 33 | 31 / 32 / 33 | 31 / 32 / 33 |
| limit.offset | 0.17 / 0.34 / 0.51 | 0.17 / 0.34 / 0.51 | 0.17 / 0.34 / 0.51 |
| limit.startdelay | 0.23 / 0.46 / 0.69 | 0.23 / 0.46 / 0.69 | 0.23 / 0.46 / 0.69 |
| limit.enddelay | 0.41 / 0.82 / 1.23 | 0.41 / 0.82 / 1.23 | 0.41 / 0.82 / 1.23 |
| limit.pointtype | pointtype-1 / pointtype-2 / pointtype-3 | pointtype-1 / pointtype-2 / pointtype-3 | pointtype-1 / pointtype-2 / pointtype-3 |
| other | [key=node-key-1 value=node-data-1] / [key=node-key-2 value=node-data-2] / [key=node-key-3 value=node-data-3] | [key=node-key-1 value=node-data-1] / [key=node-key-2 value=node-data-2] / [key=node-key-3 value=node-data-3] | [key=node-key-1 value=node-data-1] / [key=node-key-2 value=node-data-2] / [key=node-key-3 value=node-data-3] |

## 响应外层

成功的三笔都返回 frame_id=map 和非零时间戳。routepath.start、routepath.goal 的位置为 (0,0,0)，四元数为 (0,0,0,1)，正反走均保留相同的消息默认值。实际起终点在首末曲线的节点中。响应 id、tsppath、allpath 和每条曲线的 curs、vels、llanenum、rlanenum、lanewidth 均为空数组。失败的 11 笔还返回空曲线、空帧名和零时间戳。
