# S7 RViz2 操作面板与场景编辑实施记录

日期：2026-09-24  
状态：已完成。接口契约、场景核心、CARLA 编辑后端、任务网关、RViz2 面板、正式工作区构建、CARLA 联机端到端运行和故障注入均已通过，S7 判定通过。

## 1. 阶段目标与边界

S7 的目标是从 RViz2 面板完成地图加载、摆车、选目标、静态障碍编辑、场景保存/恢复、任务开始/取消，并从真实后端状态而不是进程存在性判断是否就绪。RViz 只提交候选和显示回读结果；应用状态由后端持有，CARLA actor 只能由现有单一 tick runtime 修改。

S7 不重新实现 S5/S6 已通过的规划与跟踪算法，不引入第二个 CARLA tick 调用者，不用 Marker 的候选位姿冒充已经应用的实体状态。

## 2. 实施拆分

| 子阶段 | 内容 | 当前状态 |
| --- | --- | --- |
| S7-A | 自定义状态/操作/场景服务；场景状态机；路网吸附；持久化 | 首版完成，离线通过 |
| S7-B | runtime 内摆车/障碍 actor 操作；task gateway；动态任务上下文 | 首版完成，离线通过 |
| S7-C | `rviz_common::Panel`、Qt5、交互标记、默认 RViz 配置 | 首版完成，正式构建与插件发现通过 |
| S7-D | CARLA 联机故障注入和按界面端到端验收 | 完成，联机通过 |

该顺序保证面板按钮接入真实后端，不先制造无实际行为的 UI。

## 3. 已完成接口

在现有 `carla_sim_msgs` 中扩展 S7 接口，以免同时维护两个含义重叠的仿真接口包：

- 状态：`OperationStatus`、`SimStatus`、`TaskContext`、`ObstacleState`、`ObstacleStateArray`；
- 场景服务：`ImportMap`、`SetInitialPose`、`SetGoal`、`UpsertObstacle`、`DeleteObstacle`；
- 任务与持久化：`StartTask`、`CancelTask`、`ResetScene`、`SaveScene`、`LoadScene`。

耗时操作统一返回 `accepted/operation_id/error_code/message`。服务成功只表示受理，最终结果由 `OperationStatus` 表达。所有编辑请求带 `scene_epoch`；加载新场景不沿用旧 epoch。

## 4. 已完成场景核心

`carla_sim_adapter/scene_core.py` 当前提供：

1. `EMPTY → EDITABLE → RUNNING → STOPPING` 状态约束和 `FAULT` 状态；
2. 旧 epoch 拒绝、运行中编辑拒绝、重复/错误任务拒绝；
3. 从业务 GeoJSON 的普通路网边建立索引，将点投影到最近折线段；
4. 按 `direct` 解析允许方向，拒绝离网点和不合法朝向；
5. 保存已应用的车辆、目标和障碍，不保存 CARLA 临时 actor ID；
6. 确定性、原子式场景文件写入；加载时校验 schema、有限数值和有效地图 SHA-256。

场景文件输出为排序、缩进的 JSON；JSON 是 YAML 1.2 的合法子集，因此可使用 `.yaml` 后缀，同时避免隐式 YAML 类型和不确定序列化。

## 5. 已完成后端与面板首版

- `CarlaRuntime` 提供内部摆车、障碍创建/移动/删除服务；编辑前检查 epoch、车辆停稳、故障和活动 lease，摆车按后轴参考点反算 actor 原点。
- `SceneManager` 持有场景状态，异步编排 runtime 服务、MoveBase Action、10 Hz 控制 lease 和路口放行；任务结束后等待真值速度低于 0.05 m/s 持续 1 s 才恢复可编辑。
- runtime 和 tracker 订阅 transient-local `TaskContext`；新任务会复位旧控制、轨迹、许可、到点和取消缓存。
- 场景恢复先校验文件/hash，再删除旧实体、递增 epoch、逐项应用并回读车辆和障碍，最后恢复目标；中途失败进入明确 FAULT。
- 发布 `/sim/actual_path`、`/sim/local_path` 和 `/sim/route_markers`；真实轨迹保留 5 Hz、最近 60 s。
- 新建 `carla_sim_rviz_panel` C++/Qt5 插件，含地图、起点、目标、障碍交互标记、开始/取消、保存/恢复和操作日志；默认配置为 `s7_operator.rviz`。
- 新增 `simulation.launch.py`，统一启动 S7 runtime、场景网关、算法、tracker 和 RViz2。

## 6. 当前验证结果

- `carla_sim_adapter/test` 最终全量回归：93 项通过；覆盖 runtime launch 参数、仿真时钟、交通放行、同步世界障碍回读和重复恢复互斥；
- 新接口在 `/tmp/planning-s7-interface/` 独立构建成功；
- `carla_sim_adapter` 在 `/tmp/planning-s7-adapter/` 独立构建成功；
- `carla_sim_rviz_panel` 在 `/tmp/planning-s7-panel/` 独立编译成功，pluginlib 索引可发现；
- 正式工作区三个包均已构建成功；`simulation.launch.py --show-args` 可解析，两个新增 launch 文件均为有效安装链接，`carla_sim_rviz_panel` 可由 ament/pluginlib 资源索引发现；
- 三个 package/plugin XML 和默认 RViz YAML 结构检查通过；
- 用 S6 已通过的业务路线实测 S7 选点：
  - 起点吸附到 `l_131`，方向 `a_to_b`，距离误差 0；
  - 目标吸附到 `l_172`，方向 `a_to_b`，距离误差 0；
  - 目标有效朝向由路网回读为约 `1.548479 rad`，不直接相信鼠标箭头。

## 7. CARLA 联机与界面验收结果

2026-09-24 在单个 CARLA `OpenDriveMap`、同步 20 Hz、低画质窗口模式下完成 S7-D：

- 环境状态稳定：`carla_connected/truth_ready/map_ready/algorithms_ready/tracker_ready` 均为真；联机期间 GPU 约 55～63°C、23～25 W。
- 面板编辑链通过：
  - 同图导入成功且 epoch 递增，地图哈希为 `d6ec26c8798204ae3c519ac254af06a8096ff62484f696425d78f7a61b3e1f32`；
  - 离网点以 `POINT_OFF_ROUTE` 拒绝，错误朝向以 `HEADING_INVALID` 拒绝；
  - 起点、目标和障碍创建/移动/删除均完成 CARLA 回读，稳定障碍 ID 保持不变；
  - 运行中编辑按钮禁用，任务取消后才恢复可编辑。
- 场景保存/恢复通过：`runs/s7/s7-ui-baseline.yaml` 可重复恢复，起点、目标和空障碍列表一致。
- 无障碍 A→B 通过：交通放行后生成两段控制路径（4 点、238 点），车辆行驶约 11.94 m，跟踪器报告 `stage_arrived`，自动停车并回到 `EDITABLE`。
- 行驶中取消通过：取消前行驶 2.493 m、最高 0.591 m/s；随后进入 `STOPPING`，收到 `cancel_feedback=true`，停稳后回到 `EDITABLE`。
- 带障碍停车通过：runtime 发布 36 个障碍采样点，跟踪器报告 `trajectory_stop`，控制保持油门 0、制动 1，车辆与 cone 中心保持 6.362 m，无碰撞和故障。
- 故障注入通过：
  - 不同地图场景以 `ALGORITHM_RESTART_REQUIRED` 拒绝，当前 epoch 和状态不变；
  - 缺失 CARLA blueprint 以 `BLUEPRINT_UNAVAILABLE` 失败，未写入幽灵障碍；
  - 背靠背恢复中首个成功，第二个以 `RESTORE_BUSY` 拒绝，最终场景仍为 `EDITABLE`。
- 联机发现并修复四项集成缺陷：
  - SceneManager 改用仿真时钟，消除 lease 的墙钟/仿真时钟错配；
  - SceneManager 发布 `/ui/traffic_state` 区域 48 放行，恢复业务规划轨迹输出；
  - 同步世界中的障碍创建/移动使用已校验并提交的位姿更新状态，避免立即读取上一帧 CARLA 缓存；后续点云仍来自真实 actor；
  - 重复恢复优先检查活动恢复事务，使专用 `RESTORE_BUSY` 错误码可达。
- 验收结论：S7-A、S7-B、S7-C、S7-D 全部通过。

## 8. 正式工作区构建结果

2026-09-23 已完成正式工作区构建。首次构建中接口与面板成功，适配包受本机 `colcon_core` 的 `symlink_data --force` 缺陷影响，在安装新增 launch 文件时失败；确认源文件和构建区文件完整后，仅清理两个 0 字节临时占位文件并重建适配包，安装链接恢复正常。该问题不属于 S7 源码缺失。

证据：

- 首次三包构建：`runs/s7/build-20260923-182757.log`；
- 适配包最终成功重建：`runs/s7/build-adapter-retry3-20260923.log`；
- 安装态解析、插件发现和 87 项离线回归均于同日通过。

- 首次联机启动发现 runtime 命令含不可解析的空覆盖 `task_id:=`；已移除该参数、增加回归测试并重建成功，证据为 `runs/s7/build-adapter-runtime-launch-fix-20260923.log`。

后续修改接口、launch 或面板后，仍需同时重建接口、适配和面板三个包，不能只重建 `carla_sim_adapter`。复现命令：

```bash
cd /home/leador/planning_sim/ws
mkdir -p /home/leador/planning_sim/runs/s7
source /opt/ros/humble/setup.bash
colcon build --symlink-install \
  --packages-select carla_sim_msgs carla_sim_adapter carla_sim_rviz_panel \
  2>&1 | tee "/home/leador/planning_sim/runs/s7/build-$(date +%Y%m%d-%H%M%S).log"
```

本轮已完成安装产物、93 项离线回归、CARLA 联机界面验收和故障注入；S7 阶段关闭。

## 9. S8 验收前可视化修正（2026-09-24）

根据操作界面复核，修正了路网与规划路径显示：

- 原始与 effective 地图内容一致；111 条可规划中心线由 67 条 `LineString`
  直线和 44 条 `MultiPoint` 弯路组成。旧转换仅显示前 67 条，现已完整显示
  111 条中心线；222 条 `left/right` 道路边界按交付需求保持隐藏。
- 路网底图改为中性灰，避免与规划结果混色。
- SceneManager 将 `/move_base/GlobalPlanner/plan` 转发为 transient-local 的
  `/sim/global_path`；忽略 move_base 任务结束时发布的空路径，使最后一次有效全局
  路径保留到下一任务或场景重置。
- `/sim/local_path` 同样使用 transient-local；空轨迹不覆盖最后一次有效局部路径，
  下一任务或场景重置时统一清空。
- RViz 使用加粗 Billboard：全局路径为亮蓝色，局部路径为粉红色
  `RGB(255,20,147)`，实际轨迹为绿色，并通过 Z 偏移避免重叠闪烁。

离线回归共 98 项通过；真实地图离线生成结果为 156 个节点、111 条路由中心线，
其中 44 条为多点弯路，边界 Marker 为 0。
