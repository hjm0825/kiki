# Extra Task 2 模块诊断来源审计与实施设计

日期：2026-10-10  
状态：用户已确认最小接口与四包范围；代码及部分验证已完成，完整 ET2 联机验收待执行。  
范围：[ET2 需求](Extra-Task-2模块状态首页与全局规划故障需求与验收标准.md)、[阶段基线 v1.3](Extra-Task-2至7阶段需求基线与决定记录.md)。  
证据：[来源审计](../runs/extra-task-2/20261010/design/source-audit.json)、[GP 源码码表](../runs/extra-task-2/20261010/design/gp-code-catalog.csv)。

## 当前范围与撤回方案

用户决定：move_base 暂不改；允许全局规划 GP 发布故障，RViz 接收；首页 GP 栏先只显示“GP 最新报了什么故障”。任务/请求归属暂不采用，其他分页、折叠和模块接入等级要求保留。

撤回此前给 GetRoutePath/GetTspPath 增加 DiagnosticContext、给 TaskContext 增加身份字段、move_base 每次发送生成请求 ID、协调器精确匹配 UUID/task 的方案。原设计和独立审查保存在修订前备份及 [原 review](../runs/extra-task-2/20261010/design/review.json)，其结论仅适用于旧方案，不表示本版获批或功能通过。

不修改业务输入、规划结果、请求重试、任务成功判据或安全控制；不新增监控进程，不通过日志解析拼造诊断。S8 原生障碍减速停车仍待重新验收。

## 来源审计结论

| 来源 | 已有能力 | ET2 缺口 |
| --- | --- | --- |
| `planning_fault/plan_fault.h` 与 `plan_fault.cpp` | 52 个 GP 失败枚举、OK、中文原因、stage、键值证据；`trySet/adopt` 保留首个故障码 | 无统一严重度/作用范围/清除策略目录；未知码使用通用原因 |
| `RoutePlanner::logCurrentFault()` | ROS 与 glog 输出具体首因 | 没有正式结构化最新故障快照及源实例身份 |
| `route_path_callback_impl`、`tsp_path_callback_impl` | 校验失败与真实算法首因；配置失败可保持未初始化 | 请求与点云回调共享 `current_fault_`，下一次 clear 不能被直接解释为所有故障恢复 |
| `communication_msgs/ErrorState` | 原码、描述、等级、来源和序号 | 没有完整最新故障快照语义；恢复序号归零，不能直接提供稳定顺序 |
| `communication_msgs/HeartBeat` | 进程标识、状态与序号，GP 现有 1 Hz 墙钟定时器 | 心跳不证明初始化成功，也不证明规划回调在推进 |
| `GetRoutePath`、`GetTspPath` | 既有业务输入和规划结果 | 没有专用诊断上下文；本版不需要关联，保持原定义 |
| move_base `ExecuteContext` | 持有 action goal handle，可取得实际 goal UUID | GP 调用未传精确关联；本版明确不修改 |
| SceneManager `TaskContext` | task、action UUID、epoch 与阶段 | UUID 在 action 接受回调后才填入；本版不做 GP 关联，保持原定义 |
| ET1 协调器 | 管理数据面 launch 子进程、活动地图、切换/回滚、聚合就绪与墙钟监督 | launch 存活不能证明 GP 存活；详细进程监督暂不随本次简化增加 |
| RViz `ScenePanel` | 既有操作、状态回读和编辑门 | 当前纵向布局；集体 `algorithms_ready` 无法分别证明 GP、decider、局部规划健康 |
| 任务记录器 | 任务证据和既有 rosbag 通路 | 当前默认 bag 未包含新诊断；本版不承诺按任务归属归档 |

码表直接从枚举和中文原因 switch 提取，52 个失败码全部有原因映射。CSV 是本次源码审计产物，不作为运行时第二份手工维护码表。引用位置和创建前文件指纹保存在来源审计 JSON。

## 简化传输设计建议

推荐 GP 直接发布结构化“最近一次故障快照”，RViz 直接订阅，不为此新增协调器汇总链。复用 communication_msgs 增加一个诊断消息，避免 GP 依赖仿真专用消息包；原 GP 枚举和中文原因仍由 planning_fault 提供。

| 方案 | 修改面与风险 | 选择 |
| --- | --- | --- |
| 解析 ROS/glog | 文本格式脆弱，连带日志可能覆盖首因，晚订阅无明确快照 | 不采用 |
| 复用 ErrorState | 已有字段可发布码与原因，但需额外约定实例、最近故障与无记录语义 | 备选，需核实其他消费者是否受影响 |
| 新增一个 GP 最新故障快照消息 | GP 发布、RViz 消费，需重建消息依赖包；无需改变现有规划服务 | 采用；最终接口见后文最小接口提案 |

预计实质修改 communication_msgs、route_planner、carla_sim_rviz_panel，以及 carla_sim_adapter 中两份启动配置传递已有 scene_epoch。planning_fault 复用已有读取接口，首批不改其业务行为或枚举。move_base、sta_nav_srvs、TaskContext 和 action 定义不改；原 /callfreepath 服务类型也不受此次提案改变。新增消息仍是公共接口，不能将范围确认当成最终字段确认。

## 展示语义

- 固定标题“GP 故障”，显示 GP 原码、中文原因和发生时间；展开显示源头阶段和证据。保留 52 个原码映射，未知码显示原值与“未映射”。
- 新源实例尚未报故障时显示“尚无故障记录”，没有消息时显示“未收到 GP 诊断”。两者都不证明模块正常。
- 任意 GP 规划调用按原服务实现返回成功时，源头清除诊断展示故障并立即发布；RViz 清空旧码、原因、时间、阶段和证据，显示“本次调用成功，故障已清除”。原始日志保留，不构建任务级故障活动/恢复状态机，也不把清除展示故障当成后端安全恢复。
- 任意 GP 调用者产生的新故障都可以成为最近一条；不区分自车、外部工具或未来动态车，不据此修改任务状态。
- 同一规划失败保留真实首因，连带日志不替换。PlanFault 的 addEvidence/adopt 可能修改证据或 caller stage，展示阶段明确为报告时源状态；已有 failure_source_stage 证据原样保留，不宣称获取到了未记录的最初阶段。一次失败出口将原码、中文原因、阶段和证据复制为不可变最新故障状态快照，不能仅取最终泛化日志。
- 当前模块健康只按独立已接入证据展示；最近故障不能自动让模块变红，没有故障不能自动变绿。未证明的模块保持灰色。

## 消息与源生命周期

建议一个快照包含 schema_version、source_instance_id、递增 snapshot_sequence、has_fault、state_sequence、原码/中文原因、stage、证据 keys/values、故障发生时间、快照生成时间与单调时钟域。具体字段、主题名与时钟元数据采用后文已确认的最小接口。不加入 request_id、task_id、action UUID 或调用者身份字段。

GP 在初始化配置校验之前建立诊断设施，避免配置失败提前 return 时只有日志没有诊断。仅观察已有失败路径；诊断发布失败不改变规划结果、不自动恢复或重试业务。故障发生时间在周期刷新时不变，快照生成时间用于观察通路新鲜度。

建议 Reliable + Transient Local + KeepLast(1)，源故障或清除变化时立即发布并周期刷新，晚订阅读取最新故障状态，成功后不会读到旧保留故障。KeepLast(1) 只保存最近快照，不宣称完整事件历史。ROS2 QoS 依据仍见 [Humble 官方文档源码](https://raw.githubusercontent.com/ros2/ros2_documentation/humble/source/Concepts/Intermediate/About-Quality-of-Service-Settings.rst)。

同实例旧序号不得覆盖新快照。源实例切换、多发布者、重启和换图时，应有可信切换依据；不足时显示来源不确定，不能单靠“最后收到的消息”接纳旧实例。可优先复用已有启动/换图事实，最终方案需源码核实，不能为简化而跳过旧源问题，也不预先扩大为全进程监督改造。

新鲜度用单调墙钟，故障人读时间与仿真 ROS 时间分开；旧保留样本首次到达不能当作刚生成。预算待实际采样，不替代现有安全门超时。发布定时器不因规划串行回调阻塞而假报消息通路失联；仍不能把发布存活当规划可用。

源未发布就退出时，RViz 只能显示未收到/失联，或引用已有可信监督事实，不能编造 GP 内部故障码。详细进程启动/退出诊断不自动随本次简化增加。

## 界面与记录边界

保留“模块状态”“地图/道路”“障碍”“任务/记录”四页与区域折叠；折叠不停止订阅，Qt 更新沿用 queued connection。其他模块只复用已有可信基础观测，没有证据保持灰色，move_base 行不新增请求关联或诊断发布。

GP 原始日志继续保留。本版的新增消息记录路径与是否纳入现有 rosbag 需在传输设计中确定；不承诺完整故障历史或精确任务归档，不新增记录进程。UI 可以保存最近显示项，但不能形成另一份人工维护码表。

## 验收映射与参数门

| 用例 | 本版必须验证 |
| --- | --- |
| T2-01 初始化/空闲 | 尚无故障记录与未收到诊断可区分；没有故障不自动绿色 |
| T2-02 成功 | 真实规划结果不变；失败→成功后源头清除、UI清空、日志保留；晚订阅不恢复旧故障；不显示 task/request 归属 |
| T2-03 规划失败 | 真实 GP 失败的原码、中文原因、时间、首因与 UI 一致；不误判节点损坏 |
| T2-04 初始化/配置失败 | 发布设施覆盖可到达的源头失败路径；无法发布时明确观测边界，不猜码 |
| T2-05 停更/恢复 | 源时间与接收时间区分，通路失联可见；恢复收包不等于故障清除 |
| T2-06 晚订阅/乱序/重启/换图 | 最新快照可读，旧序号不覆盖，旧源不冒充新实例 |
| T2-07 首因/未知码 | 52 个原码映射；次因不覆盖首因；未知原码可见 |
| T2-08 操作边界 | 换图/取消不自动归为 GP 故障，UI 不清安全锁存 |
| T2-09 布局 | 四页、折叠、缩放和关键文字可读，折叠仍观察 |

建议源快照 1 Hz、变化立即发，UI 检查 5 Hz；UI 可见延迟 P95 ≤ 1 s，正常/失败/通路恢复关键场景各至少 3 次。这些是探针初值，最终新鲜度预算和验收参数尚未确认，不能以放宽判据消除失败。

主动证据进入 runs/extra-task-2/<日期>/，正式验收必须包含真实 GP→ROS→RViz 消费、安装态、相关回归及 fault/reject/drop/timeout/error。单元测试可使用受控消息验证排序；不能用合成消息替代真实故障发布验收。文档范围调整不等于实现或联机通过。

## 最小接口实施提案

以下最小接口及四包范围已由用户明确授权实施；成功清除规则采用最新用户决定。主题固定 `/diagnostics/global_planner`，类型 `communication_msgs/msg/GlobalPlannerFault`；不修改 ErrorState 的原有语义。

```text
uint32 schema_version
string source_instance_id
uint64 scene_epoch
string boot_id
uint64 source_started_monotonic_ns
uint64 snapshot_sequence
uint64 published_monotonic_ns
bool has_fault
uint64 state_sequence
int32 fault_code
string reason_cn
string stage
int64 fault_unix_ns
int64 fault_ros_ns
string[] evidence_keys
string[] evidence_values
```

schema_version 首版为 1。首次启动 has_fault=false、state_sequence=0；故障码、时间为 0，原因/阶段/证据为空。真实失败使 state_sequence 递增且 has_fault=true，原码非零；原规划服务返回成功且当前 has_fault=true 时，state_sequence 再递增、has_fault=false，清空全部故障内容。成功清除后 state_sequence 保留递增值，不归零；已无故障时的重复成功不改变状态序号。snapshot_sequence 每次快照发布递增，周期刷新不改变 state_sequence。相同故障在两次独立失败中发生，也算两次状态变化，不按内容去重。证据数组等长；未知码保留源值，RViz 显示“未映射”及源描述，不推断正常。UI 时间标签为“故障报告时间”，指失败出口采集时刻；前文“发生时间”按此精度展示，不声称捕获到了最初内部失败时刻。

source_instance_id 为每个 GP 进程独立生成的随机身份；source_started_monotonic_ns 在该诊断设施建立时固定。boot_id 取本机 Linux boot ID，published_monotonic_ns 使用 CLOCK_MONOTONIC；只有 RViz 本机 boot ID 匹配才能跨进程比较。缺失/错误/跨机时钟域只显示记录及“新鲜度未知”，不能把接收时间代替源生成时间。fault_unix_ns 是失败出口报告时的系统时间，供人阅读；fault_ros_ns 仅保留当时仿真时间，暂停和回退不影响失联检测。

scene_epoch 由既有 data_plane.launch.py → algorithm.launch.py → GP 的诊断参数传递。只是源启动归属，不改变业务地图输入；独立 algorithm.launch 默认 0，表示地图归属未知。不要从 UI 最新 epoch 给旧源补身份。两份启动配置及 GP 参数解析是新增源码修改范围；不新增消息字段到现有 SimStatus/TaskContext，不修改协调器事务算法。

### 源头采集

诊断 publisher 和独立回调组在初始化配置校验之前建立。首版明确覆盖现有初始化/配置失败、两类规划服务的 bool 失败出口及原实现返回 true 的清除出口；无任务也能发布。glog 初始化或进程构造失败在诊断设施建立之前发生时，仍只能显示未收到，不承诺捕获其内部原因。

普通路线服务和 TSP 服务在外层回调统一记录一次失败；初始化失败在其真实失败分支记录。内部多条日志不各自增加 state_sequence。成功清除只修改独立诊断快照，不清理原 current_fault_ 或任何后端锁存；初始化成功、心跳、收包恢复、取消或超时这些事件本身不触发清除；消费者超时或取消后，原 GP 调用若稍后返回 true，仍会清除，因为本版没有关联机制。PlanFault 首码及原因继续按原 trySet/adopt 规则确定，出口复制时冻结报告阶段与证据；定时器只读独立快照，不读规划过程中正在变化的 current_fault_。

TSP 源码存在服务不可用、响应超时、有效点不足等只有日志的失败出口，也缺少自身的故障清理边界。仅为诊断在每次服务入口建立独立采集边界：wrapper 用 RAII 保存原 current_fault_，临时清理，在原有 bool 出口复制本次诊断，再在成功、失败和异常出口均恢复原 PlanFault。这样不会遗失初始化故障，也不会让 TSP 故障污染后续路线；边界本身不改变异常传播语义。在已经返回 false 的分支补充已有 GP1001/GP2008 等对应原码，已有 updateGraph 首因直接保留。未能证明具体原因的 bool 失败记录 GP8999，禁止沿用上次请求的 current_fault_。不增添输入拒绝条件，不修复 TSP 搜索/响应判据，不把空响应自动改判为失败；原代码返回 true 但结果异常的潜在缺口另行记录。

定时器采用独立 callback group，短暂加锁复制最近快照后发布，避免原地图服务 1+5 s 等待阻塞诊断刷新。按上述规则在规划调用成功后清除展示故障；不据此增加初始化、健康或后端安全恢复状态机。诊断异常不得改变原服务结果；发生发布异常时保留已有 ROS/glog 错误，不声称通路成功。

### RViz 接纳与重启换图

RViz 接收回调保存消息和实际 DDS 发布者 GID，由 Qt queued 更新。定期利用 get_publishers_info_by_topic 查询实际端点，核对 GID、消息类型及预期节点 `/route_planner_node`；图发现尚未收敛时暂存但不作可信当前源，多有效发布者时显示“GP 来源不唯一”。端点来源核验用于本机协作工程的旧源隔离，不宣称安全认证能力。相关 API 依据 [rclcpp Node](https://raw.githubusercontent.com/ros2/rclcpp/humble/rclcpp/include/rclcpp/node.hpp) 与 [MessageInfo](https://raw.githubusercontent.com/ros2/rclcpp/humble/rclcpp/include/rclcpp/message_info.hpp) 的 Humble 源码。

同源快照序号严格递增，故障状态序号不得回退；只有新的状态序号才允许故障内容变化或清除，周期发布不得更改冻结内容。旧/重复/非法消息不刷新年龄，记录 reject 计数。同 source/GID 的 epoch、boot ID 和源启动时刻固定；身份矛盾不当成合法重启。同 state_sequence 的 has_fault、码、原因、stage、fault_unix_ns、fault_ros_ns 和证据均须一致；出现矛盾显示诊断协议异常，而非换成普通业务故障。

已有 SimStatus 首次声明 MAP_SWITCHING 时，立即退休此前接纳的 GP 实例并暂停当前地图判定，原记录标为“切换前记录”，不能等接纳新实例后才拒绝旧源。提交/回滚回读后，只接纳匹配 scene_epoch、尚未退休的有效端点；即使回滚恢复同 epoch 也不能复活切换前实例。没有有效 SimStatus 或源 epoch 为 0 时，可展示来源明确的故障记录，但地图归属标“未知”。同 epoch 重启通过同 boot ID 内源启动单调时刻区分，接纳更新源后不恢复旧实例；多个同时活跃端点仍判不唯一，不能用启动时间替代唯一源验证。单独重启的新源 has_fault=false 且 state_sequence=0 时显示“新 GP 实例尚无故障记录”；state_sequence>0 的无故障快照显示成功清除，旧记录只作为旧源留在显示日志。

订阅建立、换图提交/回滚回读时记下本地单调时刻作为本次活跃源验证边界。晚到保留快照可以显示为“历史快照，等待源刷新”；只有同一时钟域的源生成时间越过该边界，且 GID/epoch/唯一端点核验成立，才认定当前观测有效。因此晚启动 RViz 不会仅凭已退出旧源的保留消息立即判为当前新鲜；等待下一次 1 Hz 源刷新，不以固定睡眠替代观察条件。

这一最小接口没有事务 generation 或协调器给出的权威 GP 实例。冷启动 RViz 没有看到换图历史时，epoch 相同且当前仅发现一个活跃端点，仍只能证明该可见源正在发布，不能证明它属于最新回滚代次。UI 明示“事务代次未核验”，不据此判健康或控制就绪；图唯一性仅指当前已发现端点，不承诺全局发现已完成或绝对旧源隔离。若未来要消除这一边界，需要另行确认权威实例接口，不能在本批悄悄恢复八包关联方案。

源与本地时钟可比时，源年龄为本地 CLOCK_MONOTONIC 减 published_monotonic_ns。初次收到旧保留样本不置零；未来时间/负年龄或身份字段不合法拒绝为协议问题。源突然退出而 ROS 图暂未更新时，仍依靠源年龄显示停更，不能因端点仍在图中保持新鲜。

### 记录与验收参数

首批不建立完整故障历史服务。每次采集真实失败时在已有 ROS/glog 写出固定诊断标识、源实例、state_sequence、报告时间及原 PlanFault 格式；成功清除时另写清除事件及状态序号，不删除原故障日志，周期快照不重复写故障日志；保留原日志，不按 task 重新归档。联机主动测试另存完整收到的消息与 UI 观察证据，验证日志序号和消息一致。现有任务记录器不在本批新增修改范围，不声称现有 rosbag 已包含新主题。

源变化立即发布，周期 1 Hz；RViz 检查 5 Hz。新鲜度探针初值 2.5 s 提示延迟、5 s 提示停更，作用于消息通路，不替代 GP 当前健康或任何安全门。正式阈值根据样本确认；测试至少覆盖普通路线与 TSP 的真实失败、成功后清除、清除后再失败、清除后晚订阅及旧故障乱序、同码连续两次失败、初始化失败、晚订阅、乱序/矛盾消息、停更、重启、换图回滚和多源。TSP 隔离还须覆盖“初始化故障→TSP失败→普通路线失败”及“上次路线故障→TSP updateGraph失败”，验证本次诊断正确且原 PlanFault 得到恢复。真实链路失败不能以合成消息替代，合成消息只用于协议边界测试。

按已确认顺序实施最小 GP 故障发布链及既有四页/折叠、11 行基础观测的 ET2 UI。两批分别留证，不将 GP 链接通称为整个 ET2 关闭。需构建新消息及其消费者；原规划服务类型未变，move_base 无实质改动，受影响依赖仍需安装态与回归核验。

## 授权与剩余验收门

1. 用户已明确授权上述最小消息、四包修改范围和成功清除规则；探针初值不等于正式阈值。
2. GP 源头、RViz 消费、布局及隔离真实请求验证已实施，证据见[实施记录](Extra-Task-2实施与验证记录.md)。
3. 仍须完成真实 CARLA/RViz GUI、换图回滚、安全锁存与其他原生故障类别等完整 T2 验收，并固定参数门后判断 ET2 关闭。

本次范围修订自审见 [修订报告](../runs/extra-task-2/20261010/gp-latest-fault-scope-20261010-135723/review.json)；旧方案独立 review 不覆盖本版。

最小接口设计及独立审查见 [传输设计报告](../runs/extra-task-2/20261010/gp-transport-design-140806/review.json)，结论为设计收敛、待用户确认，不是实施或验收通过。

2026-10-10 用户修订：成功后清除故障。此前传输设计报告适用于成功后保留的历史提案；本次清除语义与状态序号修订另见 [清除规则报告](../runs/extra-task-2/20261010/gp-clear-on-success-141510/review.json)。该段记载历史提案状态；随后用户明确要求“方案定好了就开始修改代码”，本次按清除规则实施，当前状态以[实施记录](Extra-Task-2实施与验证记录.md)为准。


2026-10-10 联机验收增量：真实 RViz 布局/GP2001 详情获用户确认；九类原生 GP 故障代表场景及成功清除、真实换图/三次失败回滚、三次正常任务取消、实际 DDS 协议边界已有证据。30 次实际 RViz 窗口摘要像素延迟上界 P95 80.312 ms、最大 82.239 ms（当前空闲负载）。用户已确认显示通路 P95≤1 s、源年龄>2.5 s 延迟/>5 s 停更，正式显示参数门关闭；此前“探针初值/参数尚未确认”是当时历史状态。真实后端故障锁存集成与完整负载/长稳仍未验证，ET2 保持开放，ET3–ET7 未启动。具体范围、失败及证据见[实施记录](Extra-Task-2实施与验证记录.md)末尾与[联机覆盖报告](../runs/extra-task-2/20261010/acceptance-151517/result.json)。


2026-10-10 后续锁存验收补记：用户授权独立会话并要求助手保存布局；实际 RViz 配置已另存并在正常恢复后重新加载。原碰撞回调的显式合成事件输入建立原 runtime 锁存，三个独立实例中，GP 真实非空成功清除展示后，严格越过清除后正帧屏障的实际控制仍为 fault/油门0/制动1/拒绝控制，原锁只读确认保持。唯一采用 latch-cases-3；第一轮观察、第二轮 frame=0 无效均保留。正常双流会话 startup-20261010-163557 已恢复，当前 epoch 1、EDITABLE/IDLE、零障碍、无后端故障。此结论限于原回调输入的锁存逻辑，不是物理碰撞检测或 S8；完整负载/持续运行门仍未关闭，ET2 保持开放，ET3–ET7 未启动。详细证据、复现与范围见 [ET2 实施记录](Extra-Task-2实施与验证记录.md)“独立后端锁存验收及正常会话恢复”及 [联机覆盖报告](../runs/extra-task-2/20261010/acceptance-151517/result.json)。此前“锁存未执行/旧会话保持运行”段落是当时历史状态。
