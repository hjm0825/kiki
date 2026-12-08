# ROS1 最新 MPC 功能合并至 ROS2 的梳理与实施方案

## 1. 结论

ROS1 `mpc_planner-main` 相对当前 ROS2 `mpc_local_planner/vendor/mpc_planner-main` 的主要增量，是以 S-T 纵向硬约束为核心的跟车/停车安全闭环，以及求解器稳定性和诊断增强。它不是把几个 `.cpp` 文件直接复制到 ROS2 就能启用的功能。

当前 ROS2 已有可复用基础：

- `LocalDecisionFrameMsg` 已包含车辆状态、局部参考线、道路宽度、窄通道中心线、行为决策、规划约束、栅格/区域障碍物；
- 已订阅 `/perception/prediction/objects`，并已形成 `safety_obstacles`（安全校验全量）和 `obstacles`（固定 solver 槽位）两套集合；
- 已有独立 `TrajectorySafetyValidator`、`/mpc/debug/*` 可视化和 `*_mpc` 输出隔离；
- `ld_local_decision_output_msgs` 已定义 `ObstacleInfoArrayMsg`、`ObstacleInfoMsg`、`PredictedTrajectoryMsg`，其中已有障碍物 ID、类型、外廓、速度、航向、预测点时间戳等字段。

因此，**第一阶段移植 S-T 跟车/停车、求解稳定性与诊断，不必修改 `ld_local_decision_output_msgs` 的消息定义**。但需要让 ROS2 MPC 接收到完整的 `ObstacleInfoArrayMsg` 流（直接订阅或由 `local_decision` 转发）；目前 ROS2 `local_decision` 是该消息的订阅者，不是发布者，当前 MPC 的 `/perception/prediction/objects` 转换还没有完整利用类别、速度、航向和时间对齐信息。

对于“由局部决策明确下发 S-T 时变边界、通行权停止栅栏或多模态预测置信度”的后续能力，才需要新增/扩展消息字段。本次方案不实施代码或消息修改。

## 2. 当前版本与关键风险

| 项目 | ROS1 `mpc_planner-main` | ROS2 `mpc_local_planner` | 结论 |
|---|---|---|---|
| 核心库 | 包含 S-T 源码、求解器增强源码和 ROS1 bridge | vendor 中是早期核心库，并由 ROS2 节点直接静态编入 `mpc_planner_core` | 必须选择性同步核心库，不能只改 ROS2 节点。 |
| S-T 源码 | 有 `st_safety.h/.cpp`、`st_longitudinal_constraints.py`、测试 | 不存在 | 需要移植并重新生成 ACADOS solver。 |
| 生成 solver | 当前随源码提交的 generated solver 仍显示 `SOLVER_NP=91`、`SOLVER_NH=0` | 同样为 `NP=91`、无 S-T hard constraint | **ROS1 源码虽有 S-T 逻辑，但当前随目录的生成物并未完成 S-T ABI 更新；不可直接启用。** |
| 障碍物上游 | ROS1 bridge 单独订阅 `ObstacleInfoArrayMsg`，进行完整校验和预测插值 | ROS2 订阅 `DetectedObjectArray`，仅提取位置、尺寸、离散预测位置 | ROS2 需新增适配层，优先复用已有 `ObstacleInfoArrayMsg`。 |
| 固定障碍物槽位 | ROS1 新配置目标为 10；完整安全集仍保留 | ROS2 当前 `max_obstacles=5` | 第一阶段保持 5，待 solver 重生成和性能测试后再扩到 10。 |

### 2.1 不可跳过的 ABI 风险

ROS1 `MpcAlgorithmInterface` 在 S-T 打开且 `st_hard_constraints.required=true` 时，要求 generated solver 同时满足：

- 参数包含 `st_tangent_*`、`st_origin_*`、`st_brake_upper_s`、`st_headway_upper_s` 等；
- `SOLVER_NP=103`；
- 每个阶段含 2 条硬约束（`NH/NH0/NHN >= 2`）；
- 终端状态边界完整，且不为 S-T 约束设置 slack。

目前两边生成物均仍为 `NP=91`、`NH=0`。因此第一阶段实施必须先由 ROS1 的 `solver_generator` 生成**同一套** ROS2 可编译的 C 代码、头文件、`.so`、`parameter_map.yaml`、`solver_settings.yaml`；禁止只覆盖头文件或只替换 `.so`，否则会产生参数越界或 ABI 不一致。

## 3. ROS1 相比 ROS2 的新增功能清单

| 编号 | ROS1 新增功能 | 关键代码 | 价值 | ROS2 合并级别 |
|---|---|---|---|---|
| F01 | S-T 安全包络构建 | `mpc_planner/st_safety.h/.cpp` | 将完整障碍物集合投影到参考线，按预测时域生成逐阶段 `s_upper` 上界；区分前方、后方、重叠目标。 | 高，核心新增。 |
| F02 | 跟车与停车纵向硬约束 | `mpc_planner_modules/scripts/st_longitudinal_constraints.py`、`mpc_algorithm_interface.cpp` | 两条无 slack 约束：制动距离上界和时距上界；避免仅依靠速度代价而越过前车/停止栅栏。 | 高，须连同 solver 再生成。 |
| F03 | 动态目标安全策略 | `st_safety.cpp`、ROS1 bridge `fillTrackedObstacles()` | 车辆才允许跟车；行人/未知/对向目标采用停车栅栏；后方目标不错误转成前方栅栏；目标消失要求连续新鲜帧确认后释放。 | 高，依赖完整预测输入。 |
| F04 | 求解后 S-T 与几何双重校验 | `trajectory_safety_validator.cpp`、`mpc_planner_api.cpp` | 除矩形车体碰撞/道路边界检查外，复核实际投影进度、制动/时距残差；拒绝结果失效 warm-start。 | 高，必须与 F01/F02 一起。 |
| F05 | 受控速度参考 | `st_safety.cpp`、`mpc_algorithm_interface.cpp` | 跟车时生成平滑跟驰速度参考；停车时按可达制动生成速度种子，不用“直接把速度置零”代替优化。 | 高，随 F01/F02 进入。 |
| F06 | Warm-start 策略与失败清理 | `acados_solver_interface.cpp`、`mpc_algorithm_interface.cpp` | 支持 cold/trajectory/current；安全拒绝、异常和超时后清除原生 primal/dual 热启动；运动学一致的自行车模型滚动 seed。 | 高，建议先独立移植并回归。 |
| F07 | 求解器诊断与数值门控 | `acados_solver_interface.cpp` | 读取原始 NLP/QP 状态、QP 迭代、四类 residual；残差非有限或 `res_eq>1e-2` 时拒绝；修复误读 `nlp_res` 指针的问题。 | 高，不依赖局部决策消息。 |
| F08 | 端到端 deadline 与失败重试 | `mpc_planner_api.cpp` | 超出 `1/control_frequency` 即判 `MPC_PLAN_TIMEOUT`；对安全拒绝可降速重试；失败不再污染下一帧。 | 高，不依赖消息定义。 |
| F09 | 参考线/曲线追踪与低速停滞优化 | `mpc_algorithm_interface.cpp`、ROS1 `planner_settings.yaml` | 地图坐标归一化补偿、S 弯目标权重/转向权重、最低运动权重，缓解弯道切弦与低速局部最优。 | 中，需用 ROS2 录包回归后再启用。 |
| F10 | 10 个障碍物槽位及完整安全集 | ROS1 bridge、配置和生成 solver | solver 用 Top-K，独立安全校验仍用全量集合；防止只检查被截断的对象。 | 中，先保留 ROS2=5，后续扩容。 |
| F11 | 求解器 ABI 自检与测试体系 | `CheckGeneratedSolverAbi.cmake`、ST 单测/回归测试 | 阻止源码、参数表、generated C/.so 不一致；提供跟车、停车、后方目标、热启动回归。 | 高，需转为 ament/colcon 测试。 |

## 4. ROS2 合并总原则

1. **先同步可编译核心库，再改 ROS2 适配层，最后调整消息。** 不能在现有 `mpc_local_planner_node.cpp` 内重复实现 ROS1 的 S-T 算法。
2. **保留 ROS2 节点的运行隔离。** `operation_mode=shadow`、`/trajectory_infos_mpc`、`/planning/local_planner_status_mpc` 和 `/mpc/debug/*` 保持不变；新增能力先只记录与可视化，不接控制端。
3. **完整安全集合与 solver Top-K 分离。** 不论 solver 暂时使用 5 还是 10 个对象，`safety_obstacles` 必须保留全量；S-T 包络和独立安全校验使用全量集合。
4. **不从 ROS1 直接复制 ROS1 bridge。** 它使用 roscpp、ROS1 消息命名和 launch；ROS2 只复用其“字段映射、预测插值、有效性检查、筛选规则”，在 `rclcpp` 节点重写。
5. **生成物只作为一组交付。** 生成脚本、参数表、C/头文件、solver `.so`、配置和 CMake ABI 检查必须来自同一次生成。

## 5. 分阶段合并方案

### P0：冻结基线与建立差异回归（不改功能）

- 记录当前 `mpc_local_planner` 的版本、当前 ROS2 vendor 源码、`planner_settings.yaml`、`parameter_map.yaml`、generated solver `.so` 的 hash。
- 用现有录包建立 T01 直线、T02 静态障碍、T03 窄通道、T04 输入超时基线；保存 `/mpc/debug/solver_status`、`/planning/local_planner_status_mpc` 和 `*_mpc` 轨迹。
- 明确当前 ROS2 `max_obstacles=5`、`N=30`、`dt=0.2`、5 Hz，作为第一轮回归条件。

### P1：核心安全/稳定性库移植（不改变局部决策消息）

移植以下 ROS1 文件及其直接依赖到 `mpc_local_planner/vendor/mpc_planner-main`：

- `mpc_planner/include/mpc_planner/st_safety.h`；
- `mpc_planner/src/st_safety.cpp`；
- `mpc_planner_modules/scripts/st_longitudinal_constraints.py`；
- 更新后的 `decision_adapter.*`、`mpc_algorithm_interface.*`、`mpc_planner_api.cpp`、`trajectory_safety_validator.*`；
- `mpc_planner_solver/include/mpc_planner_solver/bicycle_rollout.h`、`acados_solver_interface.*`、`state.cpp`、ABI 检查脚本；
- 对应配置项与单元测试逻辑。

ROS2 构建侧需要：

- 在 `mpc_local_planner/CMakeLists.txt` 的 `mpc_planner_core` 源列表加入 `st_safety.cpp`；
- 保持 `rclcpp` 依赖，不引入 roscpp；将 ROS1 日志宏替换为 ROS2 日志封装或核心库无 ROS 依赖的诊断回调；
- 将 ROS1 catkin gtest 转成 `ament_add_gtest`，至少迁移 ST builder、后方目标、跟车、停车、warm-start、solver ABI 六类回归。

P1 可先以 `enable_st_safety=false` 编译运行。此时 F04/F06/F07/F08 可在不改变规划决策的情况下先做回归，降低一次性变更风险。

### P2：重新生成并接入 S-T ACADOS solver（不改变局部决策消息）

1. 在 ROS1 `solver_generator` 中启用 `StLongitudinalConstraintModule`，生成目标为 ACADOS、N=30、dt=0.2。
2. 将同次生成的 C 代码、头文件、`libacados_ocp_solver_Solver.so`、`Solver.json`、`parameter_map.yaml`、`model_map.yaml`、`solver_settings.yaml` 一起导入 ROS2 vendor。
3. ROS2 CMake 增加 ABI 检查：编译期/安装期比较 `SOLVER_NP/NX/NU/NH/NHN` 与 YAML、参数名；不一致直接失败。
4. 第一次只维持 `max_obstacles=5`，确认 S-T 的两条硬约束与 `NP=103` 运行正确后，再评估扩至 10。
5. ROS2 增加参数：`st.enabled`、`st.required`、`st.following_standstill_gap`、`st.following_time_headway`、`st.reaction_time`、`st.ego_braking_deceleration`、`st.lead_braking_deceleration`、`st.prediction_timeout`、`st.clear_confirm_frames`、`st.warmstart_mode`。默认关闭，避免影响当前影子规划基线。

### P3：ROS2 障碍物适配与 S-T 输入闭环

推荐优先级如下：

1. **优先方案：MPC ROS2 节点订阅已有 `ld_local_decision_output_msgs/ObstacleInfoArrayMsg` 的独立话题。** 该消息已有 Header、ID、分类、polygon、速度、航向和带 timestamp 的预测点，可满足 ROS1 S-T 输入校验，不要求改消息定义。
2. 若当前系统没有发布该话题：由 `local_decision` 将其已接收的障碍物原样转发为例如 `/local_decision/obstacle_infos`。这是 `local_decision` 的发布适配，不修改 `ld_local_decision_output_msgs` 定义。
3. 兼容保留现有 `/perception/prediction/objects` 输入作为回退来源，但该回退只能用于二维障碍物/可视化；未获得类别、速度、航向、单模态且时间对齐预测时，不允许开启 S-T 跟车，仅能保守停车或禁用 ST。

ROS2 适配器需要复用 ROS1 `fillTrackedObstacles()` 的规则：

- `frame_id=map`、数组和接收时间未过期、ID 唯一、polygon 有效、数值有限；
- 动态目标必须有单一、时间对齐、至少两个点的预测；多模态、缺预测、无效时间戳按失败处理；
- `obstacle_type=vehicle` 才可能跟车；行人、未知、对向目标只生成停车安全栅栏；
- 每帧完整对象进入 `safety_obstacles`；按风险选择的最多 5 个进入 `obstacles`；
- 目标消失不可立即放行，至少连续 3 帧新鲜“已清空”观察后解除 held fence；
- 记录 `/mpc/debug/st_envelope`（建议新增 `MarkerArray`）和结构化诊断：对象数、后方排除数、阻断目标、每阶段 `s_upper`、release hold 状态。

### P4：接入行为决策、启用跟车/停车并回归

现有帧内字段可完成第一版决策映射：

| ROS2 现有字段 | S-T 使用方式 |
|---|---|
| `behavior_decision.behavior_type`、`need_stop`、`target_speed`、`target_acceleration` | STOP/FOLLOW/KEEP 的开关、速度上限和受控停止。 |
| `planner_constraint.strict_reference_tracking` | 为 true 时启用“不得超越”S-T 分支。 |
| `behavior_decision.allow_obstacle_avoidance` | 为 false 时启用“不得绕开/不得超越”S-T 分支。 |
| `scene_recognition.narrow_passage_info.is_narrow_passage` | 窄道强制 no-overtaking。 |
| `FollowingSceneInfoMsg` | 可用于核对 lead ID、距离、速度、期望跟车距离；第一版以完整障碍物投影结果为真值。 |
| `PlannerConstraintMsg.max_speed/max_deceleration/safety_buffer_dynamic` | 速度、制动与安全余量的上限/配置来源。 |

启用顺序：静态停车栅栏 → 单前车跟车 → 前车减速/停车 → 行人/未知目标停车 → 后方目标不误停 → 多目标最小包络。每个步骤先回放 bag，再在 MPC 独立输出话题验证。

### P5：诊断、验收与扩容

- 把 ROS1 `MpcSolverDiagnostics` 映射为 ROS2 新调试话题或扩展 `LocalPlannerStatusMsg`，至少包括：`solve_ms`、`preparation_ms`、raw NLP/QP status、QP iterations、四类 residual、warmstart mode、retry、ST 最大残差、拒绝原因。
- 将求解后 S-T/几何校验结果发布到 `/mpc/debug/solver_status` 和 `/planning/local_planner_status_mpc`；正式输出和控制选择器接口不变。
- 通过跟车/停车回归后，再以目标域控 P99 耗时决定是否由 5 扩到 10 个 solver 槽位；扩容必须重新生成 solver，不可仅修改 YAML 的 `max_obstacles`。

## 6. `ld_local_decision_output_msgs` 接口影响清单

### 6.1 第一阶段不需要修改消息定义

| 功能 | 原因 | 需要的工作 |
|---|---|---|
| S-T 安全包络、前车跟车、停车栅栏 | `ObstacleInfoMsg` 已有 ID、类型、polygon、速度、航向、预测轨迹；`PathPointMsg` 已有 timestamp。 | ROS2 MPC 新增订阅/转换；若无发布者则 `local_decision` 原样转发现有数组。 |
| no-overtaking 判断 | 现有 `strict_reference_tracking`、`allow_obstacle_avoidance`、窄通道标志足够。 | ROS2 适配映射，不改消息。 |
| 速度/制动参数 | `target_speed`、`max_speed`、`max_deceleration`、`safety_buffer_dynamic` 已存在。 | 由配置与现有字段组合，不改消息。 |
| 热启动、残差、ABI、deadline、失败重试 | 纯 MPC 内部能力。 | 修改 ROS2 核心库、solver 与日志，不改消息。 |
| S 弯权重与目标点归一化补偿 | 纯 MPC 内部参数。 | 修改配置/核心库，不改消息。 |

### 6.2 建议新增 ROS2 调试/状态接口，但不应污染局部决策输入消息

建议新增独立 MPC 调试消息 `MpcDiagnosticsMsg`，或扩展仅由 MPC 发布的 `LocalPlannerStatusMsg`。不建议把求解器残差塞入 `LocalDecisionFrameMsg`。

建议字段：

- `float64 preparation_ms`、`float64 solve_ms`、`float64 validation_ms`；
- `int32 raw_nlp_status`、`int32 raw_qp_status`、`int32 qp_iterations`；
- `float64 res_stat/res_eq/res_ineq/res_comp/st_max_residual`；
- `string warmstart_mode`、`bool warm_seed_used`、`bool reduced_speed_retry_used`；
- `string st_blocking_obstacle_id`、`string st_reason`、`uint32 safety_obstacle_count`、`uint32 solver_obstacle_count`。

这不是 S-T 算法实现的前置条件；它用于验收、录包和定位问题。若扩展已有 `LocalPlannerStatusMsg`，属于 ABI 变更，所有引用该消息的包都要重新编译。

### 6.3 只有在以下目标确定时，才必须扩展 `ld_local_decision_output_msgs`

| 未来目标 | 当前消息缺口 | 建议新增消息/字段 | 原因 |
|---|---|---|---|
| 局部决策直接下发逐时刻 S-T 硬边界 | 当前只提供障碍物和一般约束，未显式给每阶段 `s_upper`。 | 新增 `StSafetyConstraintMsg`：source_id、valid、no_overtaking、stage_dt、`s_upper[]`、blocking_id、reason、stamp。 | 只有局部决策拥有通行权/路口规则且要求 MPC 原样执行时才需要。 |
| 多模态预测/概率风险进入 MPC | `PredictedTrajectoryMsg[]` 可表示多条轨迹，但无 mode_id、probability、协方差/尺寸随时间变化语义。 | 新增预测模式消息：mode_id、probability、time_from_start、pose、velocity、covariance/shape。 | 现阶段 ROS1 逻辑明确拒绝多模态；要支持才需改。 |
| 统一的障碍物时效/可信度/生命周期 | Header 和 point timestamp 存在，但缺少 tracking 状态、置信度、预测有效期、是否已清空确认。 | 给 `ObstacleInfoMsg` 增加 `tracking_state`、`confidence`、`prediction_valid_until`；或新增 `ObstacleTrackingStatusMsg`。 | 用于安全释放停车栅栏，避免仅靠缺帧即放行。 |
| 局部决策显式指定跟车目标与间距策略 | `FollowingSceneInfoMsg` 已有 lead id/distance/velocity/desired distance，但没有决策有效期、优先级、模式确认。 | 可选扩展 `valid`、`stamp`、`follow_mode`、`min_time_headway`、`standstill_gap`。 | 第一版可由 MPC 投影和 YAML 完成；多策略产品化时再加。 |

**结论：第一阶段“ROS1 S-T 跟车/停车 + 求解器稳定性”没有必须修改 `ld_local_decision_output_msgs` 的字段。** 必须先解决的是完整 `ObstacleInfoArrayMsg` 在 ROS2 中的发布/订阅链路，以及 generated solver ABI；消息扩展应放在第二阶段的“决策显式下发 S-T 边界/多模态风险”之后。

## 7. 文件级实施清单（后续编码时使用）

| 类别 | 主要文件 | 处理方式 |
|---|---|---|
| ROS2 vendor 核心 | `mpc_local_planner/vendor/mpc_planner-main/mpc_planner/*` | 选择性同步 ROS1 F01～F09，不直接复制 ROS1 CMake/launch。 |
| ROS2 solver vendor | `.../mpc_planner_solver/*`、`.../acados/Solver/*` | 从同次生成产物整体更新；加入 ABI 自检。 |
| ROS2 node | `mpc_local_planner/src/mpc_local_planner_node.cpp` | 增加 `ObstacleInfoArrayMsg` 订阅/缓存、ST 参数、输入校验、状态/可视化；保留现有 perception fallback。 |
| ROS2 build | `mpc_local_planner/CMakeLists.txt`、`package.xml` | 加入 `st_safety.cpp`、测试和必要消息依赖；不引入 roscpp。 |
| ROS2 config | `config/mpc_local_planner.yaml`、`config/planner_settings.yaml` | 增加 `st.*`、warmstart、diagnostic、输入话题配置；默认 ST 关闭。 |
| 上游可选发布适配 | `local_decision` | 若现场无 `ObstacleInfoArrayMsg` 发布话题，增加原样 relay；消息定义不变。 |
| 消息包 | `ld_local_decision_output_msgs` | P1/P2/P3 不修改；仅 P5/第二阶段按 6.2/6.3 增加诊断或显式 S-T 合约。 |
| 录包 | `planning_record_ros2_mpc.sh` | 增加/确认完整障碍物数组、MPC ST debug、诊断状态话题；不影响标准 local planner 录包。 |

## 8. 验证顺序与准入条件

1. 编译准入：ABI 检查通过；solver 参数/约束维度、C 头文件、`.so`、YAML 一致。
2. 单元测试：S-T builder、车辆/行人分类、前后方判别、预测失效、消失保持、停止栅栏、warm-start 清理。
3. 离线回放：无障碍、前车匀速、前车减速停车、静态阻断、行人横穿、后方目标、预测超时、窄道 no-overtaking。
4. 性能：目标域控统计 prepare/solve/validate P95/P99，确认 5 Hz deadline 内；未达标不扩容至 10 槽位。
5. 影子输出：MPC 只发布 `_mpc` 轨迹/状态，Foxglove 和 bag 验证 ST 栅栏、障碍物预测、失败降级。
6. 控制接管：仅在功能、性能、安全与跨版本回归均通过，并单独完成控制接口风险评审后进行；不包含在本次合并范围。

## 9. 本次不实施事项

- 不复制或修改任何 ROS1/ROS2 源码、生成 solver、配置或消息定义；
- 不改变 `local_path_planner`、控制端、selector 的运行行为；
- 不改变现有 MPC `shadow` 默认输出隔离；
- 不承诺当前 ROS1 目录的 ST 源码已可直接运行：其 generated solver ABI 仍需重新生成验证。
