# EGO-Swarm 单机优化迁移到 uav_path_planner 方案

## 1. 文档目的

本文评估并规划将 `ego-planner-swarm-master` 中两项与多机通信无关的单机优化迁移到 `uav_path_planner`：

1. **Distinctive trajectories**：针对不同碰撞段生成原绕行方向和相反绕行方向的约束组合，分别完成 rebound 优化，从成功候选中择优。
2. **Free end**：将末端三个控制点纳入 rebound 优化变量，并用终端位置软代价将实际 B 样条末端吸引到本轮局部目标。

本文只讨论这两项迁移，不引入 Swarm 的多机轨迹广播、机间避碰、无人机编号、动态物体预测等功能。

## 2. 总体结论

这两项功能可以迁移，整体难度为**中等**，不需要重写 `uav_path_planner` 的规划架构。

原因是 `uav_path_planner` 仍然保留了 EGO 的核心局部规划链路：

```text
局部轨迹初始化
    ↓
parameterizeToBspline()
    ↓
initControlPoints()：检测碰撞、运行 A*、生成避障约束
    ↓
rebound L-BFGS 优化
    ↓
动力学可行性检查
    ↓
必要时重分配时间并 refine
    ↓
发布 B 样条
```

两项新功能需要的基础设施已经存在：

- 三次均匀 B 样条和控制点表示；
- `ControlPoints` 中的 `base_point`、`direction`；
- A* 搜索；
- `GridMap::getInflateOccupancy()` 和地图分辨率；
- rebound/refine 两阶段 L-BFGS；
- 局部目标 `local_target_pt`；
- 轨迹可行性检查和 FSM 重规划。

因此应采用**最小摘取式迁移**，不能用 Swarm 文件整体覆盖 `uav_path_planner`。后者已经包含外部体素地图、飞行高度边界、未知空间策略、任务接口、实际到点判定、局部轨迹过期恢复和日志等定制，整文件替换会造成明显回归。

## 3. 两项功能分别解决什么问题

### 3.1 Distinctive trajectories

原始 EGO 对每个碰撞段通过一次 A* 得到一套绕行约束，随后只沿这一套方向执行 rebound：

```text
碰撞段
    ↓
一条 A* 路径
    ↓
一套 base_point / direction
    ↓
一次 rebound
```

如果这套方向对应不理想的局部极小值，规划可能失败，即使障碍物另一侧存在可行通道。

Swarm 的 Distinctive trajectories 对每个有效约束段构造两套约束：

```text
该段原方向
该段相反方向
```

多个碰撞段之间独立组合。最多取前三个有效段，因此候选数最多为：

```text
0 段：1 套
1 段：2 套
2 段：4 套
3 段及以上：最多 8 套
```

每套候选都完成一次 rebound 和该阶段内部验收，最后从成功候选中选择总代价最低者。

这项功能扩展的是**离散绕行选择空间**。

### 3.2 Free end

原始 EGO 的三次 B 样条 rebound 变量范围为：

```text
Q0 Q1 Q2 | Q3 ... Q(n-4) | Q(n-3) Q(n-2) Q(n-1)
固定起点 |   rebound 变量  |       固定末端
```

Swarm 将其改为：

```text
Q0 Q1 Q2 | Q3 ... Q(n-1)
固定起点 |  rebound 变量
```

即只固定前三个起始边界控制点，末端三个控制点也可以为避障、平滑和动力学可行性而移动。

为了防止末端无约束漂移，加入终端位置软代价。三次均匀 B 样条的实际末端位置为：

\[
P_{end}=\frac{1}{6}(Q_{n-3}+4Q_{n-2}+Q_{n-1})
\]

定义：

\[
dq=P_{end}-P_{local\_target}
\]

终端代价为：

\[
J_{terminal}=\|dq\|^2
\]

梯度按 `1:4:1` 分配给最后三个控制点：

\[
\frac{\partial J}{\partial Q_{n-3}}=2dq\frac{1}{6}
\]

\[
\frac{\partial J}{\partial Q_{n-2}}=2dq\frac{4}{6}
\]

\[
\frac{\partial J}{\partial Q_{n-1}}=2dq\frac{1}{6}
\]

Free end 扩展的是**连续优化变量空间**。它是软约束，不保证最终末端严格等于局部目标。

## 4. 当前代码差异

### 4.1 `initControlPoints()` 返回值不同

当前 `uav_path_planner`：

```cpp
std::vector<std::vector<Eigen::Vector3d>>
initControlPoints(Eigen::MatrixXd &init_points, bool flag_first_init);
```

返回 A* 路径列表，管理器随后调用 `displayAStarList()` 做可视化。

Swarm：

```cpp
std::vector<std::pair<int, int>>
initControlPoints(Eigen::MatrixXd &init_points, bool flag_first_init);
```

返回已经成功建立 `base_point/direction` 的有效约束段，供 `distinctiveTrajs()` 切片、反转和组合。

这不是 A* 算法需要不同返回值，而是两版下游的数据需求不同：

- 原始 EGO 在初始化结束后只需要 `cps_`，A* 路径返回给 RViz；
- Swarm 还需要知道 `cps_` 中哪些片段可以生成相反方向候选。

迁移时不能直接照抄 Swarm 返回类型，否则会丢掉当前 A* 可视化。

### 4.2 rebound 变量范围不同

当前 `uav_path_planner`：

```cpp
int start_id = order_;
int end_id = cps_.size - order_;
```

Swarm：

```cpp
int start_id = order_;
int end_id = cps_.size;  // Free end
```

### 4.3 rebound 目标函数不同

当前 `uav_path_planner`：

```text
J = λ_smooth J_smooth
  + λ_collision J_distance
  + λ_feasibility J_feasibility
```

迁移 Free end 后：

```text
J = λ_smooth J_smooth
  + λ_collision J_distance
  + λ_feasibility J_feasibility
  + λ_terminal J_terminal
```

Swarm 直接使用 `lambda_collision` 给终端项加权。迁移时建议提供独立的 `lambda_terminal`，默认值可与 `lambda_collision` 相同以复现 Swarm 行为，但允许独立调参。

## 5. 设计原则

### 5.1 保留现有行为作为基线

两项功能都必须具有独立开关。关闭后应完全走现有单候选、固定末端链路，便于回归和 A/B 对比。

建议参数：

```xml
<param name="manager/use_distinctive_trajs" value="false"/>
<param name="manager/use_free_end" value="false"/>
```

### 5.2 保留 A* 可视化，同时返回有效约束段

推荐定义结果结构，而不是把 `initControlPoints()` 的返回类型替换掉：

```cpp
struct ControlPointInitResult
{
  std::vector<std::vector<Eigen::Vector3d>> a_star_paths;
  std::vector<std::pair<int, int>> constraint_segments;
};
```

或者保留现有返回值，通过额外输出参数返回约束段：

```cpp
std::vector<std::vector<Eigen::Vector3d>> initControlPoints(
    Eigen::MatrixXd &init_points,
    bool flag_first_init,
    std::vector<std::pair<int, int>> *constraint_segments);
```

第一种接口语义更清楚，第二种改动更小。

### 5.3 不引入 Swarm 专属数据结构

不要迁移以下内容：

- `SwarmTrajData`；
- 机间距离代价；
- `drone_id`；
- 多机轨迹广播；
- 动态物体预测接口；
- 多机模式下禁止 refine 的分支。

单机现有 refine 流程应继续保留。

### 5.4 候选必须有预算和回退

Swarm 原实现最多运行 8 次 rebound，规划时间可能近似放大 2～8 倍。建议增加：

```xml
<param name="manager/max_distinctive_trajs" value="8"/>
<param name="manager/distinctive_time_budget_ms" value="..."/>
```

超过候选数或时间预算后不再启动新候选，但保留已经成功的候选参与择优。

## 6. 迁移实施方案

### 6.1 阶段一：先迁移 Distinctive trajectories

阶段一暂时保持固定末端，以单独验证多绕行方向的收益。

#### 步骤 1：扩展 `ControlPoints`

增加片段复制接口：

```cpp
void segment(ControlPoints &buf, int start, int end) const;
```

它需要复制：

- `points`；
- `base_point`；
- `direction`；
- `clearance`；
- 片段大小。

同时检查 `start/end` 合法性，禁止越界片段进入候选生成。

#### 步骤 2：让初始化同时保留两类结果

`initControlPoints()` 继续完成：

```text
检测原始碰撞段
    ↓
逐段运行 A*
    ↓
计算并传播 base_point / direction
```

在某段成功生成几何约束后，把它加入 `constraint_segments`。A* 路径仍保留给现有可视化。

返回给 `distinctiveTrajs()` 的必须是**有效约束段**，不能是未经验证的原始碰撞段；否则候选生成可能访问空的 `base_point[j][0]` 或 `direction[j][0]`。

#### 步骤 3：移植 `distinctiveTrajs()`

每个有效段先保留原约束，然后构造相反约束：

```cpp
reverse_direction = -original_direction;
```

相反方向的新 `base_point` 不能简单沿原点镜像后直接使用。若镜像位置仍在占据空间，需要沿反方向按地图分辨率向外搜索，直到找到自由位置或达到最大搜索距离。

必要的加固检查：

- 段索引合法；
- 该段每个需要反转的控制点拥有且只拥有可用约束；
- 原方向有限且范数非零；
- 控制点平均间距非零；
- 地图分辨率有效；
- 搜索点在地图和飞行高度范围内；
- 找不到相反自由基点时只放弃该段的反向版本，不破坏原候选。

最多取前三个有效段，组合数限制为 8。

#### 步骤 4：增加候选 rebound 重载

增加：

```cpp
bool BsplineOptimizeTrajRebound(
    Eigen::MatrixXd &optimal_points,
    double &final_cost,
    const ControlPoints &candidate,
    double ts);
```

每次优化前用候选完整替换 `cps_`，避免上一候选的 rebound 结果污染下一候选。

#### 步骤 5：管理器逐候选优化并排序

管理流程：

```text
初始化控制点和有效约束段
    ↓
生成最多 N 套候选
    ↓
候选逐个 rebound
    ↓
丢弃 rebound 失败或安全验收失败者
    ↓
按 final_cost 从低到高排序
    ↓
依次进入后续 feasibility/refine
```

不要只保存最低 rebound 代价的一条，然后在它 refine 失败时让整次规划失败。建议保留成功候选的排序列表：

```text
候选 1 refine 失败 → 尝试候选 2
候选 2 refine 失败 → 尝试候选 3
...
全部失败 → 回退原单候选或报告规划失败
```

候选代价只能在相同权重和时间间隔下比较。

#### 步骤 6：保留和扩展可视化

保留现有 A* 路径可视化。同时可选择增加多候选控制多边形或优化轨迹可视化，但这不是算法正确性的前置条件。

### 6.2 阶段二：独立迁移 Free end

#### 步骤 1：传入局部目标

每次 `reboundReplan()` 开始时调用：

```cpp
bspline_optimizer_rebound_->setLocalTargetPt(local_target_pt);
```

必须在每次规划时更新，不能依赖上一次规划留下的目标。

#### 步骤 2：扩大 rebound 变量范围

受参数控制：

```cpp
const int end_id = use_free_end_ ? cps_.size
                                 : cps_.size - order_;
```

前三个起始控制点继续固定。

#### 步骤 3：加入终端代价

实现：

```cpp
void calcTerminalCost(
    const Eigen::MatrixXd &q,
    double &cost,
    Eigen::MatrixXd &gradient);
```

并将其加入 `combineCostRebound()`。关闭 Free end 时终端项应为零或不计算，以保持原始基线。

#### 步骤 4：增加独立参数

建议：

```xml
<param name="optimization/lambda_terminal" value="0.5"/>
<param name="manager/max_terminal_error" value="..."/>
```

`max_terminal_error` 不是优化代价，而是最终验收阈值。终端误差超限时应回退固定末端或判定该候选失败。

#### 步骤 5：保持 refine 策略不变

Swarm 仅将末端三个控制点加入 rebound 变量，`refine_optimize()` 仍使用固定末端范围。第一版迁移也应保持这一行为，避免同时扩大两个阶段的变量空间。

需要注意：rebound 的自由末端结果如果触发时间重分配，`reparamBspline()` 会使用传入的 `start_end_derivative` 再次参数化，其中仍包含原局部目标的末端速度/加速度信息。因此必须重点验证“Free end 后又触发 refine”的末端位置和动力学行为，而不能只测试不触发 refine 的轨迹。

## 7. 安全验收与回退

### 7.1 为什么必须补最终全轨迹检查

现有 EGO/Swarm 的 rebound 和 refine 内部静态障碍物采样主要覆盖轨迹前约 `2/3`。固定末端时尾部由初始边界条件约束；Free end 开启后，末端控制点可以移动，尾段风险更敏感。

建议在候选最终发布前增加统一验收：

1. 全时间区间采样真实 B 样条，而不只是控制多边形；
2. 空间采样间隔不大于半个体素或采用等效保守时间步长；
3. 检查地图边界、未知空间策略和飞行高度范围；
4. 检查实际末端位置误差；
5. 检查最大速度和最大加速度；
6. 所有数值必须有限。

`uav_path_planner` 的 `getInflateOccupancy()` 已统一处理外部地图、未知空间和飞行高度约束，应继续从这一公共入口查询。

### 7.2 推荐回退链

```text
Distinctive 全部失败
    ↓
尝试原始单候选

Free end 终端误差超限
    ↓
对同一候选重跑固定末端

最低 rebound 代价候选 refine 失败
    ↓
尝试下一成功候选

最终全轨迹验收失败
    ↓
不发布新轨迹，交给现有 FSM 保持旧轨迹或触发重规划
```

## 8. 参数建议

建议第一版增加以下参数：

```text
manager/use_distinctive_trajs       bool，默认 false
manager/max_distinctive_trajs       int，范围 1～8
manager/distinctive_time_budget_ms  double，候选总预算
manager/use_free_end                bool，默认 false
manager/max_terminal_error          double，末端验收阈值
optimization/lambda_terminal        double，终端软约束权重
```

不建议一开始把 `MINIMUM_PERCENT` 做成可调参数。当前两版源码都将其写死为 `0.0`，实际不会因为碰撞段过短而向两侧扩展。先保持这一行为，待基线稳定后再单独研究约束段扩展。

## 9. 预计修改文件

核心文件：

```text
src/planner/bspline_opt/include/bspline_opt/bspline_optimizer.h
src/planner/bspline_opt/src/bspline_optimizer.cpp
src/planner/plan_manage/include/plan_manage/plan_container.hpp
src/planner/plan_manage/src/planner_manager.cpp
src/planner/plan_manage/launch/advanced_param.xml
```

可能修改：

```text
src/planner/traj_utils/include/traj_utils/planning_visualization.h
src/planner/traj_utils/src/planning_visualization.cpp
各顶层 launch 文件
测试或基准脚本
```

预计改动量：

| 模块 | 预计改动 |
|---|---:|
| Distinctive trajectories 核心 | 300～450 行 |
| Free end 与终端代价 | 40～80 行 |
| 参数、日志、安全验收、回退 | 150～300 行 |
| 总计 | 约 500～800 行，6～9 个文件 |

## 10. 验证计划

### 10.1 四组 A/B 模式

```text
Distinctive  Free end  含义
false        false     当前基线
true         false     只验证多候选
false        true      只验证自由末端
true         true      最终组合
```

### 10.2 必测场景

1. **单个对称障碍物**：确认生成两套方向候选，并能选择总代价较低者。
2. **两个独立障碍物**：确认产生四种方向组合，段约束不会串扰。
3. **三个以上碰撞段**：确认候选数封顶为 8，时间预算生效。
4. **相邻障碍物或狭窄通道**：验证有效段切分、反向基点搜索和候选失败隔离。
5. **局部目标附近有障碍物**：比较固定末端和 Free end 的成功率及末端偏差。
6. **最终任务航点**：确认 Free end 不会使无人机在目标附近无限反复重规划。
7. **外部地图边界和未知区**：确认反向基点搜索不会越界或进入未知空间。
8. **需要时间重分配的轨迹**：验证 Free end 与 refine 联合作用后的安全和末端状态。

### 10.3 记录指标

- 规划成功率；
- rebound/refine 成功率；
- 候选生成数、开始优化数、成功数；
- 各候选最终代价和排序；
- P50/P95/P99 规划耗时；
- 最小障碍物距离；
- 实际末端位置误差、速度和加速度；
- 全轨迹验收失败次数；
- 固定末端回退次数；
- 次优候选接管次数。

## 11. 推荐实施顺序与验收门槛

推荐顺序：

```text
1. 重构 initControlPoints 数据输出，但保持算法行为不变
2. 加入 Distinctive，Free end 关闭
3. 完成多候选性能与安全验证
4. 加入 Free end，Distinctive 关闭
5. 完成末端行为与 refine 联合验证
6. 同时开启两项功能
7. 仿真稳定后再考虑默认启用
```

阶段验收原则：

- 所有新功能关闭时，规划结果和现有基线一致；
- Distinctive 开启后，不能降低基线场景成功率，且最坏规划时间受预算约束；
- Free end 开启后，所有发布轨迹通过全轨迹碰撞和动力学验收；
- FSM 仍以实际位置、速度和保持时间判断任务完成；
- 任一新分支失败时，都不会覆盖或破坏仍可执行的旧轨迹。

## 12. 最终建议

这两项优化值得迁移，但应分开落地：

- 先迁移 Distinctive trajectories，因为收益直接、行为边界清楚；
- 再迁移 Free end，因为代码量虽小，却会改变末端边界语义；
- 最后组合运行，并以候选预算、完整轨迹验收和固定末端回退形成安全闭环。

实现时应把 Swarm 当作算法参考，而不是直接替换源文件。迁移目标是保留 `uav_path_planner` 已有工程增强，同时引入这两项单机优化能力。
