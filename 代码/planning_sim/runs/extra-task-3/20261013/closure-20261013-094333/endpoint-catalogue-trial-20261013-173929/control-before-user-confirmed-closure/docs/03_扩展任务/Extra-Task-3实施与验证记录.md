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


## 2026-10-13 关闭验收进行中（ET3仍开放）

证据根：`runs/extra-task-3/20261013/closure-20261013-094333/`。用户已确认跟踪器修复、新版重验、普通路段几何偏差≤0.05m、四项候选预算，以及静态通过后可试用/物理验收PENDING语义，批准见`approval.json`及项目契约。当前不得把试用应用成功当ET3通过。

### 已实施与检查

生成器v3把原先插入主路planView的短连接改成独立同平面派生道路，保持原业务控制点和端点切线。预算包含连接段、拟合控制点的含宽跨度及实际UTF-8字节；超限明确拒绝。切线解析检查与33点曲率采样并用；独立审查发现微负判别式重根遗漏，已增加导数顶点候选并按完整向量范数复核，反例成为回归。

跟踪器成功仍需≤0.15m、≤8°、实际速度≤0.005m/s连续1秒；越界/近点制动而不满足成功时明确FAILED/FAULT。前一帧只用于严格时序/新鲜度门内跟踪，不能独立证明到点或取消；未来停止帧立即制动，最新移动证据清停稳计时。SceneManager拒绝迟到任务结果改写已有失败/自动恢复控制。lookahead降至0.5m，不改原生算法。

界面使用“试用应用道路”，说明物理验收待完成；`road-ui-probe-1`验证读取、预览、非法编辑使候选失效、撤销及实际离屏呈现，未替代全部实际鼠标选边/路口消歧验收。

### 安装态纠正（必须按版本归属）

`adapter-regression-9`的256项是在源码优先路径运行；此前安装为复制副本，最近前帧终态安全修复和切线解析拒绝未装入旧真实会话。`adapter-regression-10`明确从旧安装导入得到6失败，原失败保留。`build-final-2`重新构建适配器后，`installed-source-hashes-final-2.json`核对全部28个Python实现源/安装字节一致；`adapter-installed-regression-11`真实安装态257项通过。正常入口重启至`log/startup-20261013-110039/`后独立物理重验。旧探针记录的源码hash不是进程加载指纹，不能用来宣称最终代码已联机验收。

### 物理结果与未通过项

旧v2全图37476个射线中87未命中；v3相同矩阵仍有5个精确端面未命中，全部在0.1mm向内有路面支持。`surface-matrix-2`仍是FAILED，不篡改为零缺面；`endpoint-precision-2`只证明有限端面数值边界。`geometry-boundary-1`普通区1312个实际边界样本在±0.05m内通过；折返、节点和重叠区域事先单列，未证明连续全图边界。

`acute-calibration-4`急弯三次、`asymmetric-reverse-drive-2`已允许双向的l_104非对称反向三次原生任务成功，归属于旧安装版本，最终安全版本须单独重验。原l_53不允许所试反向，GP6004真实拒绝；未改方向或用测试补规划能力。另一宽度过渡路由经过原生反向车行路径，前向执行器不支持，失败保留。

`transition-drive-2`原生任务成功但观察器仅取has_curve=True漏掉后续NavLimit，报告保留失败；修正为所有NavLimit更新后`transition-drive-3`宽度链与原生到点成功，身体角点路面缺失使物理失败。只读`seam-grid-1`1616个射线40未命中，b_26/l_47共节点附近约1–9mm空隙可复现。`transition-ray-diagnostic-1`由旧轮位置重建yaw，明确不是原角点精确重放；新探针记录角点XY/hits/frame。

独立审查发现承载探针只按z计命中可能把车辆自身误作道路；新版明确只接受已确认生成路面NONE/Road标签，排除Car并保留原始命中。旧布尔承载证据不能代替排除车辆命中的重验。轮位置减名义半径是高度代理，不是直接接触力/轮胎悬空状态；CARLA 0.9.16源码GetVehiclePhysicsControl返回wheel Location与Radius，未提供该API的接触力判据。不能单凭这些代理宣称连续轮胎接触已证明。

新接缝连接几何方案见`junction-seam-repair-proposal.md`，已按AGENTS第5节提交用户确认，未确认前不实施。两图完整复杂几何、专项动态/三次接缝重验、现场交互和最终交付负向/身份回读仍待完成；ET3保持开放。


### 最终安装版追加实测

`acute-final-installed-1`三次原生急弯SUCCEEDED，182个任务内物理采样均有排除车辆命中的四轮/四角路面；轮底名义代理最大绝对值≤0.000425m，原始碰撞0。该报告绑定双流非对称l_46活动world 99f60f...及已核对安装版本；不是旧默认world的整图复验。

`original-map-apply-final-1`另一原图111边由正式导入/候选应用完成，原生图及配置一致、clock单调。`original-surface-final-1`20907个实际路面射线0缺面，含全部10条OFFSET_FOLD边1%步长采样；`original-boundary-final-1`普通区1207个±0.05m边界样本0失败。有限采样不证明连续全域，也不替代该图动态承载。

`junction-endplanes-1.json`从transition实际bundle的OpenDRIVE末/首piece解析两路端面：40/40缺面点均在b_26/l_47横向原范围内并位于两开放端面之间，支持楔形接缝归因。端面四角/切线完整保存，未改活动地图。

`final-resources-30s.json`31个代表运行资源样本：项目进程RSS峰值约13.24GiB，A4000显存峰值8003MiB/16376MiB、利用率峰值99%、温度58°C，无采样错误或热降速。仅30秒代表采样，不是长稳、上限容量、实时tick或所有道路版本性能通过；监控器原S8 passed标签不作为ET3完成判定。

原图哈希仍分别为9bfbf4...与d6ec26...，112项前轮源码基线中当前12项变化均属于本轮适配器/面板/回归范围，原生算法未变化，见`source-hashes-current-1102.json`。完整最终差异/交付清理待本轮所有动作结束后记录。


`original-acute-final-1`原图b_170首次原生任务SUCCEEDED；73个任务采样四轮下方均有非Car生成路面，名义轮底最大0.000406m，原始碰撞0、无掉落。21个采样至少一个身体角点下方无路面，严格扫掠探针FAILED，停止后续重复，保留原始角点/命中/frame。待对照原公式包络区分真实道路缺面与原生路线/长车体越界；不自动加宽、不修改算法、不把原生到点直接当全面物理验收通过。


`body-formula-diagnostic-1`是未裁剪端点近距诊断，可能将已超端面的点算入道路，不能用于分类通过；第二轮按采样弦段投影裁剪，21个角点中17个在所有有垂足邻近道路的原侧宽之外，另4个无有效段内垂足，均不能当承载成功。该有限近似支持车体扫掠越过原几何范围，需要更严格包络审核；不把道路生成器自动加宽作为补偿。本体四轮仍有真实生成路面、零碰撞/掉落，与整车扫掠判定分别报告。


### 本轮开放交付状态（不关闭ET3）

`rollback-final-1`实际窄路世界启动日志明确ROAD_STARTUP_UNSUPPORTED，候选数据面未ready，协调器按180秒就绪超时正式MAP_SWITCH_ROLLED_BACK；原bundle/epoch恢复。该用例证明物理启动门及实际失败回滚，不证明原生窄路规划拒绝。`delivery-config-final-1`212条原生宽度与活动配置一致。最终会话`log/startup-20261013-110039/`，双流默认1/1/1.5（4.5m），epoch6、bundle ca6c44...、实际world49df540...；EDITABLE/IDLE，无任务/lease，实际油门0/制动1，速度约10^-8m/s。原图与原生算法保持。

第一份交付快照tracker为stale_state（输入落后约0.55s），原证据保留；第二份为no_task_lease，随后`delivery-tracker-idle-1`10秒201条均no_task_lease。只证明短时安全空闲，不称完整输入链健康或长稳。SceneManager的tracker_ready表示消息活跃，不能替代私有时序故障证据。

独立审查确认开放交付安全状态，要求限制两图往返/clock和代表任务通过，不把30秒资源、原生到点或零轮下缺面直接外推为ET3全通过。需求映射更新为`requirements-evidence-current.json`；本轮总状态及最终指纹见`result.json`、`source-hashes-final-current.json`，差异备份见`current-authorized-diff-1111.patch`。12个源码/配置/测试/面板变化均在本轮范围；未重置或覆盖已有用户修改，原失败和旧不可变bundle保留。

下一步仍是用户确认`junction-seam-repair-proposal.md`后固定接缝算法/反例、生成新不可变版本并重验；b_170严格包络与原生扫掠边界、复杂几何、最终版专项动态及现场交互继续。ET3保持开放，未进行Git提交/发布。


## 2026-10-13 v4显式接缝复验（阶段仍OPEN）

用户已批准显式接缝方案并重验；生产生成版本native-lanes-cubic-v4-explicit-seam-caps。备份及证据在 `runs/extra-task-3/20261013/closure-20261013-094333/seam-v4-20261013/`。主路、原图、业务拓扑、原生规划、左右宽度不改；新增接缝保持原端点切线和原公式范围，区域额外面积与重叠明确披露并单列物理验收，全计资源预算。共享别名节点拒绝；数值无法表达的接缝明确PENDING，不发零长或失真路面。源/安装284测试通过、28实现哈希一致，已正常重启运行版本。

双流实际新版762片段/约5.120km/XODR771745字节，在预算内。原b26/l47相同1616射线由40缺面降到0；全268派生连接12060射线0缺面；普通边界1305点按0.05m门槛通过。全图37476射线仍有l183精确起始端帽4点无命中，内移0.1mm均支撑只作诊断，原矩阵仍FAILED；不放宽判据。

首次真实Applyworld/bundle/epoch一致提交后，任务150秒超时，tracker收到odom落后中位约0.5秒/最大0.8秒，反复制动；未跨缝，失败保留。独立receiver采样不与失败重叠，不能据此确定DDS根因。完整正常退出、清DDS、直接启动同一v4world后，三次原生宽度过渡/跨缝成功，共976物理样本4轮/4体角支撑完整、碰撞0，GP及完整NavLimit2/1→1/1消费链符合来源；三次端点桥接共195样本也通过。轮位/射线是接触代理，非直接接触力。重启成功不覆盖Apply后控制链失败。

审查确认tracker_ready只看心跳，陈旧输入仍可能被判就绪；修复建议见新子根tracker-readiness-repair-proposal.md，公共就绪/应用提交及StartTask健康门语义收紧尚待用户确认，未修改该生产逻辑。急弯回归继续，非唯一路口/折返/包络及现场UI等未完成，ET3不得关闭。最新要求映射见父根requirements-evidence-current.json；失败、INVALID中断轮和后续成功均分开保留。

### v4后续回归及交付边界

急弯b278三次共174样本通过。随后非对称l104真实Apply成功，反向任务再次60秒超时；同窗persistent receiver的epoch2共1830条odom均age0，新receiver456条odom中位age0.45s、tracker中位age0.5s/最大0.8s，121/121状态tracker_ready真，支持reader读取路径差异，但DDS具体根因未定。健康门方案已补clock/odom同时停顿但心跳持续、当前新故障即时撤销、坏JSON/身份不续健康等边界；等待用户确认，未改生产ready/提交门。

最终通过正式事务恢复全边1/1/1.5m默认配置，epoch3、bundle fca807…、world 2e6909…；212原生字段回读一致、IDLE/无控制授权、实际throttle0/brake1/近零速度。通过的三类行驶证据属于之前f1bade…/edee3b…已测配置，不能直接归属当前default world；默认world独立静态物理采样另留证，动态及完整控制链验收仍未完成。新版资源超限、过期候选拒绝且真实world不变通过。ET3保持OPEN。

2026-10-13 v4本轮最终默认配置另留独立物理证据：1616接缝点与12060派生连接点0缺面，1312普通边界点按0.05m通过，完整37476点矩阵仍l183精确端帽4点FAILED。已测非默认配置三类各三次通行不直接归给当前defaultworld。公开健康就绪门尚待确认、未修改生产语义，阶段OPEN；本轮汇总见 `runs/extra-task-3/20261013/closure-20261013-094333/seam-v4-20261013/result-v4.md`。


## 2026-10-13 健康就绪门已批准并实施，真实切换重验进行中

用户明确批准健康就绪门、StartTask共用检查及同步延迟复现。备份、批准与新版证据在 `runs/extra-task-3/20261013/closure-20261013-094333/readiness-20261013-123935/`。生产修改仅SceneManager：合法当前epoch/任务、geometry与fault、原0.5秒odom freshness和墙钟快照有效性；当前坏状态立即撤销，外来/坏JSON不续时间。定义reason白名单按实际tracker代码，捕获深JSON RecursionError/大数溢出；未改消息/原生算法/到点条件/事务超时。

源码及安装态各347项通过、28实现模块字节一致；独立源码复审通过。source-tests-3与installed-tests-2误加载修复前安装版，两条新负向失败，原日志保留，标记INVALID_FOR_NEW_SOURCE；明确源码路径重验并构建后采用source-tests-4/installed-tests-3。正常入口新会话startup-20261013-124928，三轮切换后真实行驶与同步传输分析尚在进行，不据回归或进程存在宣称ET3通过。

健康门停钟补充：独立审查发现状态定时器用sim clock会随停钟停发。最终版仅把0.5秒状态/上下文发布改为既有STEADY_TIME；control_tick、lease、tick与终态不变。frozen-clock-before-1真实隔离Node失败，after-1同值clock停顿通过；frozen-clock-real-tracker-1和real-start-reject-1在隔离域223使用真实TrackerNode/SceneManager，完全停止clock/odom消息：50条stale_state，制动命令全throttle0/brake1，ready撤销；时钟单独恢复仍false，新鲜odom恢复后true。StartTask真实服务仅tracker陈旧时PLATFORM_NOT_READY/missing: tracker、空task_id；实测0 lease，全程EDITABLE/IDLE。传感器输入是合成fixture，不属CARLA物理验收；未订阅grant，未发授权为源码分支/上下文推断。source-tests-5/installed-tests-4各347通过，installed-source-hashes-4的28模块一致，最终三轮另计。


### 健康门真实重验结论与诊断版归属（2026-10-13）

健康功能版最后三轮Apply均完成，但真实native行驶仅2/3通过；第三轮StartTask PLATFORM_NOT_READY/missing tracker/空task_id，未执行native任务。冻结clock/odom的真实隔离Node拒绝与制动、真实暂停本会话runtime输入0.7357秒的StartTask/Apply拒绝和恢复、物理不承载候选180秒超时MAP_SWITCH_ROLLED_BACK均通过。仅能说明健康门与恢复机制有效，不能宣称输入延迟已修复。候选期间356状态全部tracker_ready=false；有限0.2秒DDS图快照的旧/新publisher各最多1，未发现重叠，不能排除未观测间隙或认定DDS唯一根因。

diag1/diag2仅添加每类最多1Hz实际输入/定时器耗时INFO；diag2进一步区分诊断前计算、上一日志写入和latest odom回调耗时，QoS/数据/控制门未变。源与安装347及28SHA通过；首轮fixture未初始化诊断字段导致26失败保留，经初始化修正后采用重验。diag2正常session startup-20261013-133623完成原地图/双流v4默认单次事务往返及有限clock/actualworld SHA；不能证明持续健康。legacy status为空bundle/world，用exact epoch/effective map和实际CARLA SHA核对；observer第2轮错用legacy bundle匹配而INVALID，第1/3轮是正式Apply健康门真实拒绝。

原地图v4普通边界1207点按0.05m通过，完整20907射线0缺面；原b170 native phase8但72样本13车身角点缺面、四轮全支撑/无rawcollision，严格动态FAILED。2000步原公式有限近似中13缺面角点均在包络外、最大约0.62m；这是诊断而非连续包络证明，不能用加接缝已解决原生轨迹/扫掠边界。功能版asymmetric l104内区反向3次通过，原生仅一次左右交换已核对；历史timeout保留，端点/路口不外推。

diag2独立延迟复现序列第1轮Apply后StartTask同样拒绝，序列停止未挑成功。与110秒实际入口旧stamp窗口对齐的独立receiver2201条age0，tracker2202条收到stamp age中位0.5s/最大0.8s，ready156false/66true；实际入口稀疏sample中位约0.45s，日志写入最大不足2ms。整300秒后自然恢复使总中位不同，不能混用窗口掩盖失败。正式恢复双流212条默认1/1/1.5，epoch6/bundlefca807…/world2e6909…，IDLE/control_allowedfalse/实际油门0制动1回读。汇总readiness-20261013-123935/result.json/md，原FAIL/INVALID均保留，ET3仍OPEN。

### 已批准单订阅投递试验（正在重验）

用户批准BEST_EFFORT depth1仅用于tracker /chassis/odom；其他publisher/native/QoS/clock/lease/消息/原0.5s freshness/0.15m/8度/1秒到点门均不变，不认定QoS唯一根因。备份、批准、完整源/安装347通过及28SHA在input-delivery-trial-20261013-134929；仅两处源码差异和合法反向patch已留存。正常启动第一次被防重复节点门拒绝，原日志保留；在旧会话退休后正常session startup-20261013-135646加载试验版，实际DDS回读runtime publisher RELIABLE/唯一tracker订阅BEST_EFFORT。

隔离domain223真实Node loss-gap-node-3通过：实际Subscription对象BEST_EFFORT深度1（Humble graph历史深度0未知亦记录），可靠publisher兼容；故意3/4缺帧仍fresh，>0.5s缺口ready撤销/全制动；到点与取消的已累计停稳均在陈旧后清空，恢复重新连续1s才各一次feedback2/9；迟到enabled续约和fresh输入无法重开closed lease，只有新epoch/task重置。loss1错误graphdepth断言INVALID；loss2未提供前向lookahead的合成轨迹触发真实fault，缺帧阶段有效、终态fixture INVALID；原始日志保留，第三轮采用有效目标后padding轨迹，不改生产判据。当前版冻结clock/odom真实StartTask拒绝/制动/恢复另独立通过。合成Node与既有fault/晚到action结果单元测试不归为CARLA物理通过。固定三轮Apply后首StartTask及跨缝、真实180s回滚继续；任一轮失败整系列FAILED，不重试并回退该单项QoS。


### 2026-10-13 单订阅试验失败回退与独立恢复

试验源tracker82e655…三轮固定首StartTask/原生跨缝全部PASS（990物理采样，0轮下/角点缺面、0原始碰撞）。原347项状态机回归、真实安装Node丢帧/长缺口制动与停稳证明重置/取消闭合lease、冻结clock真实StartTask拒绝、真实空闲runtime暂停拒绝均保留为各自有限范围，不归为完整物理取消或无限期稳定。

整项试验仍FAILED：rollback-1候选epoch5原180秒未确认；恢复旧world原120秒内服务器不可达，终态MAP_SWITCH_ROLLBACK_FAILED。carla-server-crash-1.log记录vkCreateBufferView失败/VK_ERROR_OUT_OF_DEVICE_MEMORY及Signal11。不能据此认定订阅QoS根因、显存泄漏或崩溃时占用量。rollback-fault-readback-1为public FAULT/all ready=false、实际CARLA超时；active pointer仍f1bade只证明未提交候选，不证明旧world已恢复。候选world-candidate.json的loaded也不代表车辆支撑或健康通过。post-rollback-reject探针因成功回滚前置失败未运行，不计PASS。

按批准失败规则精准回退两个QoS差异，tracker与trial/before备份完全相等SHA962b462…。健康就绪门和原阈值保留，源码与安装各347PASS、28模块经安装环境实际导入hash一致。统一构建采用契约--symlink-install；egg-link解析到真实模块，旧复制安装路径不能作为现安装路径。recovery-default-config-1经正式事务恢复212默认1/1/1.5；recovery-final-state-1实际world2e6909…与bundle fca807…匹配、epoch2、IDLE/no control、brake1/throttle0、tracker健康；会话startup-20261013-142932。此正常入口恢复单独判定，旧失败不改写为成功，当前REL原应用后输入延迟问题仍开放。

正式门复核修正：原b170严格探针13/72角点缺面FAILED保留为扫掠风险；T3-04硬门是轮胎承载/无掉落或接缝碰撞/关键场景三次，未查到所有车身角点始终有路面独立批准门槛。故仅角点断言不能宣布正式轮胎承载失败，亦不能把单次支撑完整/无碰撞当三次通过。G04/W05要求如实记录算法越界并区分几何失败与原生能力限制；不擅自拓宽道路、改native或新增验收门。l183全图严格矩阵4个精确端面缺点保持FAILED，多端口等未支持边界和现场UI仍待明确阶段范围。

证据与失败夹具分类：本轮目录input-delivery-trial-20261013-134929/的result.json、three-cycle-summary-1.json、rollback-1/、carla-server-crash-1.log、executed-qos-revert-1.patch、revert-*-tests-1.xml、revert-installed-source-hashes-1.json、recovery-*/及requirements-evidence-current.json。loss-gap-node-1/2/4原失败未覆盖，各INVALID sidecar仅解释探针前置（图QoS未知depth、终点缺forward point、目标等速无正油门），正确夹具独立loss-gap-node-5验证真实Tracker制动/证明/闭合lease；不归为物理能力。独立审查也确认预算限定单候选规模，不覆盖显存和累计重建性能；下一独立冷启动REL A→B→A仅作固定资源诊断，不改变既有试验FAIL。

独立REL冷启动资源诊断补记：默认A→l46宽B→默认A，固定两次正式Apply均成功，CARLA同一engine PID171704，进程GPU2504/2108/2502MiB；最终实际world/默认/空闲制动正确，公开tracker_ready却false，故PARTIAL、不能完整健康PASS。不存在用复现成功覆盖BE崩溃的归因。每步RSS原采的是CarlaUE4.sh wrapper；raw未改，实际engine RSS仅final-engine另采，不能补造前两步RSS。当前startup-20261013-143631，默认epoch3/brake1/no task，原REL输入问题继续OPEN。详见resource-diagnostic-summary-1.json。

### 2026-10-13 用户批准的新轮资源同步单订阅有限系列通过

新目录runs/extra-task-3/20261013/closure-20261013-094333/input-resource-trial-20261013-145422独立记录，不覆盖input-delivery-trial的GPU allocation/真实回滚FAIL。v4道路+BE源82e655，固定三轮首任务通过，329×3=987实际采样0轮下/车身缺面0碰撞；真实空闲runtime暂停与Node synthetic缺帧/停稳证明/闭合lease/冻结输入，347源/347安装/28模块hash通过。真实候选原180s后MAP_SWITCH_ROLLED_BACK，actual旧world/epoch/brake/health恢复，post-rollback旧epoch/bundle/已消费candidate拒绝通过；默认212配置正式恢复，startup-20261013-145959/epoch5/defaultfca/actualworld2e6909/IDLE/no control/throttle0/brake1/tracker健康。

只读资源观察器覆盖冷启动、三任务、真实回滚、默认恢复共908条1Hz raw，最大间隔1.021s；GPU总采样峰6721MiB/owned shipping engine5553MiB，engine RSS实测峰11645184KiB。在线float值带MiB导致peaknull，原始stdout和process/ROS完整，单独unit parser无parse缺失，未篡改raw。所有数值是采样峰，不认定GPU无泄漏/峰值未超限或QoS唯一原因。新系列有限PASS，旧系列FAIL仍证据链之一；v5几何和原b170正式3仍待执行，ET3不关闭。

2026-10-13资源覆盖补充：新轮原始908条中，92条尚无owned CARLA engine；816条有engine，其中第93条缺GPU进程使用值，其余815条有值。GPU CSV单位解析失败为0仅指总显存CSV，不能解读为每条engine值完整；缺值未填补。补充证据：`runs/extra-task-3/20261013/closure-20261013-094333/input-resource-trial-20261013-145422/resource-coverage-1.json`。

2026-10-13追加：b170正式承载三轮通过，任务采样73/64/65，共202，四轮皆支撑、轮底最大绝对值<0.000408m、无掉落/原始碰撞，native phase8且各轮有GP全NavLimit及实际LP输出。身体各13缺面（39/202）按用户明确决定记录风险，不声明完整车身包络，旧严格FAIL保留。raw physical209含任务外采样，不混作202任务样本。BE资源固定新轮独立通过；无外伸v5实际四个原端点仍全缺面，按约失败回退v4，旧默认world回读证实恢复。新端面承载片建议未批准/未实施，ET3保持OPEN。证据：`runs/extra-task-3/20261013/closure-20261013-094333/b170-formal-bearing-20261013-153517/formal-summary-1.json`、`runs/extra-task-3/20261013/closure-20261013-094333/line-expression-trial-20261013-151057/result.json`，下一方案`runs/extra-task-3/20261013/closure-20261013-094333/endpoint-bearing-repair-proposal-20261013.md`。


## 2026-10-13 端面片 v6 固定系列停止及独立 v4 恢复

用户批准通用端面片后，v6 SHA9ed6f...静态源/安装各365项、28导入/112保护通过；真实默认候选原四精确坐标支持，双流37476射线、1312普通边界点、15615派生片内部射线零缺面；跨缝/桥接/b278急弯/宽度转换各3次，共12原生任务、2315任务物理采样均phase8/四轮支撑/无掉落/原始碰撞。普通边界之外的6744节点/重叠/折返样本单列，不能称所有边界或连续全路面通过。

主助手误选l46 reverse .1→.9/150秒（当时l46wide/l104default）；原GetRoutePath返回空curves，断言先于设置位姿/目标/StartTask，0任务/规划/轨迹，4静止观察样本。原始FAILED和错误冻结协议保持，独立审查侧记INVALID_RECIPE_FOR_INTENDED_REVALIDATION / STOPPED；整个系列PARTIAL_NOT_ACCEPTED，不判端面产品回归或整体通过。正确l104 reverse .3→.7/60秒及配套2/1/1.5尚未执行；原图v6全矩阵/派生片/b170三次、原180秒真实回滚也均NOT_RUN，不以旧成功填缺。

按已批准失败停止/回退规则恢复精确v4 SHA85f89c...并归档v6及专属测试，保留BE tracker82e655...。源/安装各347、真实28导入与112保护均与已接受BE/v4基线一致。正常入口startup-20261013-163154后正式默认事务恢复fca807/world2e6909/epoch2，公开全就绪、实际world一致、IDLE无授权、throttle0/brake1。此独立恢复不替代v6未运行的原180秒回滚。当前运行v4仍保留l183原四点缺面；ET3保持OPEN。

停止v6系列资源原始1493条，1206实际engine观察，启动26及退出后261无engine，row27缺engineGPU项；独立采样总GPU峰6699MiB、engine峰5553MiB/RSS11705156KiB、最大间隔1.021秒、0解析失败，仅有限采样，不证明无瞬时峰/泄漏。v4恢复不混入本系列资源。

已做正确l104配方的v4默认宽度只读原生规划预检（1curve）；不外推非对称宽度/物理通行。纠正完整协议建议已保存：宽度转换后先全默认，再仅l104wide/l53default并核对l46默认、精确反向GP/MoveBase1:2；固定.3→.7/60秒三次，全套重新单独验证，冷启动一次、原180秒回滚和失败停止回退保持。重新启用已回退v6的新完整系列待明确批准；没有新尺寸/阈值/QoS变更。

证据：`runs/extra-task-3/20261013/closure-20261013-094333/endpoint-bearing-trial-20261013-154945/result.json`、`invalid-recipe-classification-1.json`、`stopped-series-summary-1.json`、`recovery-state-1/result.json`及`endpoint-bearing-corrected-protocol-proposal-1.md`。原失败/未跑项目/身体越界风险及现场UI保持开放，不关闭ET3。

批准前协议review进一步补严观察工具：新增独立实际配置/身份/反向GP硬门，当前v4完整实际212默认核验通过，精确纯函数四项错误配置反例拒绝；资源观察器v2 raw-first解析，正常/三项不可用反例通过，单独v4只读30样本诊断STOP_MARKER。协议冻结15脚本hash，缺资源覆盖/意外退出/到期停止系列。未重启或重新启用v6、未改变生产能力/验收门；新独立系列仍待批准。详见endpoint-bearing-trial-20261013-154945/corrected-fixed-runtime-protocol-1.json与observer_protocol_repairs。

2026-10-13用户明确批准纠正后的独立完整重验：复用已冻结v6端面片SHA9ed6f，尺寸/宽度/预算/BE/安全门不变；完整26步骤从头留证，不转移旧成功，反向严格l104 .3→.7/60秒三次，先默认再仅l104wide，完整actual配置硬核对、raw-first资源连续观察；失败停止回退。新证据：runs/extra-task-3/20261013/closure-20261013-094333/endpoint-corrected-trial-20261013-164729。已备份当前控制面及v4源码至新目录before/，正常停止旧会话后重新启用冻结v6，静态/物理仍待本系列验证，ET3保持OPEN。

纠正系列的验收编排独立review发现故障清理/退出码守卫不足；在当前跨缝探针自然完成3次PASS/真实exit0后，仅替换编排为executor2，不改冻结探针/生产/门槛。源及运行engine不变、资源连续，7个当前系列已完成阶段以目录/raw状态/script-used/原报告SHA显式绑定续接，无失败、无重跑或旧成功填充。旧暂停编排父进程控制退出及旧报告/log保留，不能当作探针业务失败或PASS。任何后续失败会SIGINT让探针落盘取消，再正常停止owned会话，root按约v4实际恢复。细节：runs/extra-task-3/20261013/closure-20261013-094333/endpoint-corrected-trial-20261013-164729/execution-continuation-checkpoint-1.json与execution-tool-manifest-2.json。


## 2026-10-13 纠正系列：原图观察器目录错误，停止及v4真实恢复

冻结v6源/安装365、真实导入28/112保护仅geometry；双流四精确点、37476路面/1312普通边界/15615派生内部射线通过；跨缝/桥接/b278/宽度转换/l104反向各3，共15原生任务2495采样，phase8/轮下/body（非b170）/无掉落原始碰撞/GP及全部NavLimit/LP均经独立核验。反向实际仅l104=2/1/1.5，l46/l53默认，反向1/2/1.5。原180秒真实候选失败成功MAP_SWITCH_ROLLED_BACK，旧身份/候选拒绝及actualworld/brake通过。原图Import/defaults-v6身份/健康/clock通过。

随后主助手观察器错误将333线状features（111normal+111left+111right boundary）全当111可配置道路，line27在实际Get/CARLA/原图物理探针前失败。原raw FAILED与executionFAILED_STOPPED保留，独立侧记INVALID_OBSERVER_CONFIGURABLE_CATALOGUE / STOPPED；整体PARTIAL_NOT_ACCEPTED，不称产品几何/配置回归或通过。原图v6矩阵/派生/b170三次和最终v6双流恢复NOT_RUN。按约正常stopowned0、资源STOP_MARKER；两个先前编排工具控制暂停/父137都保留，当前实际失败与它们区分。

1360原始资源/1352engine、同enginePID243650、启动8无engine、GPU无缺项/0解析失败，采样总GPU6569/engine5448MiB/RSS11754096KiB、间隔≤1.021s，范围仅停止系列，不外推泄漏/瞬时峰。v4geometry85f89c逐字恢复、BE82e655保留、v6测试归档，源/安装347、28import/112baseline完全一致。正常startup-20261013-171928经原图v4恢复/正式双流Import/default事务，epoch4/fca807/actual2e6909，全ready/IDLE/nocontrol/油门0制动1，独立恢复完成，不补v6未跑项目。

仅观察器v2修正为原有normal type/linetype目录选择，同时硬核整个effective仅normal三个批准宽度字段变、所有aux/节点/其他metadata不变。双图目录/类型和四错误配置反例通过，v4两图实际完整配置/版本world均通过。新fresh executor4无任何前缀继承，全部输出不存在才执行、退出0及真实失败清理守卫保持。新完整独立协议待批准，不重新启用v6/不接续停止系列；尺寸、宽度、预算、BE和产品门不变。ET3保持OPEN，原失败/未测原图物理/体身风险/特殊PENDING/UI范围保留。

证据：runs/extra-task-3/20261013/closure-20261013-094333/endpoint-corrected-trial-20261013-164729/result.json、invalid-observer-catalogue-classification-1.json、stopped-series-physical-summary-1.json、resource-final-analysis-1.json、recovery-final-state-1/result.json；新建议native-catalogue-corrected-trial-proposal-1.md与catalogue-corrected-fixed-protocol-1.json。


2026-10-13用户明确批准目录观察器修正后的独立完整重验：同冻结v6源9ed6f、尺寸/宽度/预算/BE及安全门不变，观察器只采用原有normal目录111/212并保护全图其他数据；无旧前缀/成功借用。源码/安装365各、28真实导入与112保护仅geometry通过；双图目录/类型及四配置错误/资源不可用反例在生产启用前通过。新证据 runs/extra-task-3/20261013/closure-20261013-094333/endpoint-catalogue-trial-20261013-173929，修改前v4/控制面备份before/；一次正常冷启动、全套固定步骤/各关键场景三次/原180秒真实回滚，失败停止原始留存并真实恢复v4。ET3仍OPEN，物理待本轮验证。


## 2026-10-13 目录修正后完整独立 v6 系列：工程验收通过，待现场关闭

状态：**PASS_ENGINEERING_FINITE_SCOPE_FIELD_UI_CONFIRMATION_PENDING；ET3保持OPEN**。用户最后批准“目录观察器修正后的独立完整重验”，本轮从零输出目录执行全部29步骤，无旧成功借用、无物理失败重试。同一冻结v6 geometry SHA `9ed6f881ffd901ca44298509ed6b408e03928ffc8314f936d6c7580c49bb60b0`，BE tracker SHA `82e655b2d27e098e515ed02b8c85695a6f76e9b15d797858a144aadc3ef0e9ba`。源码/安装环境各365测试、28实际导入、112文件保护在物理系列结束时通过；原图与原生规划未改。

本轮证据根为 `runs/extra-task-3/20261013/closure-20261013-094333/endpoint-catalogue-trial-20261013-173929/`。汇总 `result.json`、需求映射位于父目录 `requirements-evidence-current.json`；原始 `execution-result-4.json`、`independent-raw-physical-summary-1.json`、`independent-final-fixed-series-review-1.json` 逐项绑定实际版本与任务。

| 验证项 | 本轮结果与适用范围 |
| --- | --- |
| 两图目录与实际配置 | 双流212可配置道路；原图333线状features中111 normal道路、222辅助边界；全部辅助、节点与其他元数据保护通过 |
| 原l183四个精确端面坐标 | 同坐标4/4支持，距离0；旧v4/v5缺面FAILED不删除 |
| 默认道路有限表面矩阵 | 双流37476、原图20907射线，缺面均0 |
| 普通边界0.05m门 | 双流1312、原图1207测点通过；特殊节点/重叠/折返6744、3011点单列，不归为普通边界通过 |
| 派生连接/端面片内部 | 双流347区域15615射线，原图180区域8100射线，缺面均0；只证明采样位置 |
| 原生动态关键场景 | 跨缝、桥接、b278急弯、宽度转换、l104非对称反向、原图b170各3次，共18唯一任务2695任务物理采样；四轮支撑、无掉落、原始碰撞0、phase8、实际GP/全部NavLimit/LP均通过 |
| 正确非对称反向 | 全默认复位后仅l104=2/1/1.5，l46/l53默认；固定反向0.3→0.7、60秒×3，规划输出1/2/1.5，单次左右交换 |
| 正式事务负向 | 候选预算/失效拒绝保持活动世界；真实不支持候选按原180秒成功MAP_SWITCH_ROLLED_BACK，旧身份/已消费候选拒绝及实际旧world、健康、制动通过 |
| 两图切换及ET1标记回归 | 原图→双流v6真实身份与有限时钟通过；晚订阅873标记、212中心线、18951点，唯一(ns,id)、清空替换及实际有效图内容通过 |
| 场景保存恢复回归 | 当前12相关测试通过，scene_core整体hash及13保存恢复方法与旧证据一致；复用旧bundle真实v3恢复/错误world拒绝，仅限未变逻辑，不冒称新v6完整物理恢复重演 |

b170按用户已批准正式轮胎承载门通过；其204任务采样中39次身体角点越出原公式路面（每次任务13）。这属于原生算法扫掠限制，不表示完整车身始终受路面支撑；旧严格13/72 FAILED、旧v4正式39/202风险均保留，不能混用分母。轮胎支撑采用轮位置/轮底与射线代理，不是直接接触力测量。

资源原始1206条、实际engine1189条、同PID281818；执行窗1145条engineGPU均可用、解析失败0、最大采样间隔1.020544秒。启动前17条无engine，第18条engine已出现但GPU进程未注册，缺项原样保留未知，距第一执行步骤43.785秒，不填0。有限采样总GPU峰6798MiB、engine5520MiB、RSS11613916KiB。详见 `resource-final-coverage-1.json`；不保证瞬时峰、无泄漏或预算上限处性能，不认定QoS唯一根因。

默认端面承载片双流79处/原图36处，原LineString非唯一节点内外各1mm、原宽不变；外侧矩形面积之和0.3555/0.162m²（不是并集面积）。接缝/桥接的额外物理范围及重叠也保留审计，不称仅填原孔洞。仅静态通过可试用重建，候选仍明确物理验收待完成；每次Apply成功不等于新候选通过ET3验收。

### 本轮交付与界面来源补缺

独立审查发现既有UI01来源显示缺口，仅在面板私有显示缓存与文案补充当前值来源、源图SHA、bundle、epoch、候选值来源；已有Get接口与取值/Apply语义不变。修改前3文件备份在 `ui-provenance-before/`。build2与安装态 `ui-provenance-probe-2/result.json` 通过：l104实际默认回读→本地2/1/1.5预览→零数量公式→无效输入撤候选→真实回读撤销。截图 `ui-provenance-probe-2/road-preview.png` 已检查，无文本裁切。未初始化/全图默认来源分支仅源码审阅，不声称现场覆盖。

物理系列结束后的显示/probe三文件差异与保护见 `ui-final-source-protection-1.json`，不改写物理系列112文件原指纹。独立UI审查 `ui-provenance-independent-review-1.json` 无必修问题。统一正常stop/start部署至 `log/startup-20261013-182706`，实际RViz映射已构建面板库，当前epoch1/bundle `6b24386608c97ba59da3f22aa44ccc89eb0af6d154e1eb8f0323ec2e9de0b1a1`、actual world `3ecf0577bc227f56d405d3d135b9b476cbd7ca2b9cb15d31eb02f69cd17cc2e2`，212全默认、五项ready、无fault、IDLE/no control、实际油门0/制动1，见 `ui-delivery-verified-1.json`。这是单独GUI交付会话，不混入固定系列1206资源窗。

首次交付启动因刚停止后的旧ROS发现记录而安全拒绝；实际进程及no-daemon节点为空后正常启动成功。首次只读交付观察器误传生成器标识而失败，改用冻结协议实际值后通过；两个原记录及分类保留，不归为产品物理失败，不改写已完成固定系列。

### ET3最后现场核对清单

当前仿真已启动，无需另启实例。请在RViz左侧Planning Simulation面板完成以下核对；只使用已验收l104配方，结束时恢复默认。预计约5–10分钟；若任一步异常，保持ET3开放并告知步骤与界面提示。

1. 在“地图/道路→道路配置”点“读取当前道路 / 撤销候选”，选择 `l_104 | p_176 → p_175`。当前应为左1、右1、共用1.5m，候选左右各2.25m、总4.5m；能看到当前/候选来源、源图/版本/epoch，悬停可看完整身份。
2. 用“查看全图”“定位所选路段”及点击选路核对CARLA道路、中心线和RViz选中边界的位置/方向。重叠候选应可明确选择，不自动挑一条；RViz线条粗细不是物理宽度。核对所选路段真实道路显示与数值一致。
3. 只把l104左数量改为2，预览应为左右3.75/2.25m、总6m，候选来源“本地未提交编辑”，明确“物理验收待完成；尚未生效”。读取/撤销后恢复1/1/1.5；再将数量临时都改0，几何应左右0.75m、总1.5m，再撤销。零数量仅核对公式，不应用或行驶。
4. 用同一l104=2/1/1.5预览并“试用应用道路”。观察受理/等待真实回读与完成状态可区分、重建期间编辑/任务启动受控、完成后当前值与实际CARLA/RViz道路一致。随后仅将l104恢复1/1/1.5，预览并应用，读取确认全图默认。无需启动任务。若失败/回滚，保留提示并停止核对，不重复挑成功。
5. 确认按本节有限证据范围关闭：两张图默认与上述指定配方、六类各三次正式承载、普通路段0.05m与有限表面/派生采样；保留b170身体越界、特殊区域单列及资源采样边界。此结论不外推任意路线/宽度、连续全路面/全车身包络、长时间稳定性或预算上限性能。

用户反馈全部通过并确认范围后，Codex再只读核对最终实际默认world/状态并更新关闭记录。现场确认属于原有验收要求，依据AGENTS.md第4、7、8节与项目契约，不是新增物理重验审批。当前尚未关闭ET3。

最终控制面/交付独立审查 `final-control-delivery-review-1.json` 未发现工程阻塞或事实错误；host库映射采用主助手已保存事实与实际配置/状态互证，独立reviewer受隔离PID边界限制不声称重新读取host映射。现场确认已请求，ET3保持OPEN；用户通过后需新实际全默认回读再关闭。
