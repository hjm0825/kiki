# ET6 实施设计与验证记录

2026-10-16（Asia/Shanghai）。状态：设计与实现推进中，未验收、未关闭。

## 1 目标与本轮确认

以[ET6当前需求](Extra-Task-6独立动态车与停车避碰需求与验收标准.md)为基础，用户授权持续推进至可确认验收关闭，出现不确定项讨论后继续。

- 自车正常速度干预全部审计，尽量直接执行原生规划速度；不修原生算法、不补避障能力。
- 动态车辆和行人均在本轮范围；支持多个对象，先以2车+2行人混合场景验收。不得缩为仅一辆车交付。
- 车辆和行人均在RViz连续点击自由路线点，允许离开业务路网、横穿；统一v0/a/vmax，默认匀速，到终点停下，独立启动/停止。
- 平台范围验收关闭，原生超速、不绕障、不停车等缺陷独立留证，不作为原算法成功。
- 自车取消后实际停稳清空三色路径；自动到点或故障结束保留轨迹，下一任务开始清空。保留整次任务实际轨迹，包括取消/故障的制动过程。

## 2 Preflight与恢复

工程/Git根均为`/home/leador/planning_sim`，起点提交`61317fb`（ET5完成）。已有四份需求文档修改属于此前讨论，完整保留；本轮修改前副本见`runs/extra-task-6/20261016/preflight/before/`。原生模块指纹、核验摘要见同目录`native-source-manifest.json`和`preflight.json`。

源码位于`ws/src`；构建复用`ws`/colcon；运行复用根目录启停入口，原始日志`log`，主动证据`runs/extra-task-6`，构建内部日志`ws/log`。不新增进程/tick owner、外部服务或系统依赖。磁盘可用818G；python3/colcon/cmake可用。ROS文件在沙箱内被拒绝，已走正常权限流程运行两组基线测试，22项通过；沙箱失败不抹除。沙箱内进程列表不能证明宿主仿真是否运行，联机前另核验。

## 3 自车速度审计与方案

已发现的正常速度干预：`tracker_core.py`预判前方低速的制动包络、固定`speed_limit_mps`、距目标制动包络、目标距离/过冲归零，以及小于0.015m/s直接满制动。目标是移除这些自车速度再规划，让投影位置的原生轨迹速度直接成为控制目标。

保留轨迹投影/插值、转向跟踪、油门制动闭环和物理执行约束；保留手动取消、原生停止指令、失效输入、身份错误、故障保护。到点反馈只确认原生零速意图与实测位置/朝向/停稳，不用靠近目标直接锁存停车替原生完成任务。现有油门上限0.15来自ET1低速校准，须核验其对跟速的影响，不能称为物理极限；校准依据及允许误差待实测固定。

独立review正在检查PP延长段与到点反馈循环。撤限后若原生不能停准，记录真实结果，使用公开取消结束试验，不改原生输出或通过外围工具补成功。

## 4 轨迹生命周期方案

沿用SceneManager的自车任务与连续停稳权威、runtime真实位置发布。不新建清线服务或第二任务状态所有者。蓝/粉显示在开始新任务和取消停稳确认时清空；仅接受当前活动任务时间窗口的规划显示消息，终态后拒绝晚到旧路径重新绘制。原生消息没有task ID，时间窗口只能提供对应边界，不声称建立原生精确事务归属。

SceneManager统一拥有三色显示路径与停稳清空判定，runtime只发布原始定位：新任务清空并开始记录；取消制动期间继续记录；操作者取消并连续停稳后统一清空；SUCCEEDED保留；FAILED继续记录真实制动直至停稳再保留；空闲摆车不加入任务轨迹。清空时关闭规划消息时间窗口，避免恢复阶段STOPPING接收旧规划重新绘制。完整路径保留全部现有采样点，移除300点窗口；对长任务消息体积/CPU单独验证，不用截尾换性能通过。

绿色显示采用与规划线一致的地图平面展示约定，提高显示层、保持真实XY与朝向，避免z=0被路面遮挡；仅显示高度变化，原始定位真值不变。真实RViz视觉确认是最终证据。

## 5 动态对象实施方案（2026-10-16已确认）

复用现有SceneManager保存配置、runtime独占实体/运动控制、RViz交互和记录器。车辆物理控制使用VehicleControl，行人使用WalkerControl，不每帧瞬移、不使用Autopilot/导航AI或第二tick线程。车辆自身的v0/a/vmax、曲率及终点制动是场景脚本，与自车速度执行明确隔离。

已确认原生车辆/行人模型固定物理尺寸，不对车辆/行人做ET4静态网格缩放；沿用点击创建、选中、移动、删除交互。用户撤回车辆选路网段：车和人都通过自由点击路线点定义运动，依次经过各点，保留真实转向和跟踪失败。初始方向、路线接续、急弯可行性与物理支撑先验证，不用直线硬连不相接路段。

已确认增加独立动态对象配置/状态消息及公开配置、启动、停止、复位服务；服务请求带epoch、对象ID，运动状态带actor ID、motion ID、frame/stamp、速度和错误。具体消息字段见下表，不复用自车task lease。保存格式升到场景v5，继续读取v1～v4；旧场景恢复为无动态对象。新格式保存初始配置，不把运行中当前位置当初始位姿；不批量改写用户旧文件。

提议的最小接口如下，全部放入既有`carla_sim_msgs`，不新增ROS包：

| 项 | 提议内容 |
| --- | --- |
| `MotionConfig.msg` | 稳定object_id、kind（vehicle/pedestrian）、blueprint_id、初始map位姿、路线map点列、统一v0/a/vmax（两类均适用）；接收时校验当前地图及物理可行性 |
| `MotionState.msg` / `MotionStateArray.msg` | header/epoch、object_id/actor_id/motion_id、状态、实际位姿/速度、路线进度、错误、是否已实际停稳；runtime发布真实执行结果，SceneManager转交界面，不平行推进运动状态 |
| `ConfigureMotion.srv` | epoch、配置；回复accepted/operation_id/error_code/message和实际实体回读。SceneManager公开入口→runtime物理事务，不直接由UI改世界 |
| `ControlMotion.srv` | epoch、object_id、操作start/stop/reset/delete；回复受理/错误及操作编号。start每次生成新motion ID，stop等待真实停稳；reset/delete要求全场编辑门 |
| 场景v5 | 新增`dynamic_objects`配置数组；保存初始路线与参数、固定原生模型尺寸；读取v1～v4时该数组为空。新写v5、旧文件不变；旧版程序不得静默读取v5 |

车辆和行人统一连续点击自由路线点，均允许路外，但初始重叠、非有限参数、空路线和无物理支撑不算合法运行。路外业务允许不等于可以踩空。路线绘制期间预览，不在点击每个中间点时启动对象。编辑选中对象后显示独立开始、停止、复位与对应参数；单次批量运行不是本轮要求。

普通自车取消/到点不影响动态对象；场景故障停止全部。任何实体、路线、道路、地图、恢复编辑前检查全部相关对象真实停稳；动态对象独立停止在自车任务中仍可操作。停止后启动沿剩余路线建立新motion，完成后显式复位再运行。记录覆盖自车任务前/中/后，日志失败拒绝或停止对应运动。

## 6 实施与验收路线

1. 速度与轨迹最小实现：定向单元/状态边界测试、原生指纹、构建/安装态、真实显示与驾驶对照。
2. 动态接口及v5确认后实现实体/运动/记录/恢复核心，再接RViz车辆路线与行人折线编辑。
3. 车辆、行人各自物理运动校准，确定速度/位置/制动误差和允许输入范围；正、零、负加速度、初速与终点分别留证。
4. 2车+2行人混合场景：独立启动停止、自车任务前中后、取消不联动、真实障碍更新、编辑拒绝、保存恢复、旧身份/过期/记录故障、碰撞与失联处理。
5. 对照全部需求建立证据映射；原生缺陷与平台缺陷分别归因。相关回归、独立review、用户视觉确认后方可关闭。

未通过或尚未执行的项保持OPEN。ET5-P01停机异常及原生缺陷保留，不因本阶段通过自动宣布已修复。动态接口、v5兼容、固定尺寸和统一路线/速度操作均已确认；实测误差待物理探针后冻结。

## 7 当前实施证据

- 2026-10-16首轮速度/轨迹实现定向测试123项通过：`runs/extra-task-6/20261016/preflight/first-implementation-tests.log`。包含原生微小正速不强停、近点/过冲正速不提前到达、完整历史、取消停稳/间隙、故障尾段与晚到规划显示。尚非真实物理或视觉验收。
- 独立速度审查发现原生末端goal_vel=0.1及延长段后才发零速的链路，后续联机需单列到点失败；不修原生或提前反馈补成功。
- 宿主只读核验无CARLA/ROS仿真进程，2000～2002端口空闲，RTX A4000可用显存15200MiB；旧会话PID文件保留，不据文件认定进程仍运行。
- 速度/轨迹首轮diff已交独立review；动态实现及物理/视觉验收继续OPEN。


### 2026-10-16 动态核心接入进展（尚未物理验收）

- 回归：单一SceneManager轨迹所有者版本452项通过；动态配置/格式与记录基础版本483项通过；运行与记录接入后484项通过；增加记录握手、epoch隔离和车辆曲线等用例后496项通过。分别见`preflight/adapter-regression-1.log`至`adapter-regression-4.log`，均位于`runs/extra-task-6/20261016/`。首轮123项属于先前两处管理路径的实现，已被后续实现替代，不能作为当前所有权设计证据。
- 新增MotionConfig/State/StateArray及ConfigureMotion/ControlMotion；场景v5读写纯逻辑与旧v1～v4只读兼容已测。运行端仍是唯一CARLA tick及动态实体控制者，SceneManager只提交配置事务并保存确认配置。
- 原记录器承接独立motion记录，STARTING阶段先创建文件，首帧实际写入后方可放行；后续确认引用已写入帧时间，旧确认、重复确认、写入停滞不能续约。终态记录持续到实际停稳，碰撞事件携带自身object/actor/motion与对方身份。
- 动态实体更新/复位复用已停稳原实体，不先销毁原对象；核验位置、朝向、倾斜和连续停稳。失败恢复、RPC结果未知、旧epoch与记录失败须显式失败，不能报成功。相关真实物理事务仍待验证。
- 自车任务和动态运动共用既有进程间场景锁，进程内按持有原因释放；自车取消不会释放仍在运行的动态对象所需锁。换图/恢复不能与动态启动并发执行。场景权威失联或FAULT会触发全部动态对象制动。
- 车辆自由点形成通过路线点的连续三次曲线，按实测轴距/转向能力预检；行人直接按折线行进。`motion-safety-1.log`保留8通过/1失败：反向曲线采样漏过尖点；已补反向切向检查并在496项回归通过。曲率采样检查不是全域数学可行性证明，实际跟踪失败仍须报错。
- 待完成：RViz动态对象统一操作、恢复/换图混合负向用例、真实CARLA车辆/行人运动与参数校准、2车+2行人混合场景、原生速度实际跟随、完整轨迹显示与性能、最终独立review及用户视觉确认。临时路线容差/支撑判据尚未作为验收阈值冻结。


### 2026-10-16 首轮真实物理探针

正常入口会话`log/startup-20261016-104622/`使用当前活动bundle `bb4ef84e…`（几何元数据含每侧3m辅助面，world `f1fb3f00…`），空场景启动。活动指针未改，不能沿用历史其他bundle的hash。通过公开配置/控制服务分别运行车辆0.5m/s直线10m和行人0.8m/s直线6m，均真实终点停稳；单车/单人探针不代表2+2混合验收。

车辆运行峰值1.27107m/s，终点误差0.29134m；行人峰值0.800006m/s，终点误差0.13342m。车辆起步超调需修复，尚不通过速度验收。原始状态、公开操作和分析分别在`physical-car-1/`、`physical-ped-1/`，独立motion日志在该会话`motions/`；首版manifest缺完整world/源码元数据已补到后续版本，首轮仅为探索数据。此轮起步约1.1秒未动后产生峰值，不能删除起步数据以降低误差。

随后把动态车辆油门执行上限从0.45调整为可校准参数0.15（不改名义v0/a/vmax，不改自车原生目标），通过正常停止/启动入口复测；这是执行校准尝试，不是已通过结论。原会话停机异常仍按ET5-P01留证，不在本轮冒认已修复。

### 2026-10-16 界面接入、负向审查与起步诊断

以下证据均位于 `runs/extra-task-6/20261016/`，仍不构成阶段关闭。

- RViz接入车/人共用自由折线路线、v0/a/vmax、独立启停及复位；动态对象固定尺寸。补齐动态运行时仍可设置自车目标的前后端门，保存场景不再被动态运动本身阻止。真实混合场景及视觉验收尚未完成。
- 独立审查修复：静态手势拖出再回原点的最终意图丢失；动态旋转的车体中心与后轴参考点不一致；普通操作结果未知时不能选其他动态对象或停止；明确拒绝后路线草稿丢失。停止请求独立按对象跟踪，不能清除原未知操作。
- 第二轮审查补齐未知结果与明确拒绝的区别：`MOTION_OUTCOME_UNKNOWN`/超时保持锁定，不能重新提交草稿；停止确认绑定actor/motion身份、发送时物理帧和源时间戳，并要求真实新帧不早于操作终态时间。重复/倒退的motion数组时间戳不刷新新鲜度。
- 六项隔离GUI协议用例通过：`gui-verified-motion-stop-pending/`、`gui-verified-motion-stop-stale/`、`gui-verified-route-unknown-response/`、`gui-verified-route-unknown-terminal/`、`gui-verified-route-rejection/`、`gui-verified-return-origin/`。覆盖启动已生效但终态丢失后分别停止两对象、不能提前报本次停稳、保留原未知状态、旧帧/重复数组、未知结果不能重试、已知拒绝保留草稿及拖回原点。测试使用合成服务端，仅证明GUI协议，不提供CARLA物理验收能力。此前GUI启动因Snap库路径冲突失败的日志，以及首轮旧帧负例失败，均保留；后者进一步加入源时间与操作终态关联后通过。
- 最新无告警RViz构建见 `preflight/affected-build-8.log`，两项C++测试目标通过见 `preflight/rviz-unit-tests-2.log`。适配器502项通过后增加车辆前进挡状态机测试，最终503项通过见 `preflight/adapter-regression-11.log`；`adapter-regression-9/10.log`保留测试假对象缺少存活属性、转向曲线为空的失败，未放宽产品判据。145个原生源码文件hash保持，见 `preflight/native-source-check-2.json`。
- 车辆速度探索：`physical-car-2`（油门执行上限0.15）峰值0.730043m/s；`physical-car-4`（0.125）峰值0.932303m/s，均目标0.5m/s。仅降低油门不能稳定解决起步过冲。`physical-car-3`在0.1试验时故障终止，不作为速度通过；历史故障根因证据不足，不能把后续纳秒精度修复反向当成已证明原因。
- 正常会话 `log/startup-20261016-114617/` 的 `physical-car-5`重复测到0.730043m/s。只读CARLA采样 `startup-observation-1/`显示：油门0.15、刹车0、手刹关闭时，实际挡位为0且速度近0约3.5秒，随后切1挡并出现突增；位姿差分也证实发生实际运动。采样器只读，不tick、不改物理参数、不控制实体。
- 据此动态车辆STARTING新增零油门/满刹车准备前进挡，回读前进挡后开始名义速度时间线，运行阶段恢复自动换挡；5秒未确认则显式失败并制动。不瞬移、不直接赋速度，不修改自车原生规划。修改前源码备份为 `preflight/before-forward-gear-motion_runtime.py`及`before-forward-gear-test_motion_safety.py`。物理复测在 `physical-car-6/`和`startup-observation-2/`进行，结论须以完成后的原始数据为准。

仍待：车辆/行人正负加速度及转弯/失支撑实测、允许参数与误差范围共同确认、2车+2人完整混合与保存恢复、真实自车速度跟随、三色路径清除与绿色完整历史的真实显示、故障边界和最终独立review。ET6保持OPEN。

挂挡修复首轮物理结果：`physical-car-6/summary.json`与`analysis.json`记录0.5m/s目标直线10m完成并停稳，起步超过0.05m/s的延迟0.15秒、运行峰值0.574170m/s、终点误差0.274547m；完整RUNNING速度绝对误差P95为0.074607m/s。另列起步2秒后且参考仍为0.5m/s的稳定段P95误差0.054942m/s，仅用于诊断，不删除起步样本或替代完整运动指标。相比同上限旧实现的3.55秒/0.730043m/s有所改善，但仍有波动，尚未冻结阈值或宣布速度验收通过。会话为正常入口`calibration-launch-5.log`所指会话，真实挡位/控制/位姿采样在`startup-observation-2/`。

### 待确认：动态操作结果的权威身份关联

第三轮独立审查发现：成功start回执晚于STOPPED/FINISHED时，前端只接受STARTING/RUNNING/FAULT而永久等待；快速start→stop、尚未收到新motion_id时，stop冻结旧ID也会永久等待。不能通过放弃身份检查或接受任意STOPPED解决，否则重新引入旧状态冒充本次结果。

建议最小接口补充（本段为提案，尚未修改消息定义）：

| 现有接口 | 新增字段 | 职责 |
| --- | --- | --- |
| `ControlMotion.Response` | `uint64 actor_id` | 与已有`motion_id`一起，由runtime返回真正被控制的实体/运动身份；start和stop均填写 |
| `OperationStatus` | `string object_id`、`uint64 actor_id`、`string motion_id` | SceneManager完成动态控制操作时透传runtime确认身份；其他现有操作留默认空/0，不改变其含义 |

复用现有服务/终态topic，不增加进程、状态所有者或持久化版本。前端普通start以成功结果中的身份匹配新物理状态，允许同一运动已STOPPING/STOPPED/FINISHED；stop以其成功结果中的权威身份替代点击时可能过期的运动ID，并继续要求epoch、物理帧、源时间和连续停稳真值。结果丢失或未知仍不解除普通pending。runtime是身份来源，GUI不能推断/编造motion_id。

变更成本：消息、适配器、RViz及相关消费者需一起重建/重启；历史scene v1～v5文件无变化，原生算法接口不变。新增验收反例为“start终态晚于停止/停稳到达”和“start后未收到新运动状态立即stop”，并重跑现有未知/旧帧负例。按AGENTS第1节公共接口变更要求，用户确认后实施；其余独立物理校准继续推进。

### 2026-10-16 正负加速度物理探针补记

同一正常会话 `log/startup-20261016-115538/`，全部通过公开配置/控制接口，配置与原始逐帧数据分别保存在以下目录：

| 目录 | 配置与范围 | 物理终态 | 实际速度峰值 |
| --- | --- | --- | --- |
| `physical-car-7/` | 车辆，v0=0、a=0.2m/s²、vmax=1m/s，直线10m | FINISHED且连续停稳 | 1.008769m/s |
| `physical-car-8/` | 车辆，v0=1、a=-0.2m/s²、vmax=1，直线10m | 曲线降至零后STOPPED，非到点 | 0.732663m/s |
| `physical-ped-2/` | 行人，v0=0、a=0.2m/s²、vmax=1，直线6m | FINISHED且连续停稳 | 1.000008m/s |
| `physical-ped-3/` | 行人，v0=1、a=-0.2m/s²、vmax=1，直线6m | 曲线降至零后STOPPED，非到点 | 0.880084m/s |

所有实体均从真实静止状态起步，非零配置初速保留物理启动过渡；负加速度场景没有瞬间获得v0，不声称全程实际减速度恒等于配置值。车辆7/8复用已存在的停稳车辆，区别于车辆6的新实体起步。四项只是直线参数探索，不能替代2车+2人同时运行、曲线路线或任意速度范围验收。`probe_actual_motion.py`仅新增公开参数`--initial-speed`/`--acceleration`，不在测试内驱动、补偿或修改仿真时钟；旧脚本备份为`preflight/probe_actual_motion-before-acceleration.py`。

新增两个物理事务单元反例通过，见`preflight/motion-transaction-tests-1.log`：删除等待实体与碰撞传感器均从snapshot消失；失败恢复不能仅凭XY匹配，错误高度/yaw/roll/pitch不得报告恢复完成。这些是假对象边界测试，不是实体销毁和恢复的真实CARLA验收。

### 2026-10-16 混合场景与自车路径首轮联机

`physical-mixed-1/summary.json`证明当前公开服务下的2车+2行人混合生命周期及v5恢复通过：四对象同时RUNNING；运行中实体配置被`MOTIONS_NOT_STOPPED`拒绝；自车目标设置和保存成功；独立停止第一辆车时其他三者保持RUNNING；重新启动生成新motion_id并继续剩余路线；四者最终FINISHED且停稳。运行中保存的是初始配置，公开load_scene重启数据面后epoch从1变2，四者以新actor_id、空motion_id、IDLE和原初始路线/位置恢复。七个检查点及原始消息见该目录；五段运动档案完整性另审计到`recording-audit.json`。不是完整GUI、碰撞或自车混合任务验收。

随后 `ego-cancel-paths-1/`按真实原生任务验证取消前置条件失败，保留FAILED：自车速度达到1.001479m/s，粉色路径存在、绿色累计125点，但蓝色显示路径始终为空，未满足脚本取消前置条件；车辆继续至末端并触发`destination_overshoot_outside_arrival_tolerance`。任务原始档案为`log/startup-20261016-115538/tasks/s8-2-1792123947828-5/`，原自动场景标签为obstacle_stop且NOT PASSED，不能作为算法避障通过。动态对象此前已独立启动，不能用单独任务自动报告替代平台需求映射。

路径源码核对发现实际缺陷：任务开始时间`1807668762414ns`乘1e-9得到`1807.6687624140002`，相同消息的sec+nanosec换算得到`1807.668762414`，会被严格“小于任务开始”错误拒绝。已将规划路径任务门与逐流顺序门改为整数纳秒；新增同帧接受/旧一纳秒拒绝用例，506项回归通过见`preflight/adapter-regression-13.log`。原始任务bag启动较晚，未捕到一次性原生全局路径，故不能仅凭此认定蓝线空白的唯一历史原因；下一轮探针在启动任务前额外订阅原生路径进行复核。构建见`preflight/path-nanosecond-build.log`；前次构建命令参数位置错误的失败日志原样保留。

末端记录显示，tracker在越过原生destination后仍接收约0.1m/s目标，距该destination约0.149215m时首次接收零目标，实际停止后距离约0.150802m，超过既有0.15m门。该记录不更改原生规划，也不放宽到点门；原生destination与用户目标的差异、规划减速余量及真实执行贡献继续单列核对。故障后平台15秒健康守卫停止数据面，保留原退出日志；本轮失败未被后续重跑覆盖。


### 2026-10-16 三色路径与完整实际历史复测

正常会话 `log/startup-20261016-121706/`、epoch=2。`ego-cancel-paths-2/summary.json`真实原生任务通过取消协议：取消前自车0.573668m/s，蓝/粉/绿分别201/300/33点；制动期间绿色继续增长到39点；连续停稳后以同一时间戳清空三色，随后3秒未回填旧路径。此时四个动态对象仍保持RUNNING，证实自车取消不代停动态对象。`path-truth-audit.json`核对蓝线与直接订阅的原生路径一致、39个绿色点与同时间真实odom的XY/朝向一致。此前失败目录不改写。

`ego-long-history-1/`进一步运行约71秒的真实原生任务，四个测试动态对象停放在自车后方。取消前绿色350点、取消时速度0.960184m/s；制动期间增加6点到356点，三色清空时间戳均为415329490546ns，之后无回填。独立`path-truth-audit.json`逐次验证整个前缀不变，并核对356点全部对应真实odom，首尾时间344279489487ns至415279490545ns。由此证明超过旧300点上限后保留完整历史；不把消息正确等同于最终可视效果通过。对当前RViz窗口的XComposite截图返回BadMatch，未产生有效图像，视觉验收仍待完成。

补充跨任务时间边界用例：新任务同时拒绝早1ns的全局/局部/实际轨迹，接受精确起始时刻三类输入；9项路径单测通过见`preflight/path-cross-task-tests-2.log`。首轮测试把odom坐标系误写成map导致拒绝，修正测试夹具而未改产品门控，失败日志`path-cross-task-tests.log`保留。

曲线路线探针复用公开配置接口，仅增加可选自由路线点参数，修改前备份`preflight/probe_actual_motion-before-curves.py`；不在探针中tick、瞬移或施加执行控制。


### 待确认：独立动态对象无法跟随与停车失败的判定

独立review只读反例证实三个实现缺口：正参考速度下连续60秒原地不动仍RUNNING且无error；行人偏离路线100m仍RUNNING；STOPPING持续有真实速度时无超时出口。车辆既有tracker的0.5m横向偏离和无前向点异常有效，但不能替代停滞/路点无进展监控。以上均不能以成功曲线案例掩盖。

建议只针对独立动态对象（不作用于自车原生速度规划）：RUNNING期间到下一路线点的最小距离连续5秒未改善至少2cm，并且此等待期间参考速度积分已要求前进至少0.25m，判MOTION_NO_PROGRESS；到达下一点重置进展观察，operator stop/resume重置本次观察，参考速度归零按既有规则停下，不误判低速起步。行人相对当前折线段的横向距离超过0.5m判MOTION_ROUTE_DEVIATION（车辆沿用现有0.5m曲线路径偏离门）。STOPPING持续10秒仍未取得真实连续停稳确认，判MOTION_STOP_TIMEOUT并继续制动；不得宣称停稳或解除实体编辑门。

这些数值为待确认的首轮保守门，不承诺任意参数下的能力。实现后验证慢速/正加速/暂停续跑不误触发，以及停滞、远离路线、重复帧/断帧、无效制动等反例；原始失败日志必须保留。现有OperationStatus身份补充提案仍独立待确认。


### 2026-10-16 真实转弯及动态几何输入验证

`physical-car-curve-1/`车辆0.5m/s按相对初始方向(0,0)→(8,1.2)→(16,0)通过温和曲线，真实FINISHED/停稳，峰值0.572217m/s，中间点最近距离0.010439m，最终误差0.281786m；逐帧最大位移0.027258m、路点序号依次1/2，无运动瞬移证据。`physical-ped-curve-1/`行人0.8m/s按(0,0)→(2,2)→(4,-2)→(6,0)横穿折线，依次1/2/3并FINISHED，三个后续路点最近距离0.101501/0.108592/0.142670m，最大逐帧位移0.040034m。以上只覆盖当前模型、地图支撑及这两条路线，不能证明任意曲线均可跟随。

`moving-inputs-3/`只读同整数纳秒聚合motion真实轮廓、odom、点云与栅格，110帧中含66个RUNNING且实速>0.05的车辆样本，当前轮廓顶点距点云≤0.21m且栅格范围内中心占据值100。原生local_path_planner订阅两种输入，route_planner_node订阅点云；记录DDS订阅身份，不改原生算法、不加入预测或自动避让。原始变换、实际轮廓、点云及相关格值保存在frames.jsonl。前两轮观测器启动时间与运动错开，moving_samples=0，保持FAILED；第三轮同步启动观测器与公开服务探针后取得运动证据。`physical-car-curve-2/`为该同步轮对应车辆运动，FINISHED、峰值0.572366m/s。行人输入仍待单独同帧运动采样，不用车辆结果代替。

RViz截图工具XComposite失败后改用既有Qt单窗口截图入口成功；确认窗口PID69352、ROS_DOMAIN_ID173、项目配置。当前视角原为(-35,-335)，不含自车区域；仅通过界面把当前查看坐标调至(321,-228.6)，未保存配置或改变场景。运行画面`ego-visual-history-1/rviz-moving.png`含真实蓝/粉/绿路径；实际轨迹区域存在配置色RGB(0,220,100)，灰色栅格外仍可见。此为助手截图核验，不替代最终用户视觉确认。


### 2026-10-16 负向实体事务、行人输入与速度来源核对

- `moving-inputs-ped-1/summary.json`补齐行人：56个同帧观测中26个运动样本，实际轮廓对应原算法输入的点云和栅格，通过；对应公开运动为`physical-ped-curve-3/`。
- `physical-infeasible-1/`通过公开服务提交需单点反向的车辆路线，明确返回MOTION_ROUTE_INFEASIBLE。逐个核对原四对象actor_id、配置、实际位置与停稳状态均保持。
- `physical-unsupported-new-1/`在当前路面外配置新测试车，8秒验证超时后返回MOTION_VERIFY_FAILED，原对象不变。只读CARLA采样`unsupported-observation-1/`捕捉临时actor37下落至Z=-317.874m，之后实体消失；原车辆集合27/29/35在首尾一致，见cleanup-audit.json。没有借测试直接驱动或强制恢复实体。这仅证明新实体创建失败清理，不能代替既有实体移动失败恢复或运动中失支撑。
- `ego-visual-history-1/`真实任务取消协议再次通过：350点起取消、制动期间至355点，三色统一清空、无旧线回填；运行和停稳后的两张RViz截图已核验，后者只剩路网原有标线，任务三色均清除。当前查看位置临时改到旧起点附近，不保存为新默认。
- `ego-visual-history-1/native-speed-audit.json`将真实bag中的原生TrajectoryInfos和odom，与独立录到的tracker_status按各自源时间戳对齐。1366个tracking样本的原生投影速度全部与tracker目标一致，最高原生/执行目标均1m/s，实速最高0.983224m/s，匹配样本完整速度误差P95为0.061401m/s。前29帧（1.45秒）因任务bag尚未录到对应消息而未匹配，单列native-speed-unmatched.json，不算通过样本、不宣称完整覆盖起步；也不把速度结果当作原算法到点成功。原生源145文件重新hash无变化，见preflight/native-source-check-3.json。

仍待用户确认操作结果身份字段及无法跟随/停车失败判定方案。其余尚未关闭项包括允许参数/误差范围、真实GUI动态编辑与快速启停、既有实体失败恢复、运动中失支撑/碰撞/记录失效、旧场景联机兼容和最终用户视觉验收；ET6仍OPEN。

本轮收尾：新增跨任务纳秒边界用例后，适配器507项回归通过（preflight/adapter-regression-14.log），git diff --check通过。独立review复核356点原始轨迹无新增路径问题，确认前述动态失败出口仍是待修缺口。当前会话无活动自车任务或动态运动，测试四对象已停稳；未宣告阶段关闭。

用户已确认动态对象5秒/2厘米/参考累计25厘米、行人偏离0.5米、停车10秒失败方案。实现计时使用仿真时间；无进展监控仅累计连续新鲜真值帧，对断帧重建观察窗口，重复帧不延长停稳证明；参考累计采用运行端实际下发的目标速度（含独立对象终点制动），不干预自车。修改前恢复点为preflight/before-failure-watchdog-motion_core.py与before-failure-watchdog-motion_runtime.py。操作身份接口提案仍待确认。


### 2026-10-16 已确认故障门实施与低速物理反例

已按用户确认实现5秒/2厘米/累计参考25厘米、行人0.5米偏离、10秒停车失败；全部只作用于独立动态对象。重复/旧帧不延长停稳证明，仿真或墙钟断帧重建进展窗口，停稳证明优先于同帧停车超时。定向39项和适配器522项通过（`preflight/motion-watchdog-tests-1.log`、`adapter-regression-15.log`），独立review未发现故障门新增阻断。

`watchdog-car-slow-1/`、`watchdog-car-slow-2/`以v0=0、a=0.02m/s²、vmax=0.5m/s、6m直线均触发真实MOTION_NO_PROGRESS并停稳；保留失败。只读`slow-start-observation-1/`证明321样本均已1挡，约1.6cm净位移实际为倒退，不能算有效进展。根因是独立车把3D速度模长送入纵向反馈，失去方向，微小倒退被当作前进速度。修改为与自车相同的`carla_velocity_to_base(...)[0]`有符号纵向速度；实际状态及停稳证明仍用速度模长，不改原生算法、PI参数或故障阈值。恢复点`preflight/before-signed-speed-motion_runtime.py`；独立review复核坐标/符号及逆向保护通过。

相同配置`watchdog-car-slow-3/`实际FINISHED并连续停稳：514样本、峰值0.531087m/s，首5秒向目标进展0.054809m；完整RUNNING速度误差P95为0.063624m/s。仅证明该低速正加速配置可完成，不宣称任意参数速度精度通过；允许范围/误差门仍待冻结。

### 2026-10-16 记录失效物理测试发现缺帧完整性缺口

正常会话`log/startup-20261016-125612/`，`physical-recording-loss-1/`在验证PID/项目安装入口/ROS域后暂停本工程记录器2秒，并在finally恢复。动态车按预期进入MOTION_RECORDING_LOST、制动且真实停稳，记录器恢复。但`recording-audit.json`为FAILED_FALSE_COMPLETENESS：源帧14946跳至14988、缺41帧，档案manifest却complete=true。原始失败及档案保留，不能以停车保护通过掩盖证据完整性缺陷。

已补每运动源帧和整数时间戳连续性检查：缺帧/重复/倒序锁存MOTION_RECORD_GAP并发失败ACK，继续写后续真实故障及停稳样本，关闭档案时标为不完整。独立review指出终态不得把空error写回并覆盖异步writer错误，已改为只有非空源错误时合并；确定性交错反例证明旧实现可清空异步写盘错误、新实现不会。530项全量回归通过（`preflight/adapter-regression-19.log`），构建`record-gap-build-2.log`。`adapter-regression-17.log`为沙箱ROS初始化失败，不作通过证据；正常环境18/19分别529/530项通过。

物理中断复验待本轮新会话完成。首次正常重启`record-gap-launch-1.log`因旧ROS节点短暂仍可见被守卫拒绝，失败原样保留；确认旧进程退出后重试，未绕过启动保护。操作身份接口提案仍待确认；ET6保持OPEN。


### 2026-10-16 记录中断、慢速与续跑复验

正常会话`log/startup-20261016-130623/`：`physical-recording-loss-2/recording-audit.json`通过，暂停记录器2秒并恢复后，源帧12491→12533缺41帧被MOTION_RECORD_GAP准确标记，manifest.complete=false；末帧仍保存FAULT和真实停稳。随后同记录器继续接受新运动，正常档案完整，无需绕过记录门。

`watchdog-car-constant-slow-1/`的0.1m/s、3m直线及`watchdog-ped-constant-slow-1/`的0.05m/s、1.5m直线均FINISHED且连续停稳，无无进展误报；两个档案分别612/570帧、帧连续且complete=true。按权威motion_id档案而非配置过程样本计算：车辆RUNNING峰值0.177134m/s、速度误差P95=0.068824m/s；行人峰值0.050006m/s、P95=0.000006m/s，见各目录`running-speed-analysis.json`。原探针summary的max还包含配置阶段落稳样本，不能冒充本次RUNNING速度峰值。车辆低速仍有波动，本轮不据此冻结精度阈值或宣布速度精度通过。

`physical-mixed-watchdogs-1/`在新故障门下重跑2车+2行人：独立stop不停止其他三者，resume产生新motion_id，全部最终到点停稳；运行中物理配置拒绝、目标设置/保存成功，v5公开恢复epoch1→2，新actor_id/初始配置/IDLE/停稳通过。五段运动档案全部连续且complete=true（`recording-audit.json`），没有通过录入缺帧补偿功能。

### 2026-10-16 既有动态实体失败回滚反例与修复

`physical-unsupported-existing-1/`使用公开configure把已停稳测试车移到路网支撑外，未直接驱动物理对象。结果FAILED，操作一直RUNNING后探针超时；只读CARLA证据在`unsupported-existing-observation-1/`。源码与消息表明：候选编辑阶段被旧实体支撑监控直接全场fault；8秒后恢复原位置但未清除下落动量，车发生翻转/漂移，随后15秒健康守卫停止数据面，未产生配置终态。其他三对象制动，失败证据不覆盖。

修复仅针对已授权的停稳编辑事务：候选失支撑立即回滚；配置移动/恢复各一次清线角动量，沿用已有自车初始位姿放置的CARLA API，不用于RUNNING运动；当前编辑的确切actor且settle/restore阶段由事务检查支撑，旧progress不消费未提交候选位姿，真实位置照发但stopped=false。其他对象、正常RUNNING对象、自车及碰撞保护保持。恢复验证完整3D姿态和20个连续新鲜物理帧；重复/跳帧清稳定计数，恢复再次失支撑、实体丢失或RPC失败明确UNKNOWN并保持全场fault。候选与恢复均检查当前snapshot实体存在，不能凭缓存位姿提交成功。

源码恢复点`preflight/before-edit-rollback-motion_runtime.py`，相关测试备份同前缀。537项回归与独立review通过（`adapter-regression-21.log`），构建`edit-rollback-build-2.log`；物理反例复验仍待本轮新会话，不能仅凭单测把失败项关闭。新增接口身份提案与动态参数/速度误差范围仍待讨论，ET6保持OPEN。


回滚物理复验：正常会话`log/startup-20261016-131637/`公开恢复场景通过。`physical-unsupported-existing-2/`已返回明确MOTION_VERIFY_FAILED，四对象XY位置及身份/配置保持，但探针在操作终态后的第一新帧检查时，被编辑实体的公开stopped仍为false（实际速度约0.000083m/s）；此轮保留FAILED，不改写。公开停稳状态会在退出编辑后重新积累连续真值，故测试补等待最多3秒获得真实stopped再按原厘米级位置/身份/配置门核对，不放宽任何位置/速度门、不制造状态。`physical-unsupported-existing-3/`同一产品版本重跑通过，原实体/配置/位置和其他三对象保持、停稳确认、场景未fault。只读`unsupported-existing-observation-2/`观察开始于恢复落稳阶段，不能声称捕获完整跌落；末尾真实Z约0.00168m、roll/pitch为0、yaw与初始一致，源数据及分实体摘要保留。145原生源hash再次保持，`preflight/native-source-check-4.json`。

### 2026-10-16 用户确认继续改善独立车低速精度

用户明确选择继续改善独立动态车低速控制，再确定精度验收门；不能把现有波动直接视作已接受。原生算法及自车控制参数不改。`low-speed-axis-car-1/`与只读`low-speed-axis-observation-1/`完整匹配589个RUNNING物理帧：纵向速度峰值0.174362m/s、绝对误差P95=0.074362m/s；垂向速度绝对值仅约3.5e-5m/s，排除曾考虑的垂向振动解释。稳态速度约0.05/0.15m/s逐帧交替，与约0.036/0.089油门交替一致。位置差分平均接近0.1m/s并不能消除瞬时真实波动，不能通过平滑报告来通过精度验收。

首轮单变量调整只在独立对象实例化Tracker时将speed_kp从0.55降到0.25；积分增益、积分限幅、物理时间步、目标速度、CARLA物理与原生/自车默认参数均保持。原配置恢复点`preflight/before-low-speed-kp-motion_runtime.py`。后续按同配置0.1m/s真实运行复测，并核对慢加速及0.5/1.0m/s场景，尚未宣布改善成功或冻结误差门。


低增益首轮`low-speed-axis-car-2/`未改善：独立三轴采样只匹配575/589帧、缺起步14帧，axis-analysis中full指标实际只覆盖匹配子集，已在trial-conclusion.json明确PARTIAL范围；匹配纵向峰值0.255730m/s且逐帧交替仍在，判FAILED_TO_IMPROVE，已恢复kp=.55。不得把该轮完整路线完成视作精度通过。对应代码保存在`preflight/after-low-speed-kp-trial-motion_runtime.py`。

后续试验改为只对独立车纵向PI反馈做两帧平均，以抑制已观察到的交替响应；真实状态/记录/停稳/支撑不平均，转向预瞄仍读取原始State.speed。当前或前一帧为负时直接用当前raw，raw非有限或<-0.1立即故障，start及配置重建清历史。共享Tracker.step新增可选内部speed_feedback，默认None保持自车行为，只有独立车显式传入。首次单测发现-0.04倒退被上帧正速度平均掩盖，失败`adapter-regression-23.log`保留；修正后含转向不受影响反例的539项通过（`adapter-regression-25.log`）。构建`low-speed-feedback-build-2.log`。物理试验尚待完成，终点与正负加速度必须重新核对；不通过平滑验收输出改变真实能力。首次重启被旧节点可见守卫拒绝，`low-speed-feedback-launch-1.log`保留。


两帧反馈实测`low-speed-axis-car-3/`完整匹配590/590运行帧，纵向峰值0.215627m/s、误差P95=0.073996m/s，逐帧交替未消失；trial-conclusion.json记FAILED_TO_IMPROVE。已撤回反馈历史、共享Tracker可选参数及对应试验测试，恢复537项已验证的非试验版本；`adapter-regression-26.log`通过。运行会话尚需正常重启加载撤回后的源码。实验源存`after-low-speed-feedback-trial-motion_runtime.py`，原始记录不改写。

### 待确认：物理子步精度的隔离对比试验

目前源码runtime_node.py使用主帧0.05秒、substepping=true、最大物理子步0.01秒、max_substeps=10。两次控制层单变量试验未改善真实瞬时波动，尚不能断言物理积分是根因。建议只做一个可撤回诊断版本：把最大物理子步0.01改为0.005秒，max_substeps仍10，主帧/ROS/控制周期仍0.05秒。保持原生源码、车模型及质量/轮胎/动力参数、控制器、目标速度和验收输入不变；不强制赋速度、不使用运动瞬移，不把实验版结果倒算到旧版本。

修改范围只为runtime_node.py中一项物理世界设置，经正常构建/启动加载，由现有runtime唯一应用。预期物理积分次数约增加、CPU负载可能上升，效果未知；不能未经确认改正式默认。先同样0.1m/s、3m场景两次，完整独立CARLA帧对齐实际速度/控制/位姿和帧间隔，检查P95/峰值、终点停稳及记录连续性。若无改善立即停止该路线；若有改善再补0.5/1m/s、正负加速度及2+2负载，之后恢复0.01正式默认，再根据证据讨论是否长期采用。开始前保存源码/配置hash；试验后按正常入口恢复并回读真实world设置。

依据：CARLA 0.9.16官方同步/子步文档要求fixed_delta_seconds <= max_substep_delta_time * max_substeps，并说明物理子步影响积分精度：https://carla.readthedocs.io/en/0.9.16/adv_synchrony_timestep/ 。这里0.05 <= 0.005*10满足关系。另已查本机原生Ackermann API及0.9.16源码，其RunControlFullStop对目标和实际速度均小于0.1m/s时满刹车，不能直接替代本轮低速/慢起步控制，也未引入该控制器：https://github.com/carla-simulator/carla/blob/0.9.16/Unreal/CarlaUE4/Plugins/Carla/Source/Carla/Vehicle/AckermannController.cpp 。

此提案改变全场物理积分设置，超出前述独立车PI调试，因此按AGENTS第1/5节及项目时序边界先请用户确认后试验；目前尚未应用。操作回执身份接口补充提案仍独立待确认。


用户已明确确认上述物理子步隔离对比（试后恢复默认）及ControlMotion/OperationStatus最小权威身份字段补充。先完成独立物理对比与恢复，再实施身份接口/界面，分开冻结版本和验证记录；不再列为待批准。低速精度阈值及子步长期采用仍未确认。


### 2026-10-16 已批准物理子步对比完成并恢复默认

A会话`startup-20261016-133617`与B会话`startup-20261016-134217`仅最大子步0.01→0.005变化，主帧0.05/max_substeps10、模型/控制器/原生保持。`physics-A-car-1`及`physics-A-car-3`完整RUNNING纵向误差P95分别0.114740/0.085930m/s；`physics-B-car-1/2`为0.036548/0.035799m/s，匹配帧598/589/655/667全部覆盖且档案连续完整。对应本次RUNNING峰值为0.236005/0.215731/0.147662/0.154209m/s；仍有起步倒退、超调，不能称严格限速或低速精度已验收。A-car-2观察缺尾30帧，保持INCOMPLETE，不用于完整对比；原探针summary.max可能包含旧motion_id配置阶段样本，正式比较使用axis-analysis。独立review复算帧集合及速度模长一致。

B边界`physics-B-car-half/one/accel/decel`完整匹配245/172/491/200帧，0.5m/s、1m/s匀速及v0=0/a=.02/vmax=.5慢加速均FINISHED真实停稳，终点距离0.284/0.258/0.290m；负加速度-.05在参考归零后STOPPED、距终点5.565m，符合中途减速停下语义。完整RUNNING纵向误差P95为0.132987/0.814018/0.037824/0.252783m/s，高目标阶跃起步误差如实计入，不以5秒后稳态替代。四份档案均完整连续。B的`physics-B-mixed`完成2车+2行人、单车停止/新motion_id续跑、到点、v5保存恢复；五段档案连续完整。

A/B进程负载85秒窗口均值110.45%/110.21%（100%=一逻辑核）接近，但A窗口不含替补A3、B仅含B2的523/667运行帧，不能作为四轮配对性能或无代价结论。B混合70秒进程均值130.68%、峰242.76%，包含配置/恢复，不代表整机或长稳预算。精确数据及限制见`physics-comparison-review.json`、各axis-analysis与load摘要。

已按用户要求恢复：源码与试前备份SHA256完全一致，重建并正常启动`log/startup-20261016-135205`，真实world回读主帧0.05、最大子步0.01、max_substeps10、同步模式；证据`physics-default-restored.json`。实验版没有保留为默认。建议基于已观察改善采用0.005作为后续验证版本，但这是全场积分默认变更，仍须用户决定；精度阈值独立讨论，不因采用子步就判精度通过。ET6保持OPEN。

用户随后明确批准采用0.005秒作为后续ET6验证版本；主帧0.05不变、精度门另定。先前试后恢复已完成并留证，现在按新批准重新采用。身份接口修改前备份为preflight/before-identity-fields-*，不覆盖已有工作。


### 2026-10-16 权威操作身份与快速启停修复验证

已实施批准的ControlMotion.Response.actor_id与OperationStatus.object_id/actor_id/motion_id；runtime给出真实实体与当前/新运动编号，SceneManager透传成功终态，不根据延迟latest猜测。缺权威身份的成功结果转UNKNOWN并保留故障门。reset提交分别检查actor_id/motion_id/actual_pose字段，避免ControlMotion新增actor_id后误访问配置服务独有actual_pose；reset返回当前actor和空运动编号。

UI以成功回执身份换绑stop，不再冻结点击时的旧motion_id；仍要求同epoch、对象/actor/motion、新物理帧、新源时间及运行端连续停稳真值。start成功晚于同一运动STOPPING/STOPPED/FINISHED时可解除对应pending；普通unknown不因独立stop而清除。独立review未发现产品阻断，并纠正GUI夹具初态为真实可达的IDLE/停稳，FINISHED后二次start只验证请求发出并明确拒绝，不模拟无需reset重启能力。

三包统一构建成功`identity-build-1.log`；夹具修订重建`identity-build-2.log`；适配器547项通过`adapter-regression-27.log`，操作终态缓存4项通过`identity-operation-cache-tests.log`。隔离ROS域GUI六组通过：`gui-identity-race-1`、`gui-identity-motion-late-finished-1`、`gui-identity-motion-stop-pending-1`、`gui-identity-motion-stop-stale-1`、`gui-identity-route-unknown-response-1`与`...terminal-1`。覆盖快速start-stop、旧motion、错误actor/对象/源epoch、迟到start终态、旧物理帧、新封套重放、未知结果仍允许独立停止但不解除普通pending。仅为GUI协议测试，不代替物理或人工视觉验收。

真实会话`log/startup-20261016-135834`，`physical-identity-1`通过公开configure、IDLE stop、start后不等待新MotionState即stop、真实STOPPED连续停稳、reset；新motion_id在start/stop成功终态一致，actor_id27保持，reset成功为空motion_id/IDLE。22帧运动档案连续完整。`identity-runtime-settings.json`回读用户新批准的0.005物理子步及0.05主帧。场景格式仍v5、历史文件未改。ET6保持OPEN，参数/精度门、物理负向、旧场景联机和最终视觉验收继续。


### 2026-10-16 碰撞与运动失支撑物理反例

`physical-ped-collision-1`通过公开路线使0.8m/s行人接触静止自车：CARLA frame14148出现真实walker碰撞，14149行人进入SCENE_FAULT且目标速度0，14170获得真实连续停稳；180帧档案连续完整。额外碰撞接触事件原样保留，不称无碰撞或原算法避让通过，具体帧与范围见collision-audit.json。

独立会话`startup-20261016-140232`，`physical-moving-support-1`行人按公开自由折线离开实际支撑面，frame13157实测Z=-0.36459m、竖直速度-4.90m/s，明确MOTION_SUPPORT_FAILED，下一控制帧13158指令速度归零。之后仍受重力下落，公开stopped始终false；完整观察最低Z及真实速度见support-audit.json和moving-support-observation-1原始采样。未强制赋零实际速度或瞬移恢复，正常停止测试会话；档案complete=false，不能归为完成停稳。首次审计误要求在揭示失支撑的同一物理快照中旧控制已经为0，断言失败留audit-first-attempt.json；核对before_tick→world.tick→after_tick因果顺序后报告实测下一帧反应，不据此新增或放宽批准的数值延迟门。

用户另确认本轮独立车/人最高验收速度均1m/s，自车原算法速度不受此范围约束；后续补行人1m/s与速度精度/加速度门，尚未冻结精度阈值。原生145文件hash保持见native-source-check-5.json。


旧场景联机前置失败保留：live-legacy-v4-1在初始落稳前被VEHICLE_NOT_STOPPED拒绝；v4-2探针误用SceneManager未填充的SimStatus.carla_frame作为连续停稳门，未发送恢复便超时，标INVALID_PROBE_PRECONDITION；改为20Hz真实odom的连续速度/时间/墙钟证明。v4-3已进入正式restore，但因当前bundle与旧文件不一致正确SCENE_WORLD_MISMATCH，未改变活动地图。完整离线校验v2/v3/v4含地图hash通过；后续须精确选择保存时bundle再验收，不能以改旧文件的map字段绕过。

会话startup-20261016-140701正常stop后CARLA PID259955继续占用2000–2002，旧地图选择守卫拒绝，活动指针尚未变化。保留为ET5-P01停机残留再现；辅助清理不算正常停止通过，不修改生产启停代码。恢复操作与精确身份记录在preflight/legacy-stop-residual-recovery.json。


### 2026-10-16 旧场景联机兼容验证

通过停止状态下既有地图选择函数，正常启动保存时精确地图，再调用公开LoadScene：`live-legacy-v4-5`恢复原历史v4且逐个核对18静态对象的真实actor、applied、模型、位置、形状和比例；`live-legacy-v3-1`、`live-legacy-v2-1`恢复原历史空场景。各源文件SHA与先前离线记录一致，未改写。`live-legacy-v1-fixture-1`是明确标记的新v1夹具（由v2元数据构造，删除v2 requested pose，使用实际b_4路段中点和v1必填ID）；没有历史v1文件，不能把夹具描述为历史实物。汇总`live-legacy-compatibility.json`。

v4-4在启动早期map_ready=false被完整就绪门正确拒绝；探针随后补齐生产已有全部ready位再提交，未放宽生产门或补被验收能力。v4-1～4的拒绝/测试错误均保留。PID259955残留经精确重复SIGTERM退出、端口确认释放；未使用SIGKILL，不视为ET5-P01修复。兼容后已通过既有选择函数恢复bb4ef84e辅助地图并正常启动空场景，真实回读随后记录。原活动指针内容备份与各临时选择在legacy-select-*、legacy-restore-daily-map，不改原始地图文件。


### 2026-10-16 碰撞事件归档缺口与修复候选

独立审查发现 physical-ped-collision-1 的180条档案均为状态、无collision事件；碰撞事实仅在runtime自车传感器日志。前述“档案连续完整”仅对状态帧成立，不能扩大为碰撞事件记录完整；原始manifest complete=true与审计均保留，缺口作为FAILED_EVENT_ASSOCIATION登记，不用后续成功覆盖。失支撑档案有647条状态但manifest未最终化，complete=false仅证明未伪报完整，不代表正常完成故障归档。旧场景兼容尚未独立核验恢复后自车完整位姿/目标；不扩大有限readback结论。日常bb4辅助地图空基线恢复见legacy-daily-baseline-restored.json。

修复候选把所有传感器真实报告交给runtime同一入口，立即锁存非忽略碰撞故障，记录失败不得阻断保护。回调复制source/other真实身份、frame/timestamp/impulse，tick所有者按真实MotionState压缩帧区间关联双方的epoch/object/actor/motion，保留旧区间处理续跑、reset、删除、epoch变化后的迟到事件；缺帧不猜身份，原始报告与unknown显式保留。双传感器报告各自保存source，不能按条数视为独立碰撞次数。

记录器对先于STARTING状态到达的事件先保存motions/unmatched-events.jsonl，再用最多256条待匹配缓存重放到对应档案；空身份仅保存原始报告，缓存溢出或写失败明确失败，不伪造完整。已关闭档案收到迟到事件仍保存late-events并撤销complete。源码备份preflight/before-collision-association-*。测试命令首次覆盖PYTHONPATH导致导入失败，adapter-regression-28.log保留为测试环境错误；修正环境后29/30/31逐步553/558/562项通过，最终构建collision-association-build-2.log。物理复验待完成，不宣称修复验收通过。

1m/s范围补测 envelope-car-one-long/accel/decel、envelope-ped-one 及 final-mixed-one 已运行。车辆1m/s直线30m完整619帧，纵向全程误差P95=0.164661m/s，起步5秒后的诊断P95=0.000938m/s；两者范围不同。行人1m/s全RUNNING169帧速度误差P95=0.261715m/s，含起步与末端制动，不能只用峰值1.000008m/s宣布精度通过。已向用户提出起步/巡航分别验收的候选门及±0.1加速度有限案例方案，仍待确认，不追认已有结果为新门通过。


物理复验 physical-ped-collision-2 / startup-20261016-143632 完成：自车传感器source_actor25对行人27的22条真实报告，5条进入frames事件、17条进入late-events，按frame/source/other/impulse多重集与原始runtime报告完全一致，无缺失/额外。180连续状态帧；首碰撞12461、FAULT12462、首次连续停稳12483。迟到接触继续保留，manifest complete=false且writer_error明确ordering incomplete；这是关联通路与诚实不完整标记的有限通过，不是完整档案或原生避障通过。证据collision-association-audit.json。正常停止该故障会话并确认节点/端口释放，后续以相同版本进行无故障混合与自车路径回归。


### 2026-10-16 批准精度门后的重新验证与最终回归

用户确认候选起步/巡航门及有限加速度范围，冻结approved-speed-gates-plan.json，最终物理会话startup-20261016-144125。六个匀速代表点和四个±0.1m/s²案例通过；独立CARLA观察与全部RUNNING帧精确actor/frame匹配。V1审计P95为向下取整且缺少身份/配置/有限值核对，保留原报告并标SUPERSEDED_AUDIT_METHOD；V2改最近秩ceil(.95N)、绑定冻结案例/请求/manifest/全部state身份配置、拒绝重复或非有限样本。独立review重算六例指标一致；额外对四个未预筛nominal ramp各199帧逐一确认参考规律全匹配。V2本身的ramp先筛选限制已明确，独立无筛选证据补足本次四例，不能泛化为任意输入验证器。结果approved-speed-suite-results-v2.json与independent-speed-v2-review.json。

位置差分诊断也保留：0.1m/s车巡航瞬时CARLA速度均值约0.0996，逐帧位置差分约0.0773，位置差分绝对误差P95约0.02584；0.5m/s车约0.5009/0.5202。六例位移诊断均未超过同数值误差范围，但绝对误差验收不代表固定百分比精度或时距完全一致；不平滑实际输出补通过。详见approved-speed-position-diagnostic.json。

碰撞late文件写失败完整性异常已修复：在尝试late写入前先撤销finalized manifest complete，失败保留writer_error；确定性反例及最终563项回归通过adapter-regression-32.log，独立review无新增阻断。最终构建collision-association-build-3.log；界面增加有限已验证范围提示及代表点tooltip，输入范围保持，构建verified-range-hint-build.log。

final-mixed-two在最终适配器版本完成2车+2行人各1m/s、独立停止/新motion续跑、v5保存恢复；5段档案34/274/278/280/274状态帧连续、终态真实停稳且完整。final-ego-cancel取消时30点、停稳前36点，四个动态对象持续RUNNING，三色同stamp清空。final-ego-long-history保留完整350→356点与全部前缀，同stamp清空；原生逐点速度对照结果见native-speed-audit.json，未匹配样本如实单列。145个原生文件hash仍相同native-source-check-6.json。

真实GUI仍待最终操作/用户视觉确认。首次当前RViz截图视角在(-35,-335)不含道路；助手视图编辑未产生可确认变化，不能称截图可见性通过。正常重启加载范围提示后再检查；未保存测试视角或覆写用户布局。ET6仍OPEN。


### 收尾R01缺口：独立操作记录

独立review发现无自车task时TaskRecorder._on_operation早退，生产档案缺少独立启动/停止回执；此前探针operations.jsonl只证明测试动作，不替代日常产品R01。缺口保留FAILED_OPERATION_JOURNAL，旧物理档案不补写伪造成原版本已有能力。

修复复用既有MotionRecorder，在会话motions/operations.jsonl追加完整OperationStatus；每段运动manifest链接这一唯一日志及epoch/object/actor/motion身份字段。动态APPLYING和成功文本明确操作命令；无motion、拒绝和复位到空ID按真实operation/object保存，不推断身份。日志写失败锁存失败ACK阻止或停止运动；对应已完成档案尽力保存失败事实并撤销complete。未新增进程/控制权/消息字段/场景格式，备份preflight/before-operation-evidence-*。首次新增测试类名和参数化预期写错，adapter-regression-33.log保留；修正测试后34为566项通过。物理启停复验仍待完成。

最终自车长轨迹独立核对356点全部同stamp对应真实odom XY；原生速度1339个匹配tracking样本目标完全一致、51个未匹配单列，不外推全量逐点证明。正常停机再次残留CARLA精确PID305743，补SIGTERM退出，final-stop-residual-recovery.json保留ET5-P01而非修复通过。随后新RViz视角通过实际属性栏调整到路段成功，旧截图失败原因是值栏坐标改变；仅改查看视角、不保存布局。
