# MPC 与局部决策结合使用经验总结

## 1. 核心结论

MPC 通常不应该单独承担完整的局部行为决策。

更合理的分工是：

```text
局部决策层：决定当前应该减速、停车、让行、左绕、右绕、保持车道还是回到参考线
MPC 轨迹优化层：在给定决策意图、参考速度、局部目标点和障碍物约束下，生成连续可执行轨迹
```

可以简单理解为：

```text
局部决策负责“意图”
MPC 负责“怎么平滑、可控、安全地执行这个意图”
```

如果只依赖 MPC 的代价函数和障碍物约束，容易出现以下问题：

- 动态障碍物横穿时，MPC 可能尝试抢行或贴着障碍物通过。
- 静态障碍物堵路时，车辆可能一直逼近障碍物，而不是提前停车。
- 连续绕障时，轨迹可能在左绕和右绕之间反复切换。
- 窄通道场景中，若目标点和速度给得过激，轨迹可能甩出通道。
- 已经生成绕障路径，但车辆局部状态或目标策略不一致时，车辆可能不动或反复震荡。

## 2. 推荐系统架构

建议采用如下结构：

```text
感知/障碍物预测
        ↓
局部决策层
        ↓
MPC 参数生成
        ↓
MPC 轨迹优化
        ↓
控制执行
```

其中局部决策层输出给 MPC 的内容可以包括：

```cpp
struct LocalDecisionOutput
{
    double reference_velocity;
    Eigen::Vector2d local_goal;
    double obstacle_safety_margin;
    bool need_stop;
    bool need_yield;
    AvoidDirection avoid_direction;
    bool hold_decision;
};
```

MPC 不再自己猜“应该停车还是绕行”，而是在局部决策给出的意图下做最优轨迹。

## 3. 动态障碍物场景

动态障碍物场景中，MPC 需要结合局部决策判断是否让行。

典型判断条件：

```text
障碍物是否进入本车通道
障碍物预测轨迹是否与本车参考线相交
TTC 是否小于阈值
本车是否有足够空间绕行
```

局部决策可以给 MPC 不同策略：

```text
正常通过：reference_velocity = 正常目标速度
减速观察：reference_velocity = 低速
停车让行：reference_velocity = 0，local_goal 设置到障碍物前方停车点
绕行通过：local_goal 或参考线向左/右偏置
```

工程上不建议只把动态障碍物作为普通圆形约束丢给 MPC。因为这种方式只表达了“不能碰撞”，没有表达“应该让行”或“应该抢在障碍物前通过”。

## 4. 静态堵路场景

静态障碍物完全堵路时，MPC 如果目标点仍在障碍物后方，就会持续尝试接近目标，导致车辆圆形包络贴近障碍物。

推荐做法是局部决策提前生成停车点：

```text
stop_s = obstacle_s - obstacle_radius - ego_radius - safety_distance
```

然后给 MPC：

```text
local_goal = stop_point
reference_velocity = 0 或随距离递减
obstacle_radius = 原始半径 + 安全膨胀
```

这样车辆会在障碍物前方指定安全距离内停下，而不是靠碰撞约束被动逼停。

## 5. 连续绕障场景

连续绕障时，局部决策尤其重要。

如果每一帧都让 MPC 自己重新选择绕行方向，可能出现：

```text
上一帧左绕
下一帧右绕
再下一帧又左绕
```

这种行为会造成轨迹抖动，车辆执行层也会不稳定。

推荐增加绕行方向保持机制：

```text
AVOID_LEFT
AVOID_RIGHT
```

一旦局部决策选择了左绕或右绕，就保持一段时间或一段距离，直到满足退出条件。

退出条件可以是：

```text
车辆已经越过障碍物
与障碍物纵向距离大于阈值
回到参考线附近
前方通道恢复可行
绕行方向不再安全
```

这样可以避免绕障方向频繁切换。

## 6. 推荐局部决策状态机

可以设计一个简单状态机：

```text
KEEP_PATH        正常跟随参考线
SLOW_DOWN        减速观察
YIELD            让行
STOP             停车等待
AVOID_LEFT       从左侧绕障
AVOID_RIGHT      从右侧绕障
RETURN_TO_PATH   绕障后回到参考线
```

状态切换示例：

```text
KEEP_PATH -> SLOW_DOWN
前方有动态障碍物，但风险还不高

SLOW_DOWN -> STOP
TTC 小于阈值，且绕行空间不足

SLOW_DOWN -> AVOID_LEFT / AVOID_RIGHT
前方障碍物可绕行，且某一侧空间满足安全距离

AVOID_LEFT / AVOID_RIGHT -> RETURN_TO_PATH
车辆已经通过障碍物

RETURN_TO_PATH -> KEEP_PATH
车辆回到参考线附近
```

## 7. MPC 参数生成建议

局部决策最终应该转换成 MPC 可理解的参数。

常见输入包括：

```text
reference_velocity
goal_x / goal_y
goal_weight
obstacle_radius 或 ellipsoid_obst_i_r
障碍物选择优先级
参考线偏置
安全距离
```

例如动态让行：

```text
reference_velocity = 0.0
goal_x / goal_y = 横穿点前方停车点
dynamic_obstacle_radius = 原始半径 + 动态安全裕度
```

例如连续左绕：

```text
avoid_direction = LEFT
local_goal = 障碍物左侧可通行点
hold_decision = true
reference_velocity = 中低速
```

## 8. 当前测试用例中的实践

当前窄通道测试中已经加入了一些轻量级局部决策逻辑：

- S 形窄通道：参考线改成 S 型，障碍物沿参考线两侧生成。
- 静态堵路：生成障碍物前方停车点，并降低参考速度。
- 动态穿越：检测横穿障碍物是否进入通道，必要时降速或停车让行。
- 闭环执行：车辆状态使用 MPC 输出的下一步状态更新，而不是只显示规划轨迹。

这些逻辑目前放在测试节点中，适合验证算法行为。

如果后续工程化，建议抽成独立模块：

```text
LocalDecision
BehaviorPlanner
ScenarioPolicy
```

测试节点只负责构造场景和可视化，MPC 只负责轨迹优化。

## 9. 总结

MPC 是局部轨迹优化器，不是完整行为决策器。

在动态障碍物、窄通道、停车让行、连续绕障等场景下，需要局部决策给出稳定、明确、可持续的行为意图。MPC 根据这个意图生成满足车辆动力学和障碍物约束的轨迹。

推荐原则：

```text
不要让 MPC 同时承担“选行为”和“优化轨迹”两个职责
行为选择交给局部决策
连续轨迹交给 MPC
```

