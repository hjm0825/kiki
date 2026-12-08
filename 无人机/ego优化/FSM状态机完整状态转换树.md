# EGOReplanFSM 完整状态转换树（按当前代码实现）

## 1. 文档范围

本文按当前 `ego_replan_fsm.cpp` 的真实执行顺序，梳理以下全部入口和分支：

- 10 ms 主状态机定时器 `execFSMCallback()`；
- 50 ms 轨迹碰撞检查定时器 `checkCollisionCallback()`；
- 新目标、暂停、恢复、取消等外部事件；
- 6 个主状态：`INIT`、`WAIT_TARGET`、`GEN_NEW_TRAJ`、`REPLAN_TRAJ`、`EXEC_TRAJ`、`EMERGENCY_STOP`；
- `EXEC_TRAJ` 内部的终端子阶段：`NONE`、`APPROACHING`、`SETTLING`；
- 普通跟踪误差保护、终端捕获、轨迹到期、任务完成及失败。

这里描述的是“当前代码实际上会怎样运行”，不是抽象设计草图。树中的“保持”表示本周期不切换主状态；`TERMINAL_APPROACHING` 和 `TERMINAL_SETTLING` 是终端子阶段，不是第 7、8 个主状态。

## 2. 关键量与边界

- `d_goal = |odom_pos - end_pt|`：实际里程计位置到当前任务终点的距离。
- `d_local_end = |local_traj_end - end_pt|`：当前局部轨迹末端到任务终点的距离。
- `e_pos = |odom_pos - trajectory_position(t_odom)|`：按里程计时间戳对齐后的跟踪位置误差。
- `e_vel = |odom_vel - trajectory_velocity(t_odom)|`：按里程计时间戳对齐后的跟踪速度误差。
- “局部轨迹到达任务终点”：`d_local_end <= terminal_end_tolerance`。
- “直达路径安全”：从当前里程计位置到局部轨迹末端的直线采样均在地图内，且均不在膨胀障碍物中。
- “终端速度安全”：`|odom_vel| <= max_vel + max(0, replan_start_velocity_error)`；若该上限非法或不大于 0，代码会放行该检查。
- 轨迹到期边界：`elapsed > duration - 0.01 s`。
- 到点距离边界：`d_goal <= waypoint_reached_dist`。
- 终端捕获进入边界：未捕获时 `d_goal <= terminal_approach_dist`。
- 终端捕获退出边界：已捕获时允许放宽到 `d_goal <= terminal_capture_exit_dist`，形成滞回。

当前常用配置中：

| 含义 | 参数 | `advanced_param.xml` | `run_with_external_map.launch` 默认入口 |
|---|---|---:|---:|
| 普通跟踪位置误差阈值 | `replan_start_position_error` | 0.5 m | 0.5 m |
| 普通跟踪速度误差阈值 | `replan_start_velocity_error` | 0.5 m/s | 0.5 m/s |
| 到点距离 | `waypoint_reached_dist` | 0.3 m | 继承 0.3 m |
| 到点速度 | `waypoint_stop_vel` | 0.2 m/s | 继承 0.2 m/s |
| 到点持续时间 | `waypoint_hold_time` | 0.3 s | 继承 0.3 s |
| 终端捕获进入距离 | `terminal_approach_dist` | 0.6 m | **1.0 m** |
| 终端捕获退出距离 | `terminal_capture_exit_dist` | 0.7 m | **1.1 m** |
| 局部末端匹配终点容差 | `terminal_end_tolerance` | 0.12 m | 0.12 m |
| 终端接近超时 | `terminal_approach_timeout` | 15 s | 15 s |
| 停稳等待超时 | `waypoint_stop_timeout` | 5 s | 继承 5 s |
| `GEN_NEW_TRAJ` 最大重试时间 | `max_gen_new_traj_retry_time` | 10 s | **15 s** |

因此，下面树中用“0.3 / 0.6 / 0.7”表示参数语义时，应理解为相应参数，而不是所有 launch 下都固定为这些数值。

## 3. 从顶层到全部分支的主树

```text
EGOReplanFSM 启动
│
├─ 初始化全部标志与计时器
│    ├─ 主状态 = INIT
│    ├─ terminal_phase = NONE
│    ├─ terminal_capture_active = false
│    └─ 启动两个周期入口
│         ├─ 每 10 ms：主 FSM
│         └─ 每 50 ms：碰撞安全检查（见第 7 节）
│
├─ PRESET_TARGET 模式
│    ├─ 等待接收到里程计
│    ├─ 全局轨迹规划成功
│    │    → have_target = true
│    │    → have_new_target = true
│    │    → INIT → GEN_NEW_TRAJ
│    └─ 全局轨迹规划失败
│         → 保持 INIT
│
└─ 每个 10 ms 主 FSM 周期
     │
     ├─ [最高优先级] 是否人工暂停？
     │    │
     │    ├─ 是
     │    │    ├─ 当前不是 EMERGENCY_STOP
     │    │    │    → 任意主状态 → EMERGENCY_STOP
     │    │    ├─ 有已接收里程计且本次暂停尚未发停车轨迹
     │    │    │    → 在最后接受的里程计位置发布静态停车轨迹一次
     │    │    ├─ 没有已接收里程计
     │    │    │    → 只保持暂停锁存，暂时无法发布停车轨迹
     │    │    └─ 本周期立即返回
     │    │         → 不检查地图
     │    │         → 不处理待执行新任务
     │    │         → 不进入任何状态内部逻辑
     │    │         → 一直保持 EMERGENCY_STOP，直到恢复或取消
     │    │
     │    └─ 否
     │         → 继续
     │
     ├─ [第二优先级] 里程计和地图是否有效？
     │    │
     │    ├─ 无效
     │    │    ├─ 当前为 GEN_NEW_TRAJ / REPLAN_TRAJ / EXEC_TRAJ
     │    │    │    → 清除终端捕获与终端阶段
     │    │    │    → 设置需要发布停车轨迹
     │    │    │    → 当前状态 → EMERGENCY_STOP
     │    │    │    → 同周期进入 EMERGENCY_STOP 分支发布停车轨迹
     │    │    ├─ 当前为 INIT / WAIT_TARGET
     │    │    │    → 本周期返回，保持原状态
     │    │    └─ 当前已为 EMERGENCY_STOP
     │    │         → 继续进入 EMERGENCY_STOP 分支
     │    │              └─ 但地图无效，不允许退出急停状态
     │    │
     │    └─ 有效
     │         → 继续
     │
     ├─ [第三优先级] 是否存在待处理的新任务？
     │    │
     │    ├─ 否
     │    │    → 直接分派当前主状态
     │    │
     │    └─ 是
     │         ├─ 若已有活动任务
     │         │    → 旧任务发布 REPLACED
     │         ├─ 待处理任务替换为活动任务
     │         ├─ 按任务模式规划全局轨迹
     │         │    ├─ STOP_AT_WAYPOINT
     │         │    │    → 只规划到当前 waypoint，并要求末端速度为 0
     │         │    └─ CRUISE
     │         │         → 一次规划经过全部 waypoint，任务终点为最后一点
     │         ├─ 全局规划失败
     │         │    → 新任务发布 FAILED
     │         │    → 清空活动任务
     │         │    ├─ 原状态为 GEN_NEW_TRAJ / REPLAN_TRAJ / EXEC_TRAJ
     │         │    │    → WAIT_TARGET
     │         │    ├─ 原状态为 INIT
     │         │    │    → 保持 INIT
     │         │    └─ 原状态为 EMERGENCY_STOP
     │         │         → 保持 EMERGENCY_STOP
     │         └─ 全局规划成功
     │              → trigger = true，have_target = true，have_new_target = true
     │              → 清除终端捕获，发布 EXECUTING
     │              ├─ 原状态为 INIT
     │              │    → 先保持 INIT
     │              │    → 同周期 INIT → WAIT_TARGET
     │              │    → 后续周期 WAIT_TARGET → GEN_NEW_TRAJ
     │              ├─ 原状态为 EMERGENCY_STOP
     │              │    → 保持 EMERGENCY_STOP
     │              │    → 必须先满足急停退出条件，再去 GEN_NEW_TRAJ
     │              └─ 原状态为 WAIT_TARGET / GEN_NEW_TRAJ /
     │                   REPLAN_TRAJ / EXEC_TRAJ
     │                   → GEN_NEW_TRAJ
     │                   → 同周期执行 GEN_NEW_TRAJ 分支
     │
     └─ [第四优先级] 按当前主状态分派
          │
          ├─ INIT
          │    ├─ 里程计无效
          │    │    → 保持 INIT
          │    ├─ 里程计有效，但 trigger = false
          │    │    → 保持 INIT，等待目标
          │    └─ 里程计有效，且 trigger = true
          │         → INIT → WAIT_TARGET
          │
          ├─ WAIT_TARGET
          │    ├─ have_target = false
          │    │    → 保持 WAIT_TARGET
          │    └─ have_target = true
          │         → WAIT_TARGET → GEN_NEW_TRAJ
          │
          ├─ GEN_NEW_TRAJ
          │    ├─ 每次都以当前实际里程计为规划起点
          │    │    ├─ start_pos = odom_pos
          │    │    ├─ start_vel = odom_vel
          │    │    └─ start_acc = 0
          │    ├─ 本次为进入该状态后的首次调用
          │    │    → 使用普通多项式初始化，不随机化
          │    ├─ 连续重试调用
          │    │    → 使用随机多项式初始化
          │    └─ 生成局部轨迹
          │         ├─ 成功
          │         │    → 发布新 B-spline
          │         │    → 清零失败次数和重试计时
          │         │    → GEN_NEW_TRAJ → EXEC_TRAJ
          │         └─ 失败
          │              ├─ 最大重试时间 <= 0
          │              │    → 不启用超时限制
          │              │    → GEN_NEW_TRAJ → GEN_NEW_TRAJ，无限重试
          │              ├─ 尚未达到最大重试时间
          │              │    → GEN_NEW_TRAJ → GEN_NEW_TRAJ
          │              └─ 达到最大重试时间
          │                   → 在当前里程计位置发布静态停车轨迹
          │                   → GEN_NEW_TRAJ → EMERGENCY_STOP
          │                   → 活动任务发布 FAILED 并被清空
          │                   → 停稳且地图恢复有效后
          │                        → EMERGENCY_STOP → WAIT_TARGET
          │
          ├─ REPLAN_TRAJ
          │    │
          │    ├─ terminal_phase != NONE
          │    │    → 执行“终端阶段树”（第 6 节）
          │    │
          │    ├─ terminal_phase == NONE，先判断局部轨迹是否到期
          │    │    ├─ 已到期
          │    │    │    → 执行“轨迹到期树”（第 5 节）
          │    │    └─ 未到期
          │    │         → 继续
          │    │
          │    ├─ 执行“活动轨迹顶层安全树”（第 4 节）
          │    │    ├─ 已触发恢复停车
          │    │    │    → REPLAN_TRAJ → EMERGENCY_STOP，本周期结束
          │    │    └─ 未触发恢复停车
          │    │         → 继续
          │    │
          │    ├─ terminal_capture_active = true
          │    │    → 不再进行普通重规划
          │    │    → REPLAN_TRAJ → EXEC_TRAJ
          │    │
          │    └─ terminal_capture_active = false
          │         → 从当前轨迹尝试重规划
          │         ├─ 跟踪误差在阈值内
          │         │    → 首先尝试以预测状态续接
          │         │    → 失败后依次退化为：实际里程计普通初始化、随机初始化
          │         ├─ 跟踪误差超阈值
          │         │    → `planFromCurrentTraj()` 内仍有“改用里程计起点”的旧兜底
          │         │      但正常情况下已被上层安全树提前截获并停车
          │         ├─ 任一规划策略成功
          │         │    → 发布新轨迹
          │         │    → REPLAN_TRAJ → EXEC_TRAJ
          │         └─ 全部失败
          │              → REPLAN_TRAJ → REPLAN_TRAJ
          │              → 轨迹服务器继续执行上一条已发布轨迹
          │              → 下一周期仍先做轨迹到期和顶层安全检查
          │
          ├─ EXEC_TRAJ
          │    │
          │    ├─ terminal_phase != NONE
          │    │    → 执行“终端阶段树”（第 6 节）
          │    │    → 不执行普通跟踪误差检查和普通滚动重规划
          │    │
          │    ├─ terminal_phase == NONE，先判断局部轨迹是否到期
          │    │    ├─ 已到期
          │    │    │    → 执行“轨迹到期树”（第 5 节）
          │    │    └─ 未到期
          │    │         → 继续
          │    │
          │    ├─ 执行“活动轨迹顶层安全树”（第 4 节）
          │    │    ├─ 已触发恢复停车
          │    │    │    → EXEC_TRAJ → EMERGENCY_STOP，本周期结束
          │    │    └─ 未触发恢复停车
          │    │         → 继续
          │    │
          │    ├─ terminal_capture_active = true
          │    │    → 保持 EXEC_TRAJ
          │    │    → 不做普通跟踪误差保护后的滚动重规划
          │    │    → 继续执行当前已发布轨迹，等待其到期
          │    │
          │    └─ terminal_capture_active = false
          │         → 普通滚动重规划判定
          │         ├─ 预测位置到任务终点 < thresh_no_replan
          │         │    → 保持 EXEC_TRAJ，不重规划
          │         ├─ 否则，预测位置离局部轨迹起点 < thresh_replan
          │         │    → 保持 EXEC_TRAJ，不重规划
          │         └─ 两者都不满足
          │              → EXEC_TRAJ → REPLAN_TRAJ
          │
          └─ EMERGENCY_STOP
               │
               ├─ 人工暂停仍锁存
               │    → 已在顶层返回，保持 EMERGENCY_STOP
               │
               ├─ flag_escape_emergency = true
               │    → 在当前/最后接受的里程计位置发布静态停车轨迹
               │    → 本周期末将该标志清零
               │    → 保持 EMERGENCY_STOP
               │
               └─ flag_escape_emergency = false
                    ├─ 地图无效
                    │    → 保持 EMERGENCY_STOP
                    ├─ 地图有效，但 |odom_vel| >= waypoint_stop_vel
                    │    → 尚未判定停稳
                    │    → 保持 EMERGENCY_STOP
                    └─ 地图有效，且 |odom_vel| < waypoint_stop_vel
                         ├─ 没有活动目标或活动 waypoint 为空
                         │    → EMERGENCY_STOP → WAIT_TARGET
                         └─ 仍有活动目标
                              ├─ d_goal <= waypoint_reached_dist
                              │    → 清除旧终端记录
                              │    → 进入 TERMINAL_SETTLING 子阶段
                              │    → EMERGENCY_STOP → EXEC_TRAJ
                              └─ d_goal > waypoint_reached_dist
                                   → 清除旧终端记录
                                   → EMERGENCY_STOP → GEN_NEW_TRAJ
                                   → 下一次规划从当前实际里程计开始
```

## 4. 活动轨迹顶层安全树

该树由 `EXEC_TRAJ`、`REPLAN_TRAJ` 的主循环调用，也会由 50 ms 安全定时器调用。它只处理尚未到期且尚未进入 `APPROACHING/SETTLING` 的活动轨迹。

```text
活动轨迹安全检查
│
├─ 不具备检查前提
│    ├─ terminal_phase != NONE
│    ├─ 无活动 waypoint / 无目标
│    ├─ 无有效里程计时间戳
│    ├─ 局部轨迹起始时间或时长非法
│    └─ 已进入到期边界
│         → 本函数不处理，交给对应上层分支
│
└─ 具备检查前提
     │
     ├─ 先做终端捕获判定（优先于普通跟踪误差）
     │    │
     │    ├─ 局部轨迹末端在任务终点容差内
     │    │  且实际位置在捕获距离内
     │    │  且实际位置到局部末端的直达路径安全
     │    │  且实际速度不超过终端速度上限
     │    │    ├─ 原来尚未捕获
     │    │    │    → terminal_capture_active = true
     │    │    │    → 进入终端捕获区
     │    │    └─ 原来已经捕获
     │    │         → 继续保持捕获
     │    │
     │    │    共同结果：
     │    │    → 跳过本周期普通 e_pos / e_vel 异常处理
     │    │    → 主状态通常保持/回到 EXEC_TRAJ
     │    │    → 继续执行当前轨迹直到到期
     │    │
     │    ├─ 当前不满足捕获条件，且之前已经捕获
     │    │    ├─ 可能原因：距离越过退出半径
     │    │    ├─ 可能原因：局部末端不再匹配任务终点
     │    │    ├─ 可能原因：直达路径被阻挡
     │    │    └─ 可能原因：实际速度超出终端速度上限
     │    │         → 退出捕获
     │    │         → 立即在当前里程计位置发布静态停车轨迹
     │    │         → EXEC_TRAJ / REPLAN_TRAJ → EMERGENCY_STOP
     │    │         → 停稳后按 EMERGENCY_STOP 树重新判断
     │    │              ├─ 已在 0.3 m 内 → SETTLING
     │    │              └─ 仍在 0.3 m 外 → GEN_NEW_TRAJ
     │    │
     │    └─ 当前不满足捕获条件，且之前也未捕获
     │         → 继续做普通跟踪误差检查
     │
     └─ 普通跟踪误差检查
          ├─ e_pos 未超位置阈值，且 e_vel 未超速度阈值
          │    → 安全检查通过，返回原主状态继续后续逻辑
          └─ e_pos 或 e_vel 任一个超过已启用的阈值
               → 认为当前轨迹不再可信
               → 不直接 GEN_NEW_TRAJ
               → 立即用当前里程计位置发布静态停车轨迹
               → 清除终端捕获和旧重试记录
               → 标记下一条轨迹必须从新目标方式初始化
               → EXEC_TRAJ / REPLAN_TRAJ → EMERGENCY_STOP
               → 停稳后
                    ├─ 实际已在终点 0.3 m 内
                    │    → EXEC_TRAJ + TERMINAL_SETTLING
                    └─ 实际仍在终点 0.3 m 外
                         → GEN_NEW_TRAJ
```

需要特别注意：代码的捕获进入条件使用“局部轨迹末端接近任务终点 + 实际位置进入捕获半径”，`predicted_to_goal` 当前只用于日志，不参与布尔判定。

## 5. 局部轨迹到期树

`EXEC_TRAJ` 和 `REPLAN_TRAJ` 共用同一套到期分类。它先于活动轨迹跟踪误差检查执行，所以轨迹到期后不再计算“实际位置相对旧轨迹时刻点”的普通跟踪误差，而是直接按实际位置、任务终点、旧局部轨迹末端、安全性四类信息做终端分类。

```text
局部轨迹已到期
│
├─ d_goal <= waypoint_reached_dist（通常 <= 0.3 m）
│    │
│    ├─ 局部轨迹末端到达任务终点，且直达路径安全
│    │    → 不重规划极短轨迹
│    │    → 直接进入 TERMINAL_SETTLING
│    │    → 若原状态是 REPLAN_TRAJ，则切换到 EXEC_TRAJ
│    │    → 等待“位置 + 速度 + 持续时间”完成条件
│    │
│    └─ 局部轨迹末端没有到达任务终点，或直达路径不安全
│         → 不能继续保持错误/不可信的旧轨迹末端
│         → 在当前里程计位置发布终端静态保持轨迹
│         ├─ 发布成功
│         │    → 进入 TERMINAL_SETTLING
│         │    → 主状态统一为 EXEC_TRAJ
│         └─ 发布失败（当前 `callEmergencyStop()` 实现总是返回 true，
│              此分支属于防御性路径）
│              → 活动任务 FAILED
│              → EXEC_TRAJ / REPLAN_TRAJ → WAIT_TARGET
│
└─ d_goal > waypoint_reached_dist（通常 > 0.3 m）
     │
     ├─ 局部轨迹末端到达任务终点
     │  且 d_goal <= 当前捕获上限
     │  且直达路径安全
     │  且终端速度安全
     │    → 进入 TERMINAL_APPROACHING
     │    → 主状态统一为 EXEC_TRAJ
     │    → 不规划极短轨迹
     │    → 轨迹服务器继续保持旧轨迹终点
     │    → 允许无人机完成有限距离的终端收敛
     │
     └─ 上述任一条件不满足
          ├─ 局部轨迹末端根本没到任务终点
          │    → 分类为 MID_ROUTE_EXPIRED
          └─ 局部轨迹末端虽在任务终点，但距离 / 路径 / 速度不满足
               → 分类为 TERMINAL_CAPTURE_REJECTED

          共同结果：
          → 不允许继续长距离追逐旧轨迹终点
          → 立即在当前里程计位置发布静态停车轨迹
          → EXEC_TRAJ / REPLAN_TRAJ → EMERGENCY_STOP
          → 停稳后若仍在 0.3 m 外 → GEN_NEW_TRAJ
```

边界归属是明确的：

- `d_goal <= 0.3 m` 属于 `SETTLING`；
- `0.3 m < d_goal <= terminal_approach_dist` 才属于首次 `APPROACHING` 候选；
- 已经捕获后，可暂时放宽到 `terminal_capture_exit_dist`；
- 大于退出距离，或者路径/速度不安全，都会先停车，再考虑 `GEN_NEW_TRAJ`。

## 6. 终端阶段树

### 6.1 `TERMINAL_APPROACHING`

```text
EXEC_TRAJ + TERMINAL_APPROACHING
│
├─ d_goal <= waypoint_reached_dist
│    → APPROACHING → SETTLING
│    → 同周期继续执行 SETTLING 条件判断
│
└─ d_goal > waypoint_reached_dist
     │
     ├─ d_goal > terminal_capture_exit_dist
     │  或直达路径不安全
     │  或实际速度超过终端速度上限
     │    → 终端捕获失效
     │    → 在当前里程计位置发布静态停车轨迹
     │    → EXEC_TRAJ → EMERGENCY_STOP
     │    → 停稳后通常进入 GEN_NEW_TRAJ
     │
     └─ 捕获仍然有效
          ├─ APPROACHING 持续时间 <= terminal_approach_timeout
          │    → 保持 EXEC_TRAJ + APPROACHING
          │    → 不做普通轨迹跟踪误差检查
          │    → 继续依靠旧轨迹终点进行终端收敛
          └─ APPROACHING 持续时间 > terminal_approach_timeout
               → 在当前里程计位置发布静态保持轨迹
               → 活动任务发布 FAILED 并清空
               → EXEC_TRAJ → WAIT_TARGET
```

### 6.2 `TERMINAL_SETTLING`

```text
EXEC_TRAJ + TERMINAL_SETTLING
│
├─ d_goal <= waypoint_reached_dist
│  且 |odom_vel| <= waypoint_stop_vel
│    ├─ 首次同时满足
│    │    → 启动连续保持计时
│    ├─ 连续保持时间 < waypoint_hold_time
│    │    → 保持 EXEC_TRAJ + SETTLING
│    └─ 连续保持时间 >= waypoint_hold_time
│         → 发布 WAYPOINT_REACHED
│         ├─ STOP_AT_WAYPOINT 且后面还有 waypoint
│         │    → current_wp 加 1
│         │    → 从当前里程计位置规划下一段全局轨迹
│         │    ├─ 成功
│         │    │    → 发布 EXECUTING
│         │    │    → EXEC_TRAJ → GEN_NEW_TRAJ
│         │    └─ 失败
│         │         → 活动任务 FAILED
│         │         → EXEC_TRAJ → WAIT_TARGET
│         └─ CRUISE，或 STOP_AT_WAYPOINT 已到最后一点
│              → 活动任务 COMPLETED
│              → EXEC_TRAJ → WAIT_TARGET
│
├─ 位置或速度任一不满足
│    → 清零连续保持计时
│    → 保持 EXEC_TRAJ + SETTLING
│
└─ 从进入 SETTLING 起等待时间 > waypoint_stop_timeout
     → 活动任务 FAILED
     → EXEC_TRAJ → WAIT_TARGET
```

当前代码在 `SETTLING` 中不再执行普通跟踪误差保护，也没有像 `APPROACHING` 那样单独检查“越过终端退出半径 / 直达路径变为不安全 / 速度异常”。若位置或速度不满足，它只会重置保持计时，并最终依靠 `waypoint_stop_timeout` 失败退出。这是当前实现必须了解的实际边界。

## 7. 50 ms 碰撞安全定时器的旁路树

此定时器可以在两个主 FSM 周期之间直接改变状态，因此属于主树之外必须纳入的状态转换入口。

```text
每 50 ms：checkCollisionCallback
│
├─ 人工暂停中，或当前为 EMERGENCY_STOP
│    → 不检查，保持当前状态
│
├─ 里程计 / 地图无效，或里程计不在地图内
│    → 本定时器不处理
│    → 由 10 ms 主 FSM 顶层处理无效数据
│
├─ 当前为 WAIT_TARGET，或没有可用局部轨迹
│    → 不检查，保持当前状态
│
└─ 允许检查
     │
     ├─ 当前为 EXEC_TRAJ / REPLAN_TRAJ
     │    → 先运行第 4 节“活动轨迹顶层安全树”
     │    └─ 若跟踪异常或捕获失效
     │         → 立即停车并进入 EMERGENCY_STOP，本次碰撞扫描结束
     │
     └─ 扫描当前轨迹未来采样点
          ├─ 未发现膨胀障碍物
          │    → 不改变主状态
          │
          └─ 发现碰撞点
               ├─ terminal_capture_active = true
               │    → 不允许在捕获阶段继续冒险重规划
               │    → 立即在当前里程计位置发布停车轨迹
               │    → 当前状态 → EMERGENCY_STOP
               │
               └─ terminal_capture_active = false
                    ├─ 碰撞点已经进入制动时间包络
                    │  或进入制动距离包络
                    │    → 当前状态 → EMERGENCY_STOP
                    │    → 由主 FSM 发布停车轨迹
                    │
                    └─ 碰撞点尚在制动包络之外
                         → 抢先尝试从当前轨迹重规划
                         ├─ 成功
                         │    → 发布新轨迹
                         │    → 当前状态 → EXEC_TRAJ
                         └─ 失败
                              → 当前状态 → REPLAN_TRAJ
                              → 下一周期继续重规划，并继续受顶层安全树保护
```

扫描范围还有一个实现细节：若当前执行时间尚在轨迹前 2/3，则只扫描到 2/3；若已经越过 2/3，则扫描到轨迹末端。

代码只显式排除了 `WAIT_TARGET` 和 `EMERGENCY_STOP`。因此只要旧 `local_data` 仍有效，安全定时器理论上也可能在 `GEN_NEW_TRAJ` 中扫描旧轨迹，并把状态改为 `EMERGENCY_STOP`、`EXEC_TRAJ` 或 `REPLAN_TRAJ`；这不是主流程的常规路径，但属于当前代码可达的旁路。

## 8. 外部事件树

```text
外部事件
│
├─ /planning/set_target 服务
│    ├─ 模式、数量、里程计、地图、坐标系、数值或高度校验失败
│    │    → 拒绝请求，不改变状态
│    └─ 校验成功
│         → 新任务进入 pending
│         → 等下一个“地图有效”的 10 ms 主周期处理
│
├─ /waypoint_generator/waypoints 旧 topic
│    ├─ 空路径或校验失败
│    │    → 不改变状态
│    └─ 校验成功
│         → 只取第一个 pose
│         → 作为 STOP_AT_WAYPOINT 任务进入 pending
│
├─ /planning/set_pause(true)
│    ├─ 已暂停
│    │    → 幂等返回，保持 EMERGENCY_STOP
│    └─ 尚未暂停
│         → 锁存人工暂停
│         → 有里程计时立即发布当前点静态停车轨迹
│         → 任意非 EMERGENCY_STOP 状态 → EMERGENCY_STOP
│
├─ /planning/set_pause(false)
│    ├─ 原本未暂停
│    │    → 幂等返回，不改变状态
│    └─ 原本已暂停
│         → 只解除暂停锁存，不直接切换状态
│         → 仍保持 EMERGENCY_STOP
│         → 后续由 EMERGENCY_STOP 的地图、速度、目标条件决定
│              ├─ 无目标 → WAIT_TARGET
│              ├─ 有目标且已在 0.3 m 内 → EXEC_TRAJ + SETTLING
│              └─ 有目标且仍在 0.3 m 外 → GEN_NEW_TRAJ
│
├─ /planning/cancel
│    ├─ 有里程计
│    │    → 在当前里程计位置发布静态停车轨迹
│    ├─ 有活动任务
│    │    → 发布 FAILED（外部取消）
│    ├─ 清空 pending、active、target、trigger、暂停和终端状态
│    └─ 主状态处理
│         ├─ 原状态为 INIT
│         │    → 保持 INIT
│         ├─ 原状态为 WAIT_TARGET
│         │    → 保持 WAIT_TARGET
│         └─ 原状态为 GEN_NEW_TRAJ / REPLAN_TRAJ /
│              EXEC_TRAJ / EMERGENCY_STOP
│              → WAIT_TARGET
│
└─ 新里程计消息
     ├─ 时间戳为 0、乱序、过旧/过新、坐标系不符、数值非法、
     │  四元数非法
     │    → 拒绝该消息，本回调不直接切换状态
     │    → 若旧里程计随后超时，由主 FSM 顶层进入 EMERGENCY_STOP
     └─ 合法
          → 更新实际位置、速度、姿态和时间戳
          → 本回调本身不切换状态
```

## 9. 六个主状态的直接转换清单

下面用于反查是否遗漏主状态边。括号内是典型触发源。

```text
INIT
├─ → INIT              无里程计 / 无 trigger / 新任务全局规划失败 / cancel
├─ → WAIT_TARGET       trigger 已置位
├─ → GEN_NEW_TRAJ      PRESET_TARGET 全局规划成功
└─ → EMERGENCY_STOP    人工暂停

WAIT_TARGET
├─ → WAIT_TARGET       无活动目标 / cancel / 数据无效时等待
├─ → GEN_NEW_TRAJ      有活动目标，或有效新任务被激活
└─ → EMERGENCY_STOP    人工暂停

GEN_NEW_TRAJ
├─ → GEN_NEW_TRAJ      局部规划失败但未超时 / 新任务替换后继续生成
├─ → EXEC_TRAJ         局部规划成功；安全定时器旁路重规划成功
├─ → REPLAN_TRAJ       安全定时器旁路重规划失败
├─ → EMERGENCY_STOP    重试超时 / 数据无效 / 人工暂停 / 碰撞进入制动包络
└─ → WAIT_TARGET       cancel / 新任务全局规划失败

REPLAN_TRAJ
├─ → REPLAN_TRAJ       重规划失败
├─ → EXEC_TRAJ         重规划成功 / 进入终端捕获 / 进入终端阶段
├─ → GEN_NEW_TRAJ      新任务替换
├─ → EMERGENCY_STOP    跟踪异常 / 捕获失效 / 轨迹到期不可信 /
│                      数据无效 / 人工暂停 / 紧迫碰撞
└─ → WAIT_TARGET       任务完成或失败 / cancel / 新任务全局规划失败

EXEC_TRAJ
├─ → EXEC_TRAJ         正常执行 / 捕获中 / APPROACHING / SETTLING /
│                      新局部轨迹生成成功
├─ → REPLAN_TRAJ       达到普通滚动重规划条件 / 非紧迫碰撞且抢先重规划失败
├─ → GEN_NEW_TRAJ      新任务替换 / 多 waypoint 任务进入下一停点
├─ → EMERGENCY_STOP    跟踪异常 / 捕获失效 / 轨迹到期不可信 /
│                      数据无效 / 人工暂停 / 紧迫碰撞
└─ → WAIT_TARGET       任务完成、终端超时失败、下一 waypoint 全局规划失败、cancel

EMERGENCY_STOP
├─ → EMERGENCY_STOP    仍暂停 / 地图无效 / 尚未停稳 / 首次发布停车轨迹
├─ → WAIT_TARGET       停稳且无活动目标 / cancel
├─ → GEN_NEW_TRAJ      停稳、有目标、实际位置仍在到点距离之外
└─ → EXEC_TRAJ         停稳、有目标、实际位置已在到点距离内，进入 SETTLING
```

## 10. 三条核心安全结论

1. `EXEC_TRAJ` 和 `REPLAN_TRAJ` 都执行同一个活动轨迹安全检查。未进入终端捕获时，位置或速度跟踪误差任一异常，都会先发布当前点静态停车轨迹并进入 `EMERGENCY_STOP`，停稳后才会 `GEN_NEW_TRAJ`。

2. 局部轨迹到期时，不再盲目保持旧终点：实际位置在捕获范围外、旧局部末端不在任务终点、直达路径不安全或终端速度不安全，都会走“先停车，再重新生成”的恢复链路。

3. 终端捕获优先于普通跟踪误差。捕获有效时允许有限纵向滞后；捕获失效则立即停车。不过当前 `SETTLING` 子阶段只有完成条件和超时条件，没有独立的距离逃逸、路径变化及速度异常保护，这一点不能与 `APPROACHING` 的保护能力混为一谈。

## 11. “停车”的准确含义

本文中的“停车/制动保持”对应当前 `callEmergencyStop(odom_pos)`：规划器发布一条控制点固定在当前里程计位置的静态 B-spline。它表达的是“立即切换到当前位置保持指令”，并不是根据当前速度和最大加速度生成一条显式、动力学连续的刹车轨迹。碰撞分支虽然用制动时间和制动距离判断是否必须急停，但最终发布的仍是这条静态保持轨迹。
