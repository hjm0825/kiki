# 单 T100 内部阶段的接口清单

业务版本为 1。新 S 只在本机回环网、独立进程空间和单车组合中装载本轮候选。表中字段与枚举以 [C++ 头文件](contracts/include/p2/contracts.hpp)、[组合入口](apps/include/p2/pipeline.hpp) 和 [ROS 2 生成清单](adapters/ros2/CMakeLists.txt) 为准。没有 P1 话题、隐式旧握手、ROS action 或实车接口。普通任务仅覆盖单段前进，其他场景仍按正式计划验收。

## 共同约定

- `Context` 逐字段绑定 ego、task、epoch、stage、map、scene、vehicle、route、segment、composition。当前为 Ego_001，每次独立 reset 生成新任务和运行代次。场地、场景、车型、构建的版本号来源见 [context](adapters/simulation/scenarios.py)，完整摘要随批次及实录保存。不同运行的相同编号不代表相同授权。
- `Header` 携带 context、source、instance、sequence、stamp_ms、expires_ms、version。序号正数递增，instance 取任务 ID。仿真时间从 0 ms 开始，50 ms 一步。采样时刻有效，截止时刻已过期。车态、观测、控制及本地轨迹只用于当前周期所需的短时窗，按原始头校验，禁止改写时间来续期。本次路线请求 300,000 ms，输入和回执 100 ms。计算和服务看门使用单调墙钟。
- `Pose` 位于地图局部 ENU，米制，x 东、y 北，偏航自东逆时针 rad。牵引车参考点为后轴中心，观测目标用包围盒中心。速度和加速度用 m/s、m/s²，Jerk 为相邻 50 ms 的实测加速度差分，单位 m/s³。无上帧时不补零。S 适配层处理 WGS84 转换。
- `Vehicle` 的 front、rear、left、right、wheelbase 为 m，steer_limit_rad 为 rad，max_speed 为 m/s，brake_mps2 为正的减速度大小。以 [T100](../S/vehicle/t100.yaml) 和 C1 实装的参数共同核验。真值与传感器交付分开，算法只能采用有效观测，M10 把实收过期数据交给算法拒绝。算法不读取事件脚本或未来运动。

## 业务边界与失败语义

| 发送与接收 | 本次契约 | 拒绝及可追溯状态 |
|---|---|---|
| S → mission → navigation | `RouteRequest` 携带 Header、起终点 ID、实收起点和目标位姿。MissionQueue 逐项登记 pending、active、history | 结案计数含失败、取消与拒绝。未确认停稳不得用结案代替到达 |
| mission → operation | `request_operation(Header, Context, action, now)` 返回 Check | 作业执行器未接入。请求明确拒绝，无底盘输出 |
| S → map → GP | `MapSnapshot` 绑定 map、scene。Node 提供 ID 和位置。Edge 给出方向、顺序中心线、左右可行宽度、限速、借道权限及封闭标记 | 逐边校验几何、端点及可达性。M03 另查原图连通性，GP 不可达返回空结果及原因 |
| GP → LD、LP 及 NAV | `RoutePlan` 含头、边序列、目标和 Sample。Sample 逐点附沿程 s、边 ID、宽度、速度和权限。NAV 接收路线头，按两端 `Readiness` 的 context、ready、reason 提交 | 混版、断路或任一端未就绪不能直接运动。GP 结果不经 NAV 重建 |
| S → 导航和场景模块 | `Snapshot` 聚合 now_ms、Ego、Observations、事件及上一次实际 Receipt。Ego 含 measured。Object 标明 ID、位置、长宽、vx、vy、dynamic。complete=false 表示缺失或不完整 | 过期、错车、乱序与空观测分开。未收到有效回执不能推定执行 |
| 操作源 → NAV | Event 只接受 pause、resume、cancel。停因按 source 与 cause 匹配。Permission 含 context、grant、phase、move、reason | 独立停因全部解除、停稳确认、重新核验且切换 grant 才能恢复。撤权时丢弃旧轨迹 |
| LD → LP 和校验器 | `SceneConstraints` 含 Header、speed_limit、stop、reason、objects、可选 stop_before_s（后轴停车最远里程，m） | 停止与零限速优先。清空计时只使用连续有效观测 |
| LP → 独立校验 → 控制 | `Trajectory` 携带 Header、grant、behavior、reason 及 Point 顺序列。Point 为 Pose 和非负速度。校验器复查整条候选、当前车态、路线、约束、权限和几何 | 无解、失效、越限、错代次不能执行。没有轨迹与明确停车轨迹分别记录 |
| C1 → S → 下周期 Snapshot | Receipt 包含头、grant、accepted、stopped、at_goal。C1 实测连续 1 s 的速度绝对值 ≤ 0.005 m/s 才确认停稳。到位还要满足目标保持、位置及航向等条件 | 失联没有可用回执。拒绝回执不能当成停车证明。碰撞、越界等安全违规立即终止并保留记录 |

Phase 的传输值为 idle、preparing、running、stopping、held、cancelling、cancelled、arrived、rejected、fault。Behavior 为 follow、avoid_left、avoid_right、stop、invalid。invalid 不能送往执行。Check 的 ok、reason 与决策、事件回执、终态分别存档。

## 平台与传输

1. [仿真适配](adapters/simulation/sdk.py) 使用 TAD Sim v1 SDK。接收 TRAFFIC 和 ENVIRONMENTAL，发布 LOCATION 和 TRAJECTORY，存原生字节、世界对象和观测。MVP 使用固定空交通脚本，S 的脚本对象进入仿真世界后经传感器裁剪。天气实收独立保留，本轮规划没有天气输入。
2. S 通过本机私有管道向 [C++ 进程](adapters/simulation/planner.cpp) 发送逐行 JSON。第一条为 start，含版本、仿真时间、车型、地图和请求。后续 step 收 Snapshot，返回 [Decision](apps/include/p2/pipeline.hpp) 及各段耗时。协议错误拒绝。等待超时或退出由执行边界撤权，标记 independent_guard，禁止伪造规划回包。
3. 控制 SDK 仅提供 [StepV3](adapters/ros2/srv/StepV3.srv)，服务路径 `/p2/simulation/v3/run_<上下文摘要前32位>/control`。仅生成 RunContext、BusinessHeader、Pose、Ego、Permission、TrajectoryColumns、Receipt、StopView 八种消息。map 对应 map_rev，sequence 对应 seq，业务版本仍为 1。轨迹按相同下标组合 x_m、y_m、yaw_rad、speed_mps，最多 4096 点，长度相等且有限，逐帧复核四列摘要。V1、V2 仅用于核验历史录制。
4. 请求包含 version、profile、client_id、request_seq、单调截止 deadline_ns、now_ms、ego、permission、显式可选轨迹和仅供制动的可选 StopView。响应核对版本、客户端、请求序号和可选回执。油门、制动在 [0,1]，转向在 [-1,1]，右正。S 转成负号乘转向角限值。另含 target_speed、可选横向误差 cte（m）、state、reason、诊断。诊断 JSON 不授权运动。[控制判据](adapters/control/README.md)和[传输证据](../openspec/changes/implement-p2-mvp/evidence/transport.md)分别核对。
5. P2 规划等待上限 32 ms，C1 服务往返上限 200 ms。冻结 C1 有独立 500 ms 授权看门。每车只有一个仿真执行出口，失效时仲裁拒绝运动，不启用兼容端或第二控制源。算法命令、C1 实收、下一帧实际响应分别核对。各模块证据在 S 的决策面板、时间线与原始帧可复核。未采用的故障备选分支和正式扩展没有本轮通过结论。
6. 仅在已冻结的仿真直道路段，独立接收的同拍 S 空观测可给停车保护提供 `StopView`。不回填过期的规划输入，也不重新授权运动。无有效证明时锁定全制动。适用范围、制动边界和同源局限见[撤权与停车](../openspec/changes/implement-p2-mvp/evidence/decisions.md)。
7. S SDK 的规划和控制调度分别留存逐步内核时限回执。C1 服务时间包含在规划 SDK 同步回调内，另记分段。详见[时限证据](../openspec/changes/implement-p2-mvp/evidence/metrics.md)。计时与诊断均不参与授权。
