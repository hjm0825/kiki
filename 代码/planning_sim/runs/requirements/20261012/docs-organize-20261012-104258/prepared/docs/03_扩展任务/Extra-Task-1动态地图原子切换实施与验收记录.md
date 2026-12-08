# Extra Task 1：动态地图原子切换实施与验收记录

日期：2026-10-08  
任务编号：`Extra Task 1` / `ET1`  
状态：**实现完成，验收通过**  
需求基线：`docs/03_扩展任务/Extra-Task-1动态地图原子切换需求与验收标准.md`

## 1. 结论

RViz2“导入”现已从“只允许同哈希地图重新审计”升级为由唯一协调器管理的原子换图事务。业务 JSON、审计、坐标锚点和 OpenDRIVE 场地组成同一版本化地图包；换图只在 `EDITABLE` 且车辆停稳时执行，期间数据面停止、世界和算法按同一版本重启，全部消费者回读一致后才提交。失败会恢复上一已验证地图，回滚失败进入 `FAULT`。

双流原始 JSON 未被修改。它以 `valid_with_warnings` 导入，保留 5 个端点偏差告警，最大值 `0.303000 m`。在同一会话内完成了原图与双流地图的多次往返切换，并完成真实 `route_planner`、局部规划和车辆控制闭环；车辆以 `0.206～0.298 m/s` 的实测速率穿越 `p_198 → b_259` 的 `0.300 m` 断口并到达目标。

最终活动地图为双流地图，最终会话 `log/startup-20261008-171755/` 当前保持运行；停止方式仍为工程根目录下 `./stop_simulation.sh`。

## 2. 实现摘要

### 2.1 地图审计与版本包

- `map_import.py` 实现 `0.05 m` 正常、`0.05～0.50 m` 告警兼容、`>0.50 m` 阻断，并输出逐路段端点证据。
- `map_bundle.py` 将 source/effective JSON、audit、坐标锚点、地图摘要和 XODR 绑定到 manifest；活动指针只在提交成功时原子替换。
- 双流专属平坦场地为 `route_ground_1110x771.xodr`，覆盖 `1069.406 m × 730.235 m` 可规划几何范围及安全余量。
- `RouteMapIndex` 支持候选地图实际存在的 `LineString`、`MultiPoint` 和缺省业务字段，不修改原始 JSON。

### 2.2 单一事务所有者与数据面

- 新增持久 `map_switch_supervisor`，独占活动地图版本、事务、提交和回滚决策。
- `simulation.launch.py` 仅保持协调器和 RViz；`data_plane.launch.py` 承载 runtime、SceneManager、地图服务、规划器和 tracker，由协调器作为一个进程组启停。
- 状态机对外发布 `MAP_SWITCHING`，并按 `VALIDATING → QUIESCING → SWITCHING_WORLD → SWITCHING_ALGORITHMS → VERIFYING → COMMITTING` 推进。
- readiness 同时核验 map hash、epoch、CARLA truth、route map、算法和 tracker；不以固定等待时间判成功。
- runtime 是唯一 `/clock` 发布者和 CARLA tick owner。世界重载时注入单调 clock offset，避免仿真时间倒退。
- 数据面曾在长时间空闲后出现 CARLA RPC 失联；协调器现会在组件 readiness 连续丢失 15 秒时停止残余数据面并发布 `FAULT`，不再让外层 launch 存活掩盖内部 runtime 死亡。
- 协调器在提交或成功回滚后重新发布已验证状态，覆盖自身 transient-local 的旧 `MAP_SWITCHING` 缓存；最终实测 4 个晚加入订阅者均读到当前 hash/epoch/`EDITABLE`。

### 2.3 场景、Marker 与 UI

- 地图提交时由协调器分配唯一新 `scene_epoch`；SceneManager 不再自行二次递增。
- 换图清空起点、目标、障碍、任务、控制 lease、全局/局部/实际路径。
- 路网 Marker 先发布 `DELETEALL`，再发布新地图 Marker，避免较小地图残留旧 ID。
- RViz 在 `MAP_SWITCHING` 期间禁用编辑和任务操作；epoch/map hash 改变时清空旧候选和可视化状态。
- 一键启动优先恢复 `maps/active_map.json` 指向的最后成功地图，并拒绝重复协调器/tick owner。

### 2.4 低速闭环配置

- tracker 新增 `speed_limit_mps` 参数，仿真验收配置为 `0.25 m/s`。
- Tesla 仿真模型存在低速静摩擦阈值；油门上限由原 `0.45` 校准为 `0.15`。`0.05` 的失败标定不能起步，已作为失败过程保留。

## 3. 需求—实现—证据映射

| 需求 | 主要实现 | 验证与证据 |
| --- | --- | --- |
| 不同 SHA 地图可切换 | `map_switch_supervisor.py`、RViz panel | `switch-success-evidence.log`、`status-cache-live-final.log` |
| 原 JSON 不修改 | `map_bundle.py` source/effective 同哈希 | `source-integrity.txt`；三份 JSON 均为 `9bfb…a5d1` |
| 端点容忍与硬阻断 | `map_import.py` | `test_map_import.py`、`test_map_bundle.py`、双流 `audit.json` |
| 地图/world/变换为一包 | manifest、地图专属 XODR、动态 origin | 两张 `map_manifest.json`、各次 world report |
| 事务期间禁止旧状态 | `MAP_SWITCHING`、受控数据面、epoch 门禁 | 单元回归、`live-switch-status.log` |
| 失败回滚，回滚失败 FAULT | `_switch_worker` 回滚路径 | 首个联机会话真实回滚；事务故障注入单测 |
| 单一 tick owner、时钟不倒退 | runtime 唯一 `/clock`、clock offset | `clock-continuity-switch-back.log`、`final-runtime-consistency-corrected.log` |
| 可观察告警与阶段 | `OperationStatus`、RViz 日志 | 提交消息显示 warnings=12、tolerated=5、max=0.303000 m |
| Marker 与场景清理 | `DELETEALL` 后重发、epoch 清理 | `marker-counts.json`、Marker 顺序回归测试 |
| 断口真实闭环 | 全局/局部路径与 tracker | 任务 `s8-7-1791450679914-3` 及 gap analysis |

以上相对路径均位于 `runs/extra-task-1/20261008-offline/`，任务原始证据位于 `log/startup-20261008-165954/tasks/`。

## 4. 离线与构建验收

### 4.1 地图完整性

| 对象 | SHA-256 |
| --- | --- |
| 双流原文件 | `9bfbf4c452630d0f714f7321156fc8949dbe15b0e815ff44094bf73d6fd5a5d1` |
| bundle `source.json` | 同上 |
| bundle `effective.json` | 同上 |
| 双流 XODR | `88a408e9043f8c79de36833455f17d3728ea87f289b7009f4f59810d1dceb1fc` |
| 原图 JSON | `d6ec26c8798204ae3c519ac254af06a8096ff62484f696425d78f7a61b3e1f32` |

双流审计结果：231 节点、212 条普通可规划边、85 个区域、5 个被容忍端点偏差、最大 `0.303000 m`。`>0.50 m`、缺失引用、非有限坐标和无效几何均由负向测试阻断。

### 4.2 自动测试

- 最终完整适配器回归：`141 passed in 1.84s`。
- 覆盖成功提交顺序、运行中拒绝、重复请求、候选失败回滚、回滚失败进入 `FAULT`、旧 epoch、恢复并发拒绝和 Marker 删除顺序。
- 证据：`pytest-final-status-cache.log`。

### 4.3 构建与安装态

- `colcon build --symlink-install --packages-up-to carla_sim_adapter carla_sim_rviz_panel`：26 个包全部完成。
- 安装态可发现 `MAP_SWITCHING=5`、`carla-map-switch-supervisor`、tracker/SceneManager 入口及数据面 map/audit/origin/epoch/clock 参数。
- 证据：`colcon-final-status-cache.log`、`install-contracts-final.log`。
- 一次早期构建因在 `ws/` 下使用错误相对 `tee` 路径而中断；随后使用绝对路径重跑成功，未删除该失败事实。

## 5. 联机原子切换验收

### 5.1 正向提交

- 首次原图 → 双流提交耗时约 6 秒，远低于 180 秒上限。
- 提交后 `/callroutemap`：231 nodes / 212 edges / 85 areas。
- Marker：872 个，其中 route nodes 231、route edges 212、direction 217、IDs 212。
- `/sim/status` 的 hash、epoch 和五项 readiness 一致；最终 late-subscriber 测试在旧图和双流各连续 4 次均得到当前 `EDITABLE` 状态。
- 当前活动指针为双流 `9bfb…a5d1`。

### 5.2 回滚与重复切换

- 首个联机会话保留了两次失败：一次候选数据面 180 秒就绪超时，一次候选托管数据面在 ready 前退出；二者均自动恢复旧 world、旧变换和旧数据面，失败未覆盖活动指针。
- 随后的同一会话完成原图 → 双流提交。
- 第二会话完成双流 → 原图 → 双流 → 原图 → 双流连续切换；提交约 6～7 秒，epoch 每次只递增一次，`TF_OLD_DATA=0`。
- 最终协调器版本又完成双流 → 原图 → 双流，且验证 transient 状态缓存修复。
- 回滚本身再次失败的危险路径未对现场 CARLA 做破坏性注入；以单元故障注入验证 `MAP_SWITCH_ROLLBACK_FAILED` 与 `FAULT`。

## 6. 双流断口闭环验收

正式通过任务：`s8-7-1791450679914-3`。

路线从 `l_246` 到 `b_259`，经过：

```text
l_246 末点 / p_198: (29.206, 158.300)
b_259 首点:          (29.206, 158.000)
原始几何断口:         0.300 m
```

| 指标 | 实测 | 门槛 | 结论 |
| --- | ---: | ---: | --- |
| 全局路径最大相邻点跳变 | 0.300000 m | ≤ 0.50 m | PASS |
| 局部路径最大相邻点跳变 | 0.300000 m | ≤ 0.50 m | PASS |
| 断口区域车辆实测速度 | 0.206～0.298 m/s | ≤ 0.50 m/s | PASS |
| 最大横向误差 | 0.197514 m | ≤ 0.50 m | PASS |
| 最终位置误差 | 0.147225 m | ≤ 0.30 m | PASS |
| 最终航向误差 | 0.039517 rad（约 2.26°） | ≤ 10° | PASS |
| 最终速度 | 约 `1.5e-9 m/s` | ≤ 0.05 m/s 且保持 1 s | PASS |
| 碰撞 | 0 | 0 | PASS |
| 仿真时间回退 | 0 | 0 | PASS |
| 输出 | global 1 / local 205 / actual 211 | 均非空 | PASS |

证据：

- `closed-loop-final4-metrics.json`
- `closed-loop-final4-gap-analysis.json`
- `log/startup-20261008-165954/tasks/s8-7-1791450679914-3/metrics.json`
- 同任务目录下 `frame_state.csv`、路径 JSONL、rosbag 和 `result.md`

## 7. 保留的失败过程与剩余边界

1. 两次闭环调参过程均保留：目标上限 `0.35 m/s` 时全程峰值 `0.562 m/s`；目标 `0.25 m/s`、原油门上限时起步瞬态峰值 `1.123 m/s`；油门上限 `0.05` 时无法克服静摩擦并由正式取消服务结束。
2. 正式通过任务的断口穿越速度满足 `≤0.5 m/s`，但车辆刚起步突破 Tesla 静摩擦时仍出现约 `0.717 m/s` 的短瞬态，随后巡航约 `0.30 m/s`。该瞬态不发生在断口处，因此不改变本次“低速穿越连接处”结论；若未来要求“全任务任意瞬间均 ≤0.5 m/s”，需单独设计 CARLA 车辆级速度/扭矩约束，不能仅继续压低油门（实测会导致无法起步）。
3. 新增的 15 秒数据面健康门已覆盖长期 CARLA 失联后的明确 `FAULT` 语义；本轮没有再执行数小时长稳，因此长期资源稳定性仍沿用既有 S8 结论，未把短时复测冒充新的长稳结果。
4. 当前平坦 XODR 用于规划/控制闭环，不模拟双流真实道路坡度、路缘或语义设施；这属于既定 ET1 非目标。

## 8. 最终运行状态与复现

- 最终会话：`log/startup-20261008-173629/`
- 当前地图：双流 `9bfb…a5d1`
- 当前 epoch：3
- 状态：`EDITABLE`，五项 readiness 为 true
- `/clock` publisher：1，节点为 `carla_runtime`
- 正常停止：在 `/home/leador/planning_sim/` 执行 `./stop_simulation.sh`

主要证据索引：`runs/extra-task-1/20261008-offline/`。失败运行和早期调参证据均保留，没有被后续成功覆盖。

## 9. RViz 旧路网 Marker 残留修复

### 9.1 现象与根因

2026-10-08 在完成原图 → 双流切换后，业务地图、CARLA world、算法数据面和
`/sim/route_markers` 当前消息均已切换成功，但 RViz 仍显示部分旧路网。

根因是 SceneManager 原先连续发布两个 transient-local、history depth 1 的
`MarkerArray`：先单独发送 `DELETEALL`，再发送完整新地图。地图事务会重启数据面，
RViz 与新发布者重新完成 DDS 匹配前，第一条清空消息可能已经被第二条消息替换；
晚订阅者只能取得新地图消息，RViz 本地缓存中没有被同 namespace/id 覆盖的旧
Marker 因而继续显示。离线键集比较确认，原图 → 双流时有 345 个旧 Marker 不会
被新图覆盖，与“残缺旧图”现象一致。同期 `/occupancy_grid` 无占用单元，
`/segmented_cloud_pure` 为空，排除了栅格和点云图层。

### 9.2 修复

- `_publish_route_markers()` 现在只发布一个 retained `MarkerArray`；
- 数组第一个元素固定为带 `map` frame/stamp 的 `Marker.DELETEALL`；
- 后续元素为当前地图的完整 `Marker.ADD` 集合；
- late subscriber 无法再看到“新地图 ADD、但没有旧地图 DELETEALL”的中间状态。

涉及文件：

- `ws/src/carla_sim_adapter/carla_sim_adapter/scene_manager_node.py`
- `ws/src/carla_sim_adapter/test/test_s7_launch_files.py`

### 9.3 验证

- 定向回归：9 passed，证据 `pytest-marker-atomic-message.log`；
- 适配器完整回归：141 passed，证据 `pytest-marker-atomic-full.log`；
- `colcon build --symlink-install --packages-up-to carla_sim_adapter carla_sim_rviz_panel`：
  26 packages finished，证据 `colcon-marker-atomic.log`；
- 联机双流 → 原图：epoch 2，晚订阅者收到单个 retained 数组，490 个元素，
  第 1 个为 `DELETEALL`，其后 489 个为旧图 `ADD`；
- 联机原图 → 双流：epoch 3，晚订阅者收到单个 retained 数组，873 个元素，
  第 1 个为 `DELETEALL`，其后 872 个为双流 `ADD`；
- 最终状态恢复为双流 `9bfb…a5d1`、`EDITABLE`、五项 readiness 为 true、
  `fault_reason` 为空；切换日志只有两次 commit，无 switch failure 或 rollback。

联机证据：`live-marker-atomic-switch.log` 及
`log/startup-20261008-173629/one-click-launch.log`。第一次尝试验收时仿真会话已经停止，
脚本在服务检查阶段以 `/sim/import_map unavailable` 退出，未发出地图切换请求；重新启动
后按上述同一验收流程通过。
