# ET7 模块审计与实施方案

## 2026-11-02 当前已实施的启动归属协议与兼容边界

本节为检查点63当前交付说明；后文第5节“草案/均未实施”和第6节“候选预算”保留提出时历史状态，不能覆盖本节、[当前故障健康目录](Extra-Task-7故障与健康目录.md)和[已批准预算及修订](Extra-Task-7最终诊断与长稳预算建议.md)。实现依据为以下真实消息/源码；45/46/47联机、62功能回归及63接线测试支持有限已证范围，63用户现场视觉已确认；当前scene phase修复及writer观测不改变本节身份协议，新安装态动态180秒已双独立审查有限通过；旧writer停滞原因仍未决；当前改变版本固定长稳与完整收尾审计已通过，阶段仅待接受已知中断限制。当前边界见[最终矩阵review](../../runs/extra-task-7/20261102/acceptance-63/final-matrix-review.json)。

### 消息与身份字段

| 实际接口 | 当前字段与用途 |
| --- | --- |
| [ModuleLaunchIdentity](../../ws/src/messages/carla_sim_msgs/msg/ModuleLaunchIdentity.msg) | `schema_version=1`、`session_id`、`authority_instance`、`operation_id`、`phase`、`scene_epoch`、`module_id`、`launch_id`；真实进程`process_id/process_start_ticks/host_boot_id/executable`；绑定的`publisher_gid/source_instance_id`；`state/reason`。单条记录没有清单序号/发布时间，这两个字段在Array。 |
| [ModuleLaunchIdentityArray](../../ws/src/messages/carla_sim_msgs/msg/ModuleLaunchIdentityArray.msg) | 协调器会话/实例、真实协调器PID/start_ticks/boot_id、`declaration_sequence/published_monotonic_ns`、完整`identities`。唯一既有supervisor发布`/sim/module_launch_identities`，reliable+transient_local；晚订阅仍须核验新鲜声明。 |
| [ModuleHealth](../../ws/src/messages/carla_sim_msgs/msg/ModuleHealth.msg) | 引用上述会话/authority/operation/launch/epoch/真实进程/源实例；`process_module`是宿主，`module_id`是逻辑源。含快照序号/单调时间、输入/工作开始与完成/输出序号、阶段、`health/request_result`、task/motion/actor、阈值版本/能力/限制/证据以及`DiagnosticIssue[] issues`。码/原因/动作/恢复在issues中，不是单个顶层code。`related_publisher_gid`只承载GP进程内取得的原故障发布者GID。 |
| [DiagnosticIssue](../../ws/src/messages/carla_sim_msgs/msg/DiagnosticIssue.msg) | 每事件的event_id、namespace/code/reason/severity、scope及真实task/motion/actor、cause_event_id、active、检测单调时间、原安全动作/恢复条件、证据键值。无法证明因果时cause_event_id可空，不按先后顺序虚构首因；UI已读不清原锁。 |

### 实际启动、失效、回滚与晚开

既有[DiagnosticAuthority](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_authority.py)与[LaunchRegistry](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_identity.py)由原`map_switch_supervisor`持有。`prepare_start`创建绑定计划与本次事件管道，现有supervisor仍持有实际Popen及停止入口；受管launch通过原启动/退出回调上报实际PID，核对`/proc`启动tick、boot_id、可执行文件与预期模块后，才允许对应诊断源登记真实DDS GID。进程存在或自报epoch/PID不够。诊断管道失败保持无法核验，不新增守护/控制进程，也不为诊断自动重试业务。

`session_id`区分整套仿真，`authority_instance`区分协调器实例，`operation_id/phase`说明启动所属操作和START/ROLLBACK阶段，`launch_id`区分实际模块启动。同epoch回滚也分配新启动身份，旧源/退休身份的迟到消息不进入当前状态；实际PID复用还由boot_id/start_ticks拒绝。相同epoch不是跨会话信任依据。校验失败且原模块没停、同图noop、普通选点/任务/取消不人为制造新启动身份。旧业务请求的实际隔离证据限47的ApplyRoadConfiguration，不外推任意历史请求字节。

RViz从本次真实启动生成的`authority-launch.json`核验协调器信任锚，再核对唯一权威GID、当前全量声明与新鲜源。晚打开/重开、缺声明、声明过期、多个来源冲突、旧session/launch、序号回退均保持未核验/UNKNOWN并说明原因；恢复须重新取得匹配且新鲜的当前证据，不能只信transient_local最后一条历史。实际进程退出退休、旧原GID与跨session原载荷拒绝、真实Panel冲突/晚开、失败回滚及显式重试已有[45](../../runs/extra-task-7/20261029/readiness-45/README.md)、[46](../../runs/extra-task-7/20261029/panel-identity-46/README.md)、[47](../../runs/extra-task-7/20261029/rollback-retry-47/README.md)有限证据。

### 录包准备是另一条内部协议

[s7_infrastructure.launch.py](../../ws/src/carla_sim_adapter/launch/s7_infrastructure.launch.py)为本次数据平面生成32位UUID hex `recording_generation`，同一值传给scene与recorder，服务地址为`/sim/internal/recording_<generation>`。它与诊断LaunchRegistry管道内部generation不同，不能混作同一个计数器或持久身份。

[PrepareTaskRecording](../../ws/src/messages/carla_sim_msgs/srv/PrepareTaskRecording.srv)请求含PREPARE/ABORT、generation、sequence、deadline_monotonic_ns、operation_id和原TaskContext；响应含ready/error及generation/sequence/epoch/task_id回显。[recording_preparation.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/recording_preparation.py)固定10秒准备预算并核对回显；scene在就绪后再次核依赖/取消/截止条件，才沿原入口派发任务和许可，过期/错身份/晚回复不授予执行。recorder只判断声明话题订阅/type/QoS与自身录包准备，不拥有车辆控制。订阅图就绪不等于消息持久化证明，首消息与原bag核验另有60/62证据。

公开[StartTask](../../ws/src/messages/carla_sim_msgs/srv/StartTask.srv)仍以scene_epoch请求、返回accepted/operation_id/error_code/message/task_id；[CancelTask](../../ws/src/messages/carla_sim_msgs/srv/CancelTask.srv)仍以scene_epoch/task_id请求并返回原响应字段。内部generation不扩展公开业务字段，不恢复已撤回的GP精确task/request关联，不加入自动重试或第二控制所有者。准备失败记录为真实失败，不能跳过录包执行。[60实现/首包证据](../../runs/extra-task-7/20261029/recorder-readiness-60/README.md)、62准备26项测试与63诊断接线结果明确其层级。

### 构建、旧客户端与安全边界

新诊断消息及内部准备服务需要当前`carla_sim_msgs`与生产源/消费者一致构建；不能把旧安装二进制与新消息/原生诊断库任意混装。62已做28包完整构建及安装指纹留证；跨版本ABI或任意旧客户端互操作不在已验证范围。公开Start/Cancel字段不变只表示服务格式保留，不意味着旧scene/recorder可以绕过新准备流程，也不代表旧源自动满足身份核验。

旧源无当前协议/真实启动绑定时保持UNKNOWN或拒绝；旧版Panel本身没有新验证能力，不能把其显示当作当前ET7已核验。当前source/consumer版本与原生库要一并恢复；换机/新checkout按[环境恢复说明](../04_使用与维护/Git克隆与环境恢复说明.md)重新构建，不复用其他worktree含绝对路径产物。

此协议防正常部署中的迟到、旧实例、重启、并发和来源混淆，不声称对抗已能读进程环境/注入DDS的恶意本机攻击者。健康恢复、启动核验和GP成功均不清原后端锁；显式恢复与已知退出问题范围见[一键使用与恢复](../04_使用与维护/一键启动与停止使用说明.md)。本节是协议交付说明，不把独立身份测试扩大为全ET7验收。

修改前副本：`runs/extra-task-7/20261102/acceptance-63/before/protocol-before-current-description-20261102.md`；保留原有修改和历史全文，只按差异恢复，随63证据至验收/回退/争议结束，2026-11-30复查。

---

日期：2026-10-19（Asia/Shanghai）。状态：`DESIGN_DIRECTION_APPROVED_IMPLEMENTING`。
本轮目标：确认 ET6 状态，推进 ET7 至可验收。已完成前置核验和现有适配器回归；本文件是实施提案，不代表接口/预算已批准或 ET7 已通过。

## 1 当前基线与可恢复性

- 唯一工程根为 `/home/leador/planning_sim`，Git HEAD `b56cee8`（ET6完成），启动检查时工作区干净。继续复用 `ws/src`、`docs`、`log`、`runs`，不迁移源码。
- ET6 状态为 `CLOSED_SIMULATION_PLATFORM_FINITE_SCOPE`。用户确认、独立审查和 13 组需求索引一致；索引引用的 45 个证据文件全部存在。范围含车/人代表速度至 1m/s、有限路线与混合生命周期；不是原生避停/道路限速全部通过。
- 本轮重新运行已有适配器测试：**566 passed，2.91秒**，无跳过。仅证明当前离线回归，不代替安装态、ROS通信或物理验收。
- 历史会话 `log/startup-20261016-150220` 的 launcher/ROS/CARLA PID 在宿主核验均已退出；状态文件仍存在。未启动、停止或清理任何会话。不能继续描述为“当前留运行”。
- 795 个 Git 跟踪的 `ws/src` 文件均可读取；源码、工具、控制面无 symlink。首次 hash 清单因 Git 对中文路径转义漏收7项，已保留并标记 `SUPERSEDED_INCOMPLETE`，采用完整的 `source-before-v2.json`。
- ROS Humble、项目 Python 3.10.12、pytest 6.2.5、CARLA Python 包可用；沙箱内 ROS 读取被拒，正常提权只读核验成功，未修改权限/系统。可用磁盘约815GiB、内存116GiB；RTX A4000 16376MiB。此采样不构成资源验收阈值。
- 恢复基线为上述 Git 提交；用户地图、活动指针、RViz布局、历史证据、原始源码快照和发行包均受保护。构建仍用工作区 colcon；运行仍用根目录一键入口。网络及异机备份未重验，无新增依赖计划。

证据入口：[本轮 Preflight](../../runs/extra-task-7/20261019/preflight/preflight.json)、[ET6证据核验](../../runs/extra-task-7/20261019/preflight/et6-evidence-check.json)、[本轮回归](../../runs/extra-task-7/20261019/preflight/adapter-baseline.log)、[ET6最终报告](../../runs/extra-task-6/20261016/platform-final-acceptance.json)。

## 2 必须明确的范围冲突

[ET7需求](Extra-Task-7完整模块诊断与综合验收需求与验收标准.md) T7-01/03 要求原生到点、运动后障碍停车和绕障综合成立；ET5/ET6最终决定只关闭仿真平台有限范围，原生缺陷和 S8 因果链缺口留后续。这两者不能靠把旧失败标成“已知”便自动得到 ET7 全项通过。

推荐本轮交付目标为：**完整声明范围的模块诊断、权威启动归属、平台综合回归可验收；原生能力逐项实测并保留失败/缺口，另列算法验收，不冒报全项通过。** 这需要用户确认 ET7 验收边界；若坚持原文所有算法场景必须通过，需要另外共创原生算法修复范围，不能在外围补功能。

ET5-P01 停机崩溃/残留为平台问题，不能按原生缺陷豁免。先在隔离验证会话复现并归因；若需要更改根目录启停顺序/进程组回收，提交精确差异、恢复方案后再确认该生命周期变更。未解决的恢复/残留风险必须在 ET7 就绪结论中列为阻断，不无条件沿用 ET6例外。

## 3 真实模块与观测矩阵

下表为源码审计；“现有来源”不等于完整健康已实现。除GP既有结果外，当前UI明确显示未接入/未评估，符合现状。

| 模块与职责 | 现有来源/阶段 | 缺口与拟实施观测 | 负向及恢复证据 |
| --- | --- | --- | --- |
| runtime/时钟：唯一物理执行和tick | `runtime_node.py` `_tick`、AppliedControl、`/clock`、故障锁存 | 帧进展、tick开始/完成、CARLA异常、控制实际执行；独立发布心跳不能替代tick进展 | tick阻塞/退出、错误帧、重新启动后新身份；不增加tick |
| 真值：位姿、坐标与感知输入 | runtime 的 odom/TF、点云/栅格、坐标转换 | 有限数、合法四元数、frame、单位约定、同帧时间/序号和新鲜度；静止仍有新帧 | 非法值、回退、断流及新鲜窗口恢复；不改写输入 |
| 地图/协调器：提交、回滚与进程组 | `map_switch_supervisor.py` 启停、事务、`SimStatus`；map服务 | 真实子进程身份、事务阶段、进度、源地图hash与发布时间；ready布尔不足 | 校验前失败、启动失败、同epoch回滚、同图不重启、服务失联 |
| GP：规划请求结果与运行健康 | `planning_fault`码、GlobalPlannerFault、1Hz heartbeat、实际服务回调 | 保留现有GP码和成功清展示；增加回调开始/结束及健康，与调用结果分离 | 不可达仍是请求失败；处理卡住与心跳存活分别测试；不恢复已撤回的任务关联接口 |
| move_base：任务与规划编排 | Action、TaskContext、heartbeat、`/nav_error_code`、PlanningResult等待 | 工作阶段、服务调用进行中/结束、任务线程进展、输入验证；端点ready不证明工作线程健康 | LP等待500ms超时、依赖中断、任务线程阻塞、取消与恢复 |
| decider：嵌入move_base的库 | `move_base.cpp:2897` 调用 `SceneDeciderProcess`；发布DeciderOutput | 在真实调用前后记录计数/时间/异常；与move_base共享进程身份、独立逻辑模块行 | 未调用时IDLE，不报缺心跳；调用卡住/返回非法/宿主退出；不能虚构独立进程 |
| LP：路径与控制计算 | `local_path_planner.cpp` `onPlanningInput`/`onDeciderOutput`；PlanningResult分阶段、compute_sequence | 分开规划回调与控制进展、无路径提前返回、输入过期和原错误快照；topic持续发布不证明重新计算 | 空路径、非法输入、控制计算阻塞、旧快照重复、阶段等待与真实恢复 |
| tracker/控制门：执行原生速度/许可核对 | 20Hz `tracker_status`、LeaseGate、AppliedControl、runtime锁 | 拒绝原因/序号/许可年龄、odom/轨迹年龄、控制计算进展；正常无任务与安全锁分别显示 | 无许可合法空闲、过期/乱序/身份不符拒绝、后端锁不被健康恢复解除 |
| 场景/静态/动态：事务及各actor运动 | SceneManager、OperationStatus、MotionState、runtime物理帧、MotionRecorder | 按操作/actor/motion分别展示，应用/清理未知结果、5s无进展/10s未停稳等原门 | 晚回执、实体删除失败、记录失效、混合2车2人故障传播与恢复 |
| 记录器：结构化写盘与rosbag | TaskArchive/MotionArchive队列、writer_error、drop、写入进展、bag退出码 | 对任务和每motion分别报告，队列消费与磁盘提交进展、关档完整性；活线程不等于写盘成功 | 独立临时目录注入写失败/满队列/bag退出、迟到事件，不能清除历史不完整 |
| RViz连接：只读展示及用户命令入口 | Qt更新、DDS订阅GID/端点数、GP observer | 源新鲜度、声明核验、UI更新进度/最近接收时间、未知能力；不自证用户已看见 | 晚订阅/页面重开、断连、冲突来源；真实窗口视觉与时延另验 |

关键源码依据：`scene_manager_node.py:1803` 当前truth为1s接收年龄、map为2s、algorithms为Action端点ready；`map_switch_supervisor.py:648` 仅Popen整组launch，`_wait_ready` 当前仍依赖集体状态；`gp_fault_observer.hpp` 现有boot/epoch/GID/源序号校验没有协调器指定启动对应关系。

独立审查补充的必测反例：move_base心跳运行在专用线程（`move_base.cpp:482`），即使工作执行器阻塞仍可能发布；`planning_result_callback`（:596）对同话题结果直接置ready，LP控制阶段会复用最后的规划结果（`local_path_planner.cpp:8266`）。因此现有序号/等待布尔不能证明请求精确配对。本轮只记录调用/计算进展和该能力边界，不在诊断层修配对或暗改业务消息。LP heartbeat ERROR/WARNING还可能表示安全停车/hold_brake，不能直接转成模块损坏。

runtime的`/trouble/diagnose`为故障布尔兼容输出，常量定位/停车兼容话题不证明对应模块健康。场景加载/重置失败当前路径为停机并FAULT（`map_switch_supervisor.py:265–305`），不能把换图的回滚能力外推给所有恢复操作。

## 4 推荐实现与改动边界

方案A（推荐）：在原始生产模块的真实工作入口增加只读诊断埋点；复用协调器持有启动权威清单；RViz只投影；记录器保存源事件。Python适配器、C++节点包装/工作入口、消息包、launch及RViz参与。业务分支、速度/路径输出、业务服务、TaskContext和场景v5保持。decider在move_base调用边界观测，不新增decider节点。

方案B（不推荐用于完整ET7）：只订阅现有topic并做外部聚合。改动小，但无法可靠分辨内部工作卡住、旧输出重发或具体decider调用，也不能证明启动来源；只能提供有限观测，不满足H02/I02及完整诊断门。

方案A使部分原生源码文件hash改变，归因必须写“仅新增观测、业务语义保持”，不能沿用ET6的“145项原生文件hash不变”。审查需对比埋点前后业务输出、调用顺序、锁范围与异常行为。不能吞掉原异常、改变返回值或增加规划策略来凑通过。

## 5 权威启动绑定协议草案

建议在 `carla_sim_msgs` **新增**诊断专用消息，保持旧消息字段和业务服务不变。源包与消费包统一重建；旧版缺少新诊断时显示灰色，不推断为已核验。具体字段草案如下，均未实施：

- `ModuleLaunchIdentity`：schema_version、session_id、authority_instance、operation_id、phase（START/ROLLBACK）、scene_epoch、module_id、launch_id、process_id、process_start_ticks、host_boot_id、executable、publisher_gid、source_instance_id、declaration_sequence、published_monotonic_ns、state（PENDING/VERIFIED/RETIRED/CONFLICT）、reason。
- `ModuleLaunchIdentityArray`：权威实例/会话、递增清单序号、源发布单调时间和当前全量绑定列表。由协调器单一发布，reliable+transient_local；晚订阅获得全量清单，必须等新鲜更新，历史保留消息不能独自证明当前有效。
- `ModuleHealth`：上述身份引用、snapshot_sequence、工作阶段、health（UNKNOWN/OK/DEGRADED/FAULT）、request_result、code_namespace/code、原因、input_sequence、work_started/work_completed序号与时间、output_sequence、task_id/motion_id/actor_id（确实拥有才填）、关联事件/首因引用、证据键值、阈值版本、恢复条件、声明探测能力。

启动绑定流程：

1. 协调器为实际启动分配会话UUID、操作尝试和每进程launch_id；回滚和人工重试生成新launch_id，即使epoch相同。校验前失败、相同地图未重启、普通规划/取消不替换当前合法身份。
2. 现有launch中接入进程启动/退出事件，以专用继承管道回报实际子PID和模块映射给协调器；它只提供启动证据，权威状态仍由协调器维护，不新增守护进程。绑定到该launch子进程及`/proc`实际启动tick、boot_id、可执行文件、预期模块；拒绝任意进程注册。管道只将指定写端继承给受管launch，不继承给任意节点；带递增事件序号，乱序/缺事件/EOF标为证据失效。退出早于诊断注册时不再接纳该身份，PID复用不得沿用旧事件。
3. 为每个实际子进程注入唯一launch_id；诊断源携带PID、进程启动tick、源实例和launch_id。协调器核对实际启动事件和存活身份，并将收到消息的真实DDS GID固定到该绑定。GP保留原source_instance_id，由已绑定GP进程内的埋点从原publisher句柄取得真实GID，并与原故障消息接收元数据及ROS graph端点核对；不接受外部任意字符串注册。两个publisher对应同一实际进程的依据为已核验launch事件、进程身份与生产源内获取句柄的实现/测试，不将DDS graph本身当作PID证明。该机制不提供恶意本机进程认证。单凭自报epoch、PID或进程存在均不能通过。
4. 同一个逻辑模块出现多个活跃来源或身份字段突变，标冲突/灰灯、记录拒绝，不“取最新一条覆盖”。PID复用用boot_id+start_ticks隔离；旧会话和退休launch_id不能复活。受管进程意外退出撤销其绑定。
5. RViz自行管理连接观测，不被伪装成数据平面子进程。正常顶层`simulation.launch.py`从真实协调器启动事件写入本会话`authority-launch.json`，包含会话UUID、boot_id、协调器PID/start_ticks、预期可执行文件及唯一启动标识；启动参数给RViz传入该确切文件路径，页面晚开沿用当前会话入口解析同一记录。此文件只作启动信任锚，不持有模块状态，不替代协调器的当前清单。RViz先核验文件来源/会话路径及`/proc`进程身份，再将匹配的新鲜清单固定到唯一权威DDS GID。旧文件进程已退出、记录缺失、另一会话/唯一错误协调器都必须灰色拒绝，不能回退为相信任意清单。权威退出时顶层记录失效；整套重启使用新会话路径，保留旧记录作历史。
6. 本协议处理同机正常部署中的迟到、错误启动、重启、并发及来源混淆；不声称能抵御已能读取进程环境/注入DDS的恶意本机攻击者。若需要对抗式认证，另开安全设计。

启动事件丢失、管道失败、无法核验进程元数据、旧客户端无新协议都保持UNKNOWN并留原因。没有自动重试/自动解锁；健康恢复与控制授权完全独立。协调器不能等待诊断注册而阻塞它自己的ROS执行器。

并发健康不是“最后一条全局覆盖”：活动项按`module_id + launch_id + task_id/motion_id/actor_id + code + event_id`维护，源头提供明确产生/更新/恢复事件和活动快照。相同模块多actor/多故障并存；源状态序号递增，恢复事件只关闭对应项。首因引用仅在源码已知依赖传播处建立，无法证明因果时标未知，不按时间先后猜首因。历史归属保留，退休身份的迟到消息只入历史拒绝记录，不进入新活动集。协议落地时需用活动数组/全量快照表达这些语义，不能只靠单条`ModuleHealth`的一个code字段。

## 6 健康预算与码表首轮候选

所有新增值为**待批准的首轮候选**，先用代表负载标定，失败即记录，不自动扩大。既有安全/业务超时保持原值。使用本机steady clock度量存活/处理耗时，同时验证仿真时间与帧单调；暂停或无任务不误报“无输出故障”。

| 检查 | 现有依据 | 首轮建议与适用性 |
| --- | --- | --- |
| 新健康快照/身份清单 | Scene状态周期0.5s；tracker工作周期0.05s | 发布0.5s、评估0.1s；年龄>1.5s为延迟，>3s为失联/UNKNOWN；均是观测预算，不替代控制0.5s安全门 |
| 启动宽限 | 协调器switch_timeout=180s | 整体启动上限沿用180s；未注册模块始终显示等待，不因宽限显示绿 |
| 恢复稳定 | 尚无统一模块恢复门 | 身份匹配且全部必要有效证据连续2s，期间新快照至少4个；任何非法/缺失重新计时，后端安全锁保持 |
| runtime/真值 | 0.05s物理帧，控制门0.5s，truth ready接收年龄1s | 每帧记录进展；现有0.5/1s门分别展示，不能用3s快照门掩盖输入/执行已失效 |
| 地图 | 当前map ready 2s接收门 | 保持2s接收门，并核验hash/epoch/发布源；服务处理超时按已存在事务预算观测 |
| GP服务 | move_base服务等待2s、响应等待10s | 使用现有调用边界；10s未返回报处理超时，外层心跳仍活也必须识别；原GP显示2.5/5s保持其独立语义 |
| move_base与LP | `PlanningResult`等待500ms | 500ms超时按源头9码记录；工作起止埋点与输入/输出序号联合判断，不能将“合法无路径返回”伪报卡死 |
| decider工作调用 | 当前无独立耗时门 | 先记录调用耗时；候选软0.1s/硬0.5s，只在调用进行中适用。需标定后获准，未确认前UNKNOWN，不编造已可评估 |
| tracker/控制 | tracker fresh默认0.5s，Scene tracker接收1s | 原安全门、空闲/阶段等待原因保留；分开记录源健康与控制许可 |
| 动态对象 | ET6已确认5s无进展、0.5m偏线、10s停车失败 | 完整复用已确认适用条件与仿真时钟，不把这些门套到自车 |
| 记录器 | 队列8192，writer_error/drop，motion实际commit | 写失败/丢弃立即诊断；仅当队列非空且无提交进展才计候选软1s/硬3s；idle不要求持续写盘；bag退出立即记录 |
| UI | ET2原显示P95≤1s，ET4特定编辑时延不外推 | 新诊断显示建议P95≤1s；实际窗口验收，不以topic接收代替可见更新 |

码表只在已定位触发分支上建立：

| 目录组 | 原始来源/码 | 展示与恢复约束 |
| --- | --- | --- |
| GP | 现有`planning_fault::PlanErrorCode` | 不重编；成功清展示，不解除安全锁；无对应码未知异常灰色 |
| MB/LP | 原ErrorCode与PlanningResult，如4障碍停车、9等待超时、14栅格超时、100计算失败 | 保留数值及来源模块；4不是模块损坏；9必须区分依赖超时和本模块线程异常 |
| RUNTIME/TRUTH/CONTROL | 原runtime锁、AppliedControl.reason、输入校验、LeaseGate | 同一事件关联原帧/序号；拒绝、异常、安全动作分别显示 |
| MAP/SCENE/MOTION | OperationStatus.error_code、MotionState故障、物理事务异常 | 原错误码复用；一个actor失败不抹掉其他actor证据；恢复按原状态机 |
| RECORDER | writer_error、dropped_records、完整性、rosbag退出 | 活动失败与历史不完整区分；新档案成功不能洗掉旧失败 |
| IDENTITY/HEALTH/UI | 仅新绑定校验、源工作超时、通路检测的真实分支 | 每码必须有触发条件、来源/时间、严重度/影响域、既有安全动作或“仅观测”、锁存清除、恢复和测试；未实现分支不能先挂牌通过 |

完整逐码目录、边界值及需求映射在实现时填入证据，不把这张分组表称为“故障码已全部覆盖”。输入检查只报告真实内容，不过滤/补齐规划输入来改善原生表现。

## 7 验收计划与实施顺序

1. 设计批准后建立专用消息/身份与健康纯逻辑、码表；先测乱序、NaN、未来时间、重复序号、epoch重复、PID复用、冲突来源、退休来源、恢复窗口边界。
2. 生产源埋点、协调器绑定、RViz/记录器接入；保证源码/构建/安装态指纹可追溯；编译全工作区并执行实际注册的Python/C++测试，跳过/未注册单列。
3. 隔离ROS负向/恢复：每个纳入逻辑模块至少一组真实源故障及恢复；线程卡住且心跳仍发单独验证。危险故障使用测试进程/临时目录，注明证据层级；测试发布者不能代替生产源接入验收。
4. 正常入口真实CARLA/ROS消费者：同图不重启、两图往返、同epoch失败回滚、场景加载/重置、人工重试、晚订阅、整套重启epoch重置。检查clock/tick/actor控制唯一性；不触碰用户未保存场景。
5. T7-01～13逐项建立矩阵；组合关键场景各3次、2车+2人混合运行。原生失败保留实际因果链，不能把平台制动算算法成功。
6. 代表正式配置连续**30分钟**（建议值，需批准）：至少10分钟活动闭环，其余覆盖正常空闲与独立运动；资源1Hz采样，帧/控制按原频率留证。记录CPU/RAM/GPU/显存、温度/降频、帧P95/峰值、缺帧、日志增长与趋势；不把旧S8的58°C或某次RSS数值变成新阈值。
7. 长稳硬条件建议沿用无时间回退、无未解释安全fault/碰撞/记录丢失、无持续控制过期、无热降频、采样完整。新增帧延迟/资源增长数值门须由标定证据另列并确认；缺数据/未知传感器不能自动PASS。资源超限探测的数值门未固定前，相关能力保持待验证。
8. 独立review检查需求→真实源→实现→失败/恢复证据，现场确认灯色、详情与实际轨迹；更新恢复手册、启动说明、目录和最终指纹。完成这些后才可报告“可验收”；用户验收前不提前关闭。

## 8 用户决策点

建议一次确认以下方向，再进入实质编码：

1. 采用方案A：允许在原生模块的工作入口增加**只读观测埋点**，新增诊断专用消息和现有launch进程事件绑定；业务算法及业务接口保持。
2. ET7按“完整诊断与平台综合验收”推进，原生能力测试结果独立保留；未通过项明确移交后续算法验收，不写ET7所有原生能力通过。平台恢复缺陷仍不豁免。
3. 同意第6节候选作为首轮标定配置及第7节30分钟代表长稳方案；未有实测依据的最终数值门在标定报告中再确认，不允许助手自行放宽。

提出确认的依据是本项目既有 `AGENTS.md` 第1/5节、`PROJECT_CONTRACT.md` 第7/10节，以及ET7需求H03、I01、I03和2.3节明确规定接口与预算需设计门。当前“推进ET7”授权已用于审计、证据核对和基线验证；它未明确取消这些具体设计约束。


2026-10-19 审计续记：原始30项编号要求与12项交付门的当前缺口见[验收覆盖与待办](Extra-Task-7验收覆盖与待办.md)。新发现控制接收拒绝不必出现在实际控制输出中，源诊断需分别记录；尚无用户设计确认，有限平台范围提案未生效，原ET7全部要求保留。


2026-10-19 用户已回复“按推荐方案推进”，第8节三项方向已批准，进入实施；本文原“待确认”描述保留其提案时点。候选配置可用于标定，最终新增数值验收门仍需标定证据确认；当前不代表ET7功能完成。
