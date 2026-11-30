# FSM 跟踪异常与终端捕获安全优化方案

## 1. 背景与风险

当前 FSM 把正常滚动重规划、跟踪异常恢复和终点收敛混合在同一条状态链中，存在以下问题：

1. 实际里程计与轨迹预测状态的误差只在 `planFromCurrentTraj()` 内判断。`EXEC_TRAJ` 在预测位置进入 `no_replan_thresh` 后会提前返回，终点附近可能不再检查跟踪异常。
2. 普通 `REPLAN_TRAJ` 失败时继续执行最后一条成功轨迹是合理的，但确认轨迹已经与实际飞机严重失配后，继续执行旧轨迹是不安全的。
3. 旧轨迹到期后，`traj_server` 持续发布旧轨迹末端、零速度和零加速度。实际位置离旧末端较远时，位置控制器可能沿未经重新规划的路径追赶旧末端。
4. 当前 `TERMINAL_APPROACHING` 只有 `waypoint_reached_dist` 下界，没有实际位置到任务终点的上界。旧局部轨迹末端接近任务终点时，实际飞机无论多远都可能进入 `APPROACHING`。
5. 直接进入 `GEN_NEW_TRAJ` 只改变规划状态，不会覆盖 `traj_server` 中的旧轨迹；规划失败期间仍可能执行不可信的旧指令。

## 2. 设计原则

1. 有效时变轨迹执行期间，在 `EXEC_TRAJ` 和 `REPLAN_TRAJ` 中实时检查位置、速度跟踪误差。
2. 跟踪异常超过阈值时，立即使旧轨迹失效，发布当前里程计位置的停车保持轨迹；停稳后进入 `GEN_NEW_TRAJ`。
3. `GEN_NEW_TRAJ` 重试期间继续执行停车保持轨迹，不允许回退到异常旧轨迹。
4. 终点附近设置明确的捕获范围。捕获成功后允许有限的终点滞后，不因普通跟踪误差生成极短轨迹。
5. 轨迹到期且不满足终端收敛条件时，必须先覆盖旧轨迹、停车保持，再进入 `GEN_NEW_TRAJ`。
6. 终点捕获只豁免普通动态轨迹误差；里程计、地图、碰撞、直连通道、速度、逃逸和超时保护始终有效。

## 3. 距离与参数语义

- `no_replan_thresh`：预测轨迹位置到任务终点的距离，只用于停止普通滚动重规划。
- `waypoint_reached_dist`：实际位置到任务终点的精确到点距离，默认 `0.3 m`。
- `terminal_approach_dist`：终端捕获进入距离，默认 `0.6 m`。
- `terminal_capture_exit_dist`：捕获后的逃逸距离，默认 `0.7 m`，用于边界迟滞。
- `terminal_end_tolerance`：旧局部轨迹末端与任务终点的一致性容差，默认 `0.12 m`。

必须满足：

```text
0 < waypoint_reached_dist < terminal_approach_dist
terminal_capture_exit_dist >= terminal_approach_dist
```

新增 ROS 参数：

```text
fsm/terminal_approach_dist
fsm/terminal_capture_exit_dist
```

现有 `replan_start_position_error` 和 `replan_start_velocity_error` 继续作为有效动态轨迹的位置、速度异常阈值。

## 4. 状态数据

新增：

```cpp
bool terminal_capture_active_{false};
```

含义：当前局部轨迹末端能够到达任务终点，并且实际飞机已进入终端捕获范围。

以下情况清零捕获状态：

- 接受新任务或进入下一航点；
- 成功发布新局部轨迹；
- 捕获逃逸、通道阻塞或速度异常；
- 进入异常停车；
- 任务完成、失败、取消或暂停。

捕获可以在有效轨迹执行期间实时置位，也可以在轨迹到期分类时补充置位；两种入口都必须满足捕获条件。

## 5. 有效轨迹跟踪守卫

### 5.1 适用范围

跟踪守卫只在以下条件全部成立时运行：

1. FSM 为 `EXEC_TRAJ` 或 `REPLAN_TRAJ`；
2. 存在活动任务和有效局部轨迹；
3. `terminal_phase == NONE`；
4. 局部轨迹尚未到期；
5. 尚未进入终点捕获。

`GEN_NEW_TRAJ`、`EMERGENCY_STOP`、`TERMINAL_APPROACHING` 和 `TERMINAL_SETTLING` 不再使用失效旧轨迹计算普通动态跟踪误差。

### 5.2 时间对齐

参考状态必须与里程计时间戳对齐：

```cpp
t_ref = clamp(odom_stamp - local_traj.start_time, 0, duration);
predicted_pos = position_traj.evaluate(t_ref);
predicted_vel = velocity_traj.evaluate(t_ref);
```

不能把 `ros::Time::now()` 对应的预测状态直接与较早的里程计样本比较，否则通信延迟会被误判为跟踪误差。

### 5.3 异常恢复

位置或速度误差超过有效的正阈值时：

```text
退出终点捕获并清除终端计时
→ 发布当前位置停车保持轨迹，覆盖旧轨迹
→ 进入 EMERGENCY_STOP 等待速度降低
→ 停稳且尚未精确到点：进入 GEN_NEW_TRAJ
→ 停稳且已经精确到点：进入 TERMINAL_SETTLING
```

本次实现复用现有 `callEmergencyStop(odom_pos_)`。它发布当前位置静止 B 样条，由下游闭环完成停车保持；它不是显式满足加速度和加加速度约束的前馈制动轨迹。高速工况下的严格动力学制动留作后续升级。

## 6. 实时终点捕获

轨迹尚未到期时，每个 FSM 周期判断：

```text
局部轨迹末端距任务终点 <= terminal_end_tolerance
实际位置距任务终点 <= terminal_approach_dist
实际位置到局部轨迹末端的直连采样均在地图内且无膨胀占据
实际速度不超过规划最大速度与速度误差容差之和
```

满足时置 `terminal_capture_active = true`：

- 保持 `EXEC_TRAJ`，继续执行尚未到期的当前轨迹；
- 跳过普通位置/速度跟踪误差和普通滚动重规划；
- 不提前启动 `terminal_approach_timeout`；
- 轨迹到期后再正式进入 `APPROACHING` 或 `SETTLING`。

捕获后的保持范围使用 `terminal_capture_exit_dist`。以下任一条件成立时退出捕获并停车恢复：

- 实际位置距任务终点大于退出距离；
- 实际位置到旧局部轨迹末端的直连通道被阻塞；
- 当前剩余轨迹检测到碰撞；
- 实际速度超过终端安全上限。

## 7. 轨迹到期分类

定义：

```text
d_odom = |odom_pos - end_pt|
d_local_end = |local_end_pos - end_pt|
odom_near_goal = d_odom <= waypoint_reached_dist
local_traj_reaches_goal = d_local_end <= terminal_end_tolerance
```

到期后的迁移为：

| 实际位置 | 旧局部轨迹末端 | 动作 |
|---|---|---|
| `d_odom <= waypoint_reached_dist` | 接近任务终点且直连安全 | `SETTLING`，等待低速稳定 |
| `d_odom <= waypoint_reached_dist` | 不接近任务终点或直连不安全 | 发布当前位置保持覆盖旧终点，然后 `SETTLING` |
| `waypoint_reached_dist < d_odom <= terminal_approach_dist` | 接近任务终点、直连安全且速度安全 | `APPROACHING`，保持旧轨迹末端指令 |
| `waypoint_reached_dist < d_odom <= terminal_approach_dist` | 其他情况 | 停车保持，停稳后 `GEN_NEW_TRAJ` |
| `d_odom > terminal_approach_dist` | 任意 | 停车保持，停稳后 `GEN_NEW_TRAJ` |

已经捕获时使用 `terminal_capture_exit_dist` 作为到期边界，避免 `0.6 m` 附近定位噪声造成振荡。禁止从轨迹到期状态直接裸进入 `GEN_NEW_TRAJ`。

## 8. TERMINAL_APPROACHING 保护

`APPROACHING` 不执行普通动态轨迹跟踪误差检查，而是每周期执行：

1. `d_odom <= waypoint_reached_dist`：进入 `SETTLING`；
2. `d_odom > terminal_capture_exit_dist`：停车保持后重新规划；
3. 直连通道被占据：停车保持后重新规划；
4. 速度超过终端安全上限：停车保持后重新规划；
5. 超过 `terminal_approach_timeout`：发布当前位置保持并报告任务失败；
6. 其余情况：继续保持旧局部轨迹末端指令。

## 9. 状态优先级

```text
手动暂停
→ 里程计/地图有效性
→ 待处理的新任务
→ 已进入的终端阶段处理
→ 局部轨迹到期分类
→ 实时终点捕获/退出
→ 动态轨迹跟踪误差守卫
→ 普通 EXEC/REPLAN/GEN_NEW 逻辑
```

碰撞检查独立运行，优先级高于正常规划和终点捕获。

## 10. 关键日志

```text
[TERMINAL_CAPTURE] action=ENTER|EXIT_AND_STOP ...
[TRACKING_GUARD] action=STOP_AND_REPLAN ...
[LOCAL_EXPIRED_DECISION] ... terminal_capture_limit=... direct_path_safe=...
[RECOVERY_STOP] reason=TRACKING_DIVERGED|LOCAL_EXPIRED|TERMINAL_ESCAPE ...
```

日志包含任务 ID、轨迹 ID、里程计状态、预测状态、时间对齐参考时刻、误差、实际到终点距离和相关阈值。

## 11. 验收场景

1. 正常轨迹跟踪：误差低于阈值，保持现有滚动重规划行为。
2. `EXEC_TRAJ` 或 `REPLAN_TRAJ` 中误差超限：立即覆盖旧轨迹并停车；停稳后 `GEN_NEW_TRAJ`。
3. 里程计存在允许范围内延迟：使用里程计时间戳对齐，不因延迟误触发。
4. 局部轨迹末端到达任务终点，实际位置进入 `0.3～0.6 m`：实时捕获，跳过普通误差触发，不生成极短轨迹。
5. 轨迹到期且实际位置 `<= 0.3 m`：进入 `SETTLING`。
6. 轨迹到期且实际位置在 `0.3～0.6 m`、直连和速度安全：进入 `APPROACHING`。
7. 轨迹到期且实际位置 `> 0.6 m`：覆盖旧终点、停车保持，停稳后 `GEN_NEW_TRAJ`。
8. 中途轨迹到期：不能裸进入 `GEN_NEW_TRAJ`，规划失败期间持续保持停车位置。
9. `APPROACHING` 中距离逃逸、通道阻塞、速度异常或剩余轨迹碰撞：退出捕获并停车恢复。
10. `APPROACHING` 超时：当前位置保持并报告任务失败。
11. 捕获边界附近有小幅定位噪声：通过 `0.6/0.7 m` 迟滞避免振荡。

## 12. 非目标与后续工作

本次不修改 EGO 优化器、全局轨迹生成器、任务接口和 B 样条消息格式。显式满足动力学约束的制动轨迹、飞控侧跟踪误差二次保护和独立故障诊断状态可在后续版本继续完善。
