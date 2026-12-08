# Extra Task 3 实施与验证记录

日期：2026-10-12。状态：**仿真侧实现及主要联机验证完成；ET3尚未正式关闭**。

用户已批准 ET3A 第11节读取／预览／应用、不可变道路版本及场景绑定方案。左右数量可不同、宽度共用，按原公式 `(左数量+右数量+1)×共用宽度` 生成；全图初始 1/1/1.5，总宽4.5米。取消体积厚度要求，采用标准可见、可碰撞、可承载路面。没有修改原生消息、地图解析、GP、move_base 或 LP 业务算法，没有自动加宽或补偿规划结果。

## 实现与使用

RViz「地图/道路」增加道路配置区：读取当前道路，点击道路或选择稳定edge ID，编辑左右数量与共用宽度，预览候选，再应用。交叉点提供候选选择；撤销候选重新读取活动值。输入无效或编辑发生变化时撤销旧候选；黄色边界属于候选，只有协调器完成实际世界／地图身份回读与提交后才显示新活动值。首次全图初始化为显式选项；旧地图默认值不会被读取操作静默改变。

新增接口限 `carla_sim_msgs` 的 GetRoadConfiguration、PreviewRoadConfiguration、ApplyRoadConfiguration 和 RoadSegmentConfig。SimStatus增加道路bundle/world身份。配置保存于 `maps/imports/et3-<内容身份>/`：原始source.json、完整road_config.json、派生effective.json、roads.xodr、geometry.json、audit.json、map_manifest.json。原JSON字节保留，原字段中仅修改左右数量与共用宽度，其他业务属性保留。bundle身份包含来源、配置、有效图、世界、几何、变换和生成参数；活动指针附带身份必须与manifest一致。

复用 MapSwitchSupervisor 的停稳门、停数据面、重建world、重启消费者、真实就绪核验、提交及失败回滚。运行时仍是唯一tick owner。CARLA实际OpenDRIVE hash、地图服务实际原字段与场景代次共同参与就绪判断。路面启动增加轮胎底部与速度连续稳定回读；这是物理承载安全检查，不是原生规划的窄路拒绝能力。

ET3场景保存schema v3绑定精确道路bundle/world；旧v1/v2继续可读，旧场景不批量改写，不自动跨道路版本套用位置。错误世界在停止数据面前以操作FAILED拒绝；服务accepted只代表排队，不代表已应用。

## 几何实现与限制

LineString按原线段，Bezier使用有中心位置误差上界的分段三次曲线；非派生连接中心位置误差控制0.005米。正反完全重合控制点共享物理道路，规范方向只交换一次两侧空间，冲突配置拒绝。OpenDRIVE技术车道不改变业务通行方向。生成参数：vertex_distance=0.25、max_road_length=10、wall_height=0、additional_width=0、smooth_junctions=false；无背景承载平面。

当前生成器 `native-lanes-cubic-v2-endpoint-bridges`。双流212条边、530个几何片段；36条明确记录的节点—原几何端点连接段，其中5处偏差超过0.05米。连接段保留原节点及原控制点，范围与参考方向记录于geometry.json。原始断口射线发现66/105处无路面，修复后同位置105/105命中；不覆盖或抹掉原失败证据。

双流16条边共28条内侧偏移折返风险记录。完整部分共线、近切线重复、多路交叉的连续几何边界，以及所有急弯的动态扫掠尚未全部验收。全图采样通过只证明采样位置承载面存在，不等于每个路口连续覆盖或所有原生任务可通行。几何文件的physical_validation保留PENDING，不因程序生成成功改为PASS。

## 要求—实现—证据

证据根：`runs/extra-task-3/20261012/implementation/`；原始运行日志：`log/startup-20261012-161823/`、`log/startup-20261012-165118/`。

| 要求 | 验证及证据 | 结论边界 |
| --- | --- | --- |
| 原字段、非对称、反向 | ET3A native-width-1；live-unequal-1、drive-straight-3 | 原map/GP正反交换；非对称2/1/1.5经move_base嵌入NavLimit到真实LP订阅与轨迹，3次原生任务成功；未改原算法 |
| UI预览／撤销／非法输入 | ui-preview-2/result.json、road-preview.png | 安装态后端与离屏面板验证，尚需现场视觉确认 |
| 原生宽度物理路面 | physical-full-3、physical-original-1、width-rays-final.json | 两图4452/2331个采样命中；孤立l_118左右实测2.25/2.275米，采样分辨率0.025米，满足0.05米偏差；非全边界证明 |
| 直线、弯道、跨缝 | drive-straight-3、drive-curve-1、drive-seam-1 | 每类3次原生任务成功；均观察零CollisionEvent，保留真实物理采样及原生输出；仅这些代表路线 |
| 断口连接段 | endpoint-gap-rays.json、endpoint-gap-rays-v2.json、drive-bridge-1 | 原失败保留，105点复测通过；l_239→b_252连接段3次通行，无碰撞或掉落 |
| 实际应用／版本一致 | live-config-1、live-readback-1、live-unequal-1、live-geometry-1 | 初次提交成功但第一观察器发现超时，独立回读通过；同地图不同配置／相同配置不同世界均真实切换，旧epoch拒绝 |
| 实际失败回滚 | live-rollback-1 | 0/0/0.1候选真实启动承载失败，协调器超时后恢复原world/bundle/epoch并就绪；未把这一物理门归为原GP能力 |
| v3保存恢复与错误世界 | live-scene-v3-2 | 真实位置回读误差<0.1米、相同map/vehicle/goal往返、epoch一致、错误世界操作FAILED且不改变活动版本 |
| ET1回归 | live-maps-roundtrip-1 | 原图111边→双流212边→ET3全图4.5米，地图服务回读与clock不回退；不代替所有历史ET1用例 |
| 资产保护 | asset-review.json | 对757项基线核对；仅批准的仿真侧包／活动指针有变化，受保护原生源码及原图无意外变化 |
| 回归／构建 | python-regression-final.xml、build-all-1/2/3.log、panel-tests-1.log | 206项Python、4项RViz C++测试通过；3包构建及后续适配器／面板重建通过 |

## 失败与未关闭事项

1. `drive-straight-2`原生任务未移动，tracker报告横向偏差，最终取消。观察器在物理位姿尚未回读时启动任务，后续遵循真实odom匹配后3次成功；未证明第一轮唯一根因，不以重跑覆盖原失败。
2. `live-scene-v3-1`把accepted误当完成，错误世界实际异步FAILED；观察器修为等待终态后第二轮通过，生产语义未改变。physical-full-1/2、drive-straight-1及Python回归第二轮的探针问题均保留原文件。
3. 急弯折返、全部路口／宽度过渡、部分重合及真实反向行驶仍需专项验收；旧GP反向回读不能代替反向动态全链。late Marker已单独验证（873个Marker、18951个点）；完整显示性能回归未以本轮换图替代。
4. 用户已确认修订后CARLA看清、RViz「地图/道路」页能切换（见末尾现场确认）。点击交叉路段候选等其余人工交互验收仍未由此确认；离屏截图仅证明面板可读。

因此本记录不宣称ET3全量验收通过，也不推进ET4。没有Git提交／推送、系统依赖升级或原算法扩展。

## 恢复与复现

源码恢复点 `implementation/before/`，文档更新前备份 `implementation/before-document-update/`；只对照差异恢复，禁止覆盖用户先前已有修改。旧地图和所有ET3候选版本保留。

当前正常会话为 `log/startup-20261012-165118/`，活动双流默认道路bundle `e98dec7b2f68f7f87d31c937d5ecd59a71ebb5440e39418431653e28454aa09d`，212条边均1/1/1.5。所有测试脚本和各轮script-used.py保留。服务／行驶探针会改变场景或地图，不应在用户活动任务中直接重跑；只读宽度／断口采样不会tick或控制actor。最终状态以独立交付回读为准。


## 用户显示反馈后的修订与最终会话

用户反馈RViz只看到一小段黄色道路，CARLA看似灰色且不会调整视角，故当时现场视觉验收记为未通过。实查旧CARLA相机距车辆约430米；移动相机后可见真实路面，同时发现原OpenDRIVE标线显示断续。当前运行时在ET3启动时仅初始化一次车辆附近俯视角，之后不覆盖用户自由调整；独立黄色业务中心线显示复用同一有效图，1秒更新、1.2秒过期，不增加actor/tick owner，不改变碰撞网格、宽度或规划输入。双流显示分段1816条，准备约0.03秒；显示叠加不能替代物理路面验收，也不宣称原生OpenDRIVE标线已修复。

RViz新增「查看全图」「定位所选路段」，根据当前已读取几何设置map参考系和视野；中心线显示宽度随视野调整以保持可读，显示线宽不代表物理道路宽度。两按钮均在真实RViz操作并截图确认：`rviz-whole-map-visible.png`、`rviz-selected-road-final.png`。当前留在全图视角。此前点击无法确认是自动操作只设置焦点、没有通过窗口管理器把窗口置前所致，修正自动操作后验证成功，不归因为RViz程序故障。

用户布局已通过GUI另存到 `rviz-before-visual-reload.rviz`，最终会话重新加载了该快照，没有覆盖原s7_operator.rviz。CARLA最终截图为 `carla-delivery-view.png`。最终会话：`log/startup-20261012-174629/`；`delivery-readback/result.json`验证212条原生宽度字段与实际world一致，`delivery-physical-state.json`验证epoch1、EDITABLE/IDLE、无控制lease、实际油门0／制动1、轮胎底部近z0。活动道路仍是前述双流4.5米默认bundle。

显示修订后206项Python回归通过（python-visual-1.xml），两包及面板后续构建通过（build-visual-1/2.log），面板回归通过（panel-tests-final-2.log）；drive-visual-1在显示更新运行期间重复3次短直线任务成功，零碰撞和掉落。panel-tests-final.log误从工程根发现恢复快照中的重复包，未执行有效测试，保留失败；第二轮限定ws/src后通过。第一次显示重启早于旧DDS节点消失，被正常入口拒绝，launcher-visual.log保留；后续先确认旧节点退出再启动。截图工具的图形库／窗口激活诊断不计为产品验收通过。

### 急弯任务未关闭，不能改判成功

`drive-acute-1`选择了长32米的b_147，.1到.9区间在90秒观察结束时仍跟踪，取消后记为失败；这一用例不足以证明急弯算法不可行。`drive-acute-2`改为长约4.18米的b_278，车辆近终点停住、零碰撞、无掉落，但90秒内未返回成功，自动任务结果仍CANCELED／NOT PASSED。原始证据：`log/startup-20261012-165118/tasks/s8-7-1791796343570-16/`。

取消前录包回读（`drive-acute-2/before-cancel-chain-readback.json`）显示LP正常命令0、轨迹速度0.1m/s；车辆到LP终点距离0.173993m，沿终点方向投影-0.081592m。现有tracker_core的越过终点0.08m停车条件成立，而tracker_node要求距离≤0.15m才回报到点，形成停车但不反馈成功的状态。未修改跟踪器、放宽到点阈值、伪造成功或归咎于原生GP/LP停止输出。后续须针对这一仿真跟踪器边界单独设计和验证；本轮ET3不关闭。

### 查看与操作

RViz在「地图/道路」页先点「读取当前道路／撤销候选」，再用「查看全图」或选边后点「定位所选路段」。绿色显示业务中心线，黄色显示所选候选边界。CARLA现在默认可见车辆附近路面；窗口中的W/S前后、A/D左右、Q/E控制升降，鼠标拖动控制朝向。按键以本机 `vendor/carla-0.9.16/CarlaUE4/Config/DefaultInput.ini` 为准；官方[0.9.16观察相机说明](https://carla.readthedocs.io/en/0.9.16/tuto_first_steps/#spectator-navigation)列出了鼠标与移动操作（其中Q/E方向文字与本机输入配置存在差异，故不混用方向说明）。

### 用户现场确认（2026-10-12）

用户针对修订后实际窗口回复：“CARLA 看清了，RViz 也能切换”。据此记录CARLA车辆／路面可辨认、RViz「地图/道路」页切换通过。该确认不扩展为全部道路编辑交互、复杂几何或动态任务通过；急弯到点反馈及上述专项验收仍未关闭，ET3状态保持开放。
