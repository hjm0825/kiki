# Extra Task 2 实施与验证记录

建立日期：2026-10-10；修订日期：2026-10-12（Asia/Shanghai）  
状态：**原 ET2 已按批准范围关闭；2026-10-12 补充修订已实施，构建及限定验证通过，待当前会话重启及物理/现场验收。历史分轮记录保留，最新边界见末尾。**  
范围：[需求](Extra-Task-2模块状态首页与全局规划故障需求与验收标准.md)、[基线 v1.3 / D14–D15](../01_总体与基线/Extra-Task-2至7阶段需求基线与决定记录.md)、[已确认设计](Extra-Task-2模块诊断来源审计与实施设计.md)。

本轮授权：用户确认“成功后清除故障”，随后要求“方案定好了就开始修改代码”。按最小四包方案实施；不延伸到任务/请求关联、move_base、业务规划或控制能力。独立源码审查和主助手证据复核已执行。实现状态见[机器报告](../../runs/extra-task-2/20261010/implementation-141754/result.json)。

## 实现与需求映射

| 用户要求 / 需求 | 实现 | 验证及边界 |
| --- | --- | --- |
| GP 源头发布最新故障，RViz 接收 | `communication_msgs/msg/GlobalPlannerFault`；`route_planner` 发布 `/diagnostics/global_planner`；ScenePanel 直接消费 | 安装态消息与插件加载、真实 GP/map 服务请求、实际面板标签和截图；没有日志解析适配层 |
| 成功后清除，原日志保留 | 源头递增 `state_sequence`，清空故障码、原因、时间、阶段与证据；失败/清除写出带源实例和状态序号的日志 | 普通路线和 TSP 各 8 次真实失败→非空成功→清除；所有收到的状态转换均能匹配原日志；任意调用者成功均可清除，不判定任务归属 |
| 不修改 move_base、不显示任务/请求关联 | 原服务、TaskContext、action 不扩展；GP 行独立于任务阶段 | 源码指纹证明相关原文件未改变；4 包实施之外的业务源码未修改 |
| 首因、中文原因、阶段及证据 | 原 `planning_fault` 提供码与原因；失败出口冻结诊断副本 | 52 个原码静态映射一致；真实探针触发 GP2001、GP2008、GP2005；报告时间/阶段是失败出口采集值，不宣称最初内部失败时刻 |
| TSP 不污染原故障状态 | RAII 临时隔离 `current_fault_`，捕获诊断后恢复原值；在原本返回失败的少量分支补既有错误码 | 实际“初始化 GP2005→TSP GP2008→普通路线仍 GP2005”；保留原服务结果，没有新拒绝条件 |
| 晚订阅、旧序号、重启、换图观测边界 | Reliable / Transient Local / KeepLast(1)；源实例、GID、boot ID、epoch 与单调时间校验；成功清除状态递增 | 实际晚订阅、同 epoch 重启；纯接收器测试覆盖旧状态、身份矛盾、时间回退、换图退休源及同 epoch 回滚。真实 ET1 换图回滚仍待验收 |
| 停更与恢复，健康不伪装正常 | 周期 1 Hz，状态变化立即发；面板 5 Hz 刷新，2.5/5 秒探针显示通路延迟/停更 | 实際暂停自有 GP 进程，观察停更后恢复收包仍保留故障；通路颜色不代表模块健康，未知源/时钟/健康为灰色 |
| 四页、折叠和 11 个模块 | 模块状态、地图/道路、障碍、任务/记录；区域标题保留摘要；已有基础回读和未接入范围逐行说明 | 实际插件四页和 600×650、900×740 离屏截图；准确定位 GP 折叠按钮后触发真实故障，隐藏详情时摘要继续更新；首次隔离阶段实际 RViz 窗口/DPI 未确认；后续用户确认见末尾联机增量 |
| 诊断不得改变业务能力、安全门 | 诊断初始化/捕获/发布异常隔离；展示层没有控制写入或安全锁清除权限 | 实際诊断参数类型错误产生 `GP_DIAGNOSTIC_INIT_ERROR`，原 GP 仍返回非空真实路线；既有适配器 141 个测试回归 |

变更仅涉及 `communication_msgs`、`route_planner`、`carla_sim_rviz_panel` 和 `carla_sim_adapter` 的两个 launch 文件。原始 755 个源码文件中 10 个修改，新增 6 个；其余 745 个原文件字节不变。修改前副本和[实施补丁](../../runs/extra-task-2/20261010/implementation-141754/implementation.patch)已保留，不重置或覆盖用户的 AGENTS/template 改动。详见[源码核验](../../runs/extra-task-2/20261010/implementation-141754/source-integrity.json)。

消息 schema_version=1，共 16 字段，不含 task/request/action 标识。初始无记录与成功清除可区分；取消、超时或恢复收包本身不清除。没有任务关联意味着任何一次原 GP 成功都能清除展示故障，不能据此清后端安全锁。历史失败记录继续保留。

## 验证结果与原始证据

证据根：`runs/extra-task-2/20261010/implementation-141754/`。

| 层级 | 结果 | 证据 |
| --- | --- | --- |
| 源码/语法/差异 | 修改范围受控；Python AST 解析及 diff 检查；原服务、任务 schema 与业务包保持原字节 | `source-integrity.json`、`implementation.patch` |
| 原码映射 | 52/52 原枚举、中文原因及审计目录一致；静态映射通过，不是 52 类全部真实触发 | [码表报告](../../runs/extra-task-2/20261010/implementation-141754/gp-code-coverage.json) |
| 构建 | 工作区 28 包构建成功；后续 UI 小修再次重建面板；没有系统安装或逐包 make.sh | `build-workspace.log`、`build-final-affected3.log`、`build-final-ui-title.log` |
| 单元/回归 | 188 个业务及边界用例，无错误/失败：新增 6、GP 原测试 35、首因库 6、适配器 141 | [测试摘要](../../runs/extra-task-2/20261010/implementation-141754/test-summary.json)、`tests-final-layout.log` |
| 工具测试摘要 | colcon 总计 437 tests、0 errors、0 failures、69 skipped；包括 CTest 包装和生成消息 lint，不等同 437 个独立业务用例 | 同上；69 项生成消息 cppcheck 跳过明确保留，不计作通过 |
| 安装态 | 新消息实际可导入/显示；algorithm launch 参数可解析且包含 scene_epoch；实际 pluginlib 加载已安装 ScenePanel | `install-entry-check.log`、最终探针 |
| 隔离真实消费者 | `ros-probe-8` 的 44 项检查 PASS_SCOPE_LIMITED，所有自有进程正常清理 | [探针结果](../../runs/extra-task-2/20261010/implementation-141754/ros-probe-8/result.json)、`source-messages.jsonl`、`ui/ui-events.jsonl`、`gp-*.log` |
| 负向/恢复 | 实际请求和初始化错误、停更、实例重启、诊断设施错误、面板关闭重开均留证；失败历史未删除 | [负向报告](../../runs/extra-task-2/20261010/implementation-141754/negative-evidence.json) |

真实链路探针使用安装态 GP、原地图服务和通过 pluginlib 加载的实际 ScenePanel，用测试 ROS node 调用原 `connectRos()`；Qt 使用 offscreen 平台。它不创建 CARLA 客户端、不调用 tick、不合成原规划成功或故障。路线成功选择原业务地图已有可通行直线边 l_110（p_365→p_366），按原方向和切线构造请求，并要求返回非空路线/TSP。完整 RViz DisplayContext 和 CARLA 物理运行未在本轮验收。

最终 37 个源状态转换延迟样本的 P95 为 **13.655 ms**，度量是“同机源快照生成→离屏面板标签采样”；不是内部故障最初发生→用户可见像素，也不是满载 CARLA/RViz 指标。分布、最大值和逐样本数据见[延迟报告](../../runs/extra-task-2/20261010/implementation-141754/latency-summary.json)。该隔离阶段 2.5/5 秒仅为探针预算、参数门当时未关闭；后续用户已确认显示通路参数，见末尾联机增量。

原生日志中仍有最近边距离及关机心跳的 ERROR 打印，已保留并单列于负向报告；不能用日志级别或单一退出码替代原结果、非空路径和故障快照核验。

原始小型诊断采样可随 Git 保存；PNG、ROS/glog 原始目录按本地证据规则排除，仍在当前目录，需另行备份才能异机恢复。不要把安装产物或大截图目录放入 docs。

## 失败与修正过程

- 最初两轮构建暴露手写诊断头文件未随现代 ament 消息 target 导出安装根路径。已补导出并重建真实消费者；失败日志 `build-affected.log`、`build-affected-retry1.log` 保留。
- `ros-probe-1` 整体 FAILED：首个测试路线用了方向/朝向不匹配的边，原 GP 如实报告 GP6004。修正测试请求选择已有合法方向和切线，不改业务地图、算法或验收成功判据；该失败保留。
- `ros-probe-2` 整体 FAILED：22 项已通过，但脚本把主动结束、退出码 0 的面板当作后续业务验证的意外退出。修正探针生命周期检查；不将旧报告改成成功。
- `ros-probe-3` 真实链路验证通过，但当帧截图沿用 Qt 旧布局高度，不能作为稳定视觉验收证据。后续抓图先处理 LayoutRequest。
- `ros-probe-4` 整体 FAILED：截图控制逻辑在构建期间才保存，旧可执行探针未包含 visual.request 分支。重新编译并核验二进制后独立运行，不改旧结果。
- `ros-probe-5` 的折叠子项不采用：探针按第一个 QToolButton 点击，可能命中标签页按钮；截图证明 GP 详情未折叠。后续按“GP 故障”文字定位并验证关闭，收到 `gp_folded` 后才触发真实故障。
- `ros-probe-6` 验证实际 GP 折叠及链路；截图仍显示长模块标题边缘裁切，后续为模块标题设置按字体测量的最小列宽。
- 早期探针至 `ros-probe-7` 的诊断初始化异常子项不采用：同一参数重复传入，预期错误没有触发。原始日志核验发现该缺口后，移除重复参数并将实际 `GP_DIAGNOSTIC_INIT_ERROR` 日志设为必需条件；最终 `ros-probe-8` 确实出现类型错误，随后原 GP 返回非空真实路线。
- 最终以 `ros-probe-8` 及重建后的稳定截图作为本轮结论依据；先前报告/截图保持原样，不能用后续成功抹掉失败。

## 复现与下一步

隔离验证执行目录为 `/home/leador/planning_sim/`；环境是现有 ROS2 Humble 和已构建工作区，无需安装依赖、连接 CARLA 或启动现有仿真。预计 20–45 秒；固定案例结束自动清理自有进程。输出为下面指定的新证据目录，目录必须未存在。

```bash
cd /home/leador/planning_sim
set -eo pipefail
source /opt/ros/humble/setup.bash
source ws/install/local_setup.bash
export ROS_DOMAIN_ID=184 ROS_LOCALHOST_ONLY=1
et2_probe_dir="runs/extra-task-2/$(date +%Y%m%d)/replay-$(date +%H%M%S)"
mkdir -p "$(dirname "$et2_probe_dir")"
python3 runs/extra-task-2/20261010/implementation-141754/probe_gp_chain.py \
  "$et2_probe_dir" > "${et2_probe_dir}-driver.log" 2>&1
```

运行前确认该 ROS domain 未被其他验证使用。成功标志是退出码 0、`result.json` 为 PASS_SCOPE_LIMITED、44 项检查通过且无 cleanup_errors；它仍不等于 ET2 完整验收。失败时保持输出目录，提供 driver.log 首个有效错误及前后 10–30 行；可由助手直接读取，无需转贴整份日志。

真实 GUI 需由用户现场确认。确认旧会话已按现有流程停止后，在工程根目录执行以下完整入口，脚本准备现有环境，预计启动 1–3 分钟，随后前台持续运行；输出 `log/startup-<时间>/one-click-launch.log` 和同目录世界报告。

```bash
cd /home/leador/planning_sim
./start_simulation.sh
```

检查第一页及后续四页/折叠在实际窗口和 DPI 下可读；GP 最新故障、报告时间、阶段及证据能展开查看，真实成功后展示清除，初始无记录不显示独立健康正常。失败时提供启动日志第一个有效错误及前后 10–30 行，停止扩大测试。现有运行进程必须重启才能加载本轮新消息和面板；不要并行启动第二套仿真或 tick owner。

前轮隔离验证结束时的剩余门（历史；后续覆盖以末尾联机增量为准）：真实 CARLA/RViz 消费和窗口缩放；真实 ET1 换图/回滚、计划停止/取消及安全锁存保持；原生离图、拓扑、障碍封路、TF/地图服务故障等类别；消息多源/矛盾注入与候选溢出实测；完整故障目录的严重度、安全动作和恢复证据；真实负载预算固定及完整 T2 回归。冷启动同 epoch 的事务代次未核验、完整事件历史未接入，其余模块健康保持已披露的灰色/未知。

S8 原生障碍减速停车继续待重新验收。ET3–ET7 没有在本轮自动开启；本轮不修改安全门阈值或补偿业务算法以制造通过。

## 2026-10-10 真实联机验收增量

状态：**以下限定场景新增通过证据；ET2 仍开放，完整负载/稳定性门未关闭；后端锁存补充证据见下节。** 用户要求继续验收后，确认主机旧仿真已结束、ROS 域 173 为空，沿现有 `start_simulation.sh` 启动本轮自有会话。证据根为 [acceptance-151517](../../runs/extra-task-2/20261010/acceptance-151517/result.json)，原始运行事实在 `log/startup-20261010-151530/`。测试没有增加 CARLA 客户端/tick 或控制写入者，没有修改生产源码或业务地图几何。

| 验收内容 | 结论与精确范围 | 证据 |
| --- | --- | --- |
| 实际 RViz 布局与详情 | 用户确认四页、折叠、窄窗可读；GP2001 原因、报告时间、route_request 与 x=nan 完整可见。其他故障图片核验折叠摘要 | `ui-user-confirmation.json`、`gp2001-user-confirmation.json`、`native-ui-observations.json` |
| 原生请求失败与清除 | GP2001/2002/2004/2008/4001 各三次真实失败→原非空路线成功清除，共 30 次调用，实际 RViz 摘要/清除留图 | `native-cases-2/result.json`、逐请求/响应/诊断 JSON 与 PNG |
| 原图拓扑不可达 | 初始 l_223 起点未找到 fixture，不能据此称整张图无不可达节点。扩大只读检查后，原图 p_173 的可达节点只有三项，p_1 不可达；实际 GP6002→非空成功清除各三次 | `topology-cases/result.json`、`original-graph.json`、`rviz-native-gp6002*.png` |
| 真实物理障碍封路 | 在 l_223 中点放置自有 CARLA 锥筒，距当时自车 626.885 m；原 runtime 真实轮廓点云触发 GP5006。各三次失败→官方删除实体→非空成功清除；runtime fault 回读保持 0 | `obstacle-cases/result.json`、spawn/delete 原回读、cloud/control JSONL、`rviz-physical-gp5006*.png`；只验 GP 封路诊断，不是 S8 自车障碍减速停车 |
| 地图服务与 TF 故障 | 独立域 185，真实 map_server 停止/恢复触发 GP1001；没有 TF 发布者时原 replan 触发 GP1002、retry_count=101。各三次失败→普通原规划成功清除，实际安装面板匹配 | `module-cases/result.json`、GP 原日志及 `ui/ui-events.jsonl`；消费者 offscreen，非完整 RViz/物理故障画面 |
| 真实换图与失败回滚 | 官方切换旧地图后恢复双流，epoch 1→2→3、源实例更新；另精确识别协调器自有候选数据面进程组，每次单次 SIGINT，三次真实 `MAP_SWITCH_ROLLED_BACK`，保持 epoch 3、原 hash，每次新 GP 实例无旧故障 | `map-cases/result.json`、`rollback-cases/result.json`、`injection-*.json`、operation/status/gp JSONL 和实际 RViz PNG。正常恢复原地图不冒充失败回滚 |
| 正常取消 | 使用原场景服务与 move_base 任务入口，三个任务接受后立即取消，CANCELED、停稳、无控制授权，未新增 GP 故障。原任务记录全部保留 | `cancel-cases-2/result.json`、逐服务回读与启动会话 task 原记录；取消不计导航到点成功 |
| 协议边界 | 未知 GP42424 保留并“未映射”；同状态矛盾、旧状态、多源、超过 16 候选均拒绝/丢弃；停更恢复三次不清旧故障；同 epoch 换图边界退休旧源、接纳新源 | `protocol-cases/result.json`、`synthetic-fixtures.jsonl`、实际 DDS/安装面板标签；明确只算合成协议输入，不算原生业务故障 |
| 实际窗口可见延迟 | 故障/清除交替 30 个样本，源快照发布→首个精确匹配实际 RViz compositor 窗口 RGB 的帧捕获完成上界：P95 **80.312 ms**、最大 **82.239 ms**。匹配区域仅稳定 GP 摘要；不代表内部最初故障或物理屏幕扫描时刻 | `pixel-cases-2/result.json`、逐样本原快照/整窗 PNG、`live-pixel-latency.json`。种子清除样本剔除；本轮空闲负载，不代表满载 |
| 正式显示参数 | 用户确认可见延迟 P95 ≤1 s；源年龄 >2.5 s 提示延迟、>5 s 提示停更。只约束显示通路，不改变安全门或独立健康判定 | `parameter-confirmation.json`；代码原探针值与确认值一致，无需再次改源码/构建 |
| 保护与最终状态 | 761 个当前源码文件（含新增 6 个）较联机前无差异；两张原图 source/effective/XODR 与 Git 基线相同；43 个成功清除 payload 的码、原因、阶段、两类时间及证据均为空 | `source-and-clear-audit.json`、`final-readback-2/result.json`。任务取消后用官方事务恢复原地图空场景，最终 epoch 5、EDITABLE/IDLE、零障碍、runtime fault=0、throttle=0/brake=1，真实 applied_frame 递增；全量仿真保持运行 |

本轮不改生产源码，复用前轮 28 包正式构建与 188 个业务/边界测试；没有用再次编译或重复既有单测替代新增联机证据。独立 review 与需求覆盖见本证据根 `review.json`、`result.json`。52 码目录见 `gp-fault-catalog.csv`，补充原触发源码位置、展示严重度/作用范围、安全权限、清除及恢复策略和逐码证据。原代码无统一独立健康严重度，当前保持未评估；未真实触发的码明确标静态映射，不能声称 52 类全部实测。

失败原样保留：`native-cases` 为 GUI 留证门超时；`pixel-cases` 原始 RGB32 哈希包含不显示的 alpha 字节而未匹配，当前截图与基准可见 RGB 完全相同，后轮改为相同区域 RGB888 全字节精确匹配；`cancel-cases` 使用错误速度字段，真实任务已取消停稳但整轮 FAILED，后轮按消息定义 actual_speed_mps 修正；`final-readback` 指向错误备份路径，后轮引用 before/maps/active_map.json。原 `rviz-initial.png` 被桌面遮挡，不采用作 RViz 图像证据；后轮使用真实窗口 compositor pixmap。所有修正仅涉及测试工具，未放宽业务判据。

官方地图事务更新审计/提交时间，这是本轮运行事实；归档 source 路径再导入曾使双流显示名变为 hash，已通过原文件 `/home/leador/项目问题/双流/map.json` 的同 hash 官方刷新及最终恢复事务还原双流名称和来源路径。没有人工回写审计时间，没有改图几何。

初次联机增量后的剩余门（历史，后续锁存结果见下）：后端故障锁实际成立后，原 GP 成功清除展示仍不能解除该锁；当前空闲制动/runtime fault=0 不足以证明锁存保持。独立会话方案见 [safety-latch-next-case.md](../../runs/extra-task-2/20261010/acceptance-151517/safety-latch-next-case.md)。执行需处理当前实际 RViz 未保存布局及仿真切换；未执行前不关闭此门。完整负载/长稳未核验，其余模块独立健康继续灰色未知，S8 与 ET3–ET7 状态不变。


## 2026-10-10 独立后端锁存验收及正常会话恢复

状态：**原回调输入建立的锁存保持三次通过；ET2 仍开放，完整负载/稳定性未验收。** 用户授权独立会话，随后明确要求助手保存未保存的 RViz 布局。助手使用实际 RViz Save Config As 保存 [rviz-user-layout.rviz](../../runs/extra-task-2/20261010/acceptance-151517/rviz-user-layout.rviz)，核对 8358 字节、内容与 hash 后，经原停止入口结束旧会话。独占前核验旧自有进程全部停止、CARLA 2000 端口关闭。

隔离域 187 使用原 CARLA、原安装 CarlaRuntime、原 GP/map_server 及实际安装面板 offscreen。测试只将明确标注 `synthetic.et2.latch_fixture` 的事件输入传给原 `_on_collision()`；不直接设置故障锁、不发控制、不改生产服务或算法，原 runtime 定时器是唯一 tick owner。该范围验证锁存逻辑，不能证明真实物理碰撞检测或 S8 原生障碍减速停车。

唯一采用 [latch-cases-3/result.json](../../runs/extra-task-2/20261010/acceptance-151517/latch-cases-3/result.json)：三个独立 runtime 原故障锁成立后，GP2001 → 原规划服务返回非空成功 → 诊断完整清除、安装面板显示“故障已清除”。成功后从自有 CARLA 只读接收原 tick owner 的真实快照，取得正帧屏障 **963 / 1683 / 2482**；原 JSONL 中后续控制帧 **980–982 / 1700–1702 / 2500–2502** 均严格越过屏障，epoch 7、`reason=fault`、throttle=0、brake=1、accepted=false。原 runtime `_faulted` 只读回查仍为 true、兼容故障回读为 1。每个实例经原析构结束后才启动下一实例。

前两轮不作为该门通过证据：`latch-cases` 只凭消息接收时间，不能严格排除清除前排队帧，标为 OBSERVATION_ONLY；`latch-cases-2` 新只读连接首次缓存 snapshot frame=0，标为 INVALID_FRAME_BARRIER。原报告/日志均保留，限定标记另存 review-limit.json；第三轮改为 `wait_for_tick()` 只读接收快照并强制正帧、控制帧严格更大，没有新增 tick 或放宽判据。清理异常使报告 FAILED_CLEANUP；实际全部自有进程组无活成员、2000 端口关闭。

结束后正常 `start_simulation.sh` 恢复 [startup-20261010-163557](../../log/startup-20261010-163557/one-click-launch.log)。经实际 RViz Open Config 加载前述用户布局，标题与 [窗口截图](../../runs/extra-task-2/20261010/acceptance-151517/rviz-restored-after-latch.png) 确认；原配置 hash 未变。当前双流原地图、epoch 1、EDITABLE/IDLE、零障碍点云、runtime fault=0、无控制授权、实际制动，GP 新实例初始无记录；正常会话保持运行。epoch 1 是新启动会话的初始值，不是旧 epoch 5 的事务回退。恢复与回读见 [restore-after-latch.json](../../runs/extra-task-2/20261010/acceptance-151517/restore-after-latch.json)、[final-readback-after-latch/result.json](../../runs/extra-task-2/20261010/acceptance-151517/final-readback-after-latch/result.json)。

独立 reviewer 逐帧核验原 JSONL、原锁回查、安装源码指纹及清理范围；761 个源码文件仍与联机前一致。本轮唯一采用的成功清除 payload 增加 3 项，累计 46 项，见 [source-and-latch-audit.json](../../runs/extra-task-2/20261010/acceptance-151517/source-and-latch-audit.json) 和 [review.json](../../runs/extra-task-2/20261010/acceptance-151517/review.json)。像素报告旧“待确认”文字已保留为测量时历史字段，当前阈值为 USER_CONFIRMED；故障目录分开生产引用、头文件默认参数和测试引用，引用数不代表运行覆盖，GP4002 的真实触发经 updateGraph 默认码及 trySet(off_graph_code) 间接传递。

下一门为完整负载与持续运行验收；当前空闲像素延迟不能代替该证据，尚未建立代表负载和持续时长方案。未接入模块独立健康仍灰色未知；ET3–ET7 未启动，S8 待重新验收。复现边界、环境、预计时长、输出与失败停止条件见 [独立会话方案](../../runs/extra-task-2/20261010/acceptance-151517/safety-latch-next-case.md)。


## 2026-10-10 30 分钟代表负载与最终覆盖（已按批准范围关闭）

用户选择 [A 方案](Extra-Task-2负载与持续运行验收方案.md)，第四轮 [load-stability-174849](../../runs/extra-task-2/20261010/load-stability-174849/et2-final-acceptance.json)独立完成全部三段。原安装态全量节点、实际 CARLA/RViz 留运行；自车 IDLE，原 GetRoutePath plantype=10 以 x=nan 触发 GP2001，再由原地图 l_223 的实际非空路线成功清除。约每10秒一组，不改原算法/地图、诊断输入输出或控制；没有第二 tick owner。原点云来自 runtime 对真实 CARLA 锥筒包围盒周界采样，不宣称物理 LiDAR 或活动 LP 规划负载。

| 真实锥筒总数 | 时长 | 故障/清除可见转换 | P95 / 最大（ms） | 原点云点数 |
| --- | --- | --- | --- | --- |
| 0 | 600.010 s | 120 | 100.878 / 104.589 | 0 |
| 5 | 600.000 s | 120 | 100.392 / 104.587 | 180 |
| 20 | 600.010 s | 120 | 95.521 / 100.465 | 720 |

总 P95 99.723 ms，最大104.589 ms，360样本无超1000ms。每段载荷须先经原操作 SUCCEEDED、唯一actor ID/实际实体姿态、原数组及新帧点云确认；段内各120份资源样本也确认0/5/20实体和帧推进。固定10秒调度最大迟到150.571ms，未漏组或压缩补跑。[延迟分布](../../runs/extra-task-2/20261010/load-stability-174849/latency-summary.json)、逐请求 `data/requests.jsonl`、原源消息 `data/gp.jsonl` 和逐帧摘要/代表整窗 PNG 保留。

测量采用当前实际窗口2490×1413的真实GP失败/清除校准模板；[视觉确认](../../runs/extra-task-2/20261010/load-stability-174849/calibration-visual-review.json)及[独立前置 review](../../runs/extra-task-2/20261010/load-stability-174849/design-review.json)证明目标是GP标题旁最新摘要。冻结RGB888模板在唯一GP标题所锚定的同一摘要行逐字节全等定位，只允许平移，不做缩放插值、容差、OCR或运行中重采模板；缺失、多命中或字体改变仍失败。每次先确认相反前态，再用该state的首个源快照和首个匹配实际 compositor 帧捕获完成时间，留窗口ID/尺寸/两态ROI。2168原源快照连续、来源/epoch固定；全部360摘要PNG与固定模板一致。7项纯图像测量工具边界检查只验证观察器，不计作业务测试或原生故障证据。

| 资源观测进程 | RSS首→末（MiB） | 增量（MiB） | 平均/峰值CPU（单核100%） |
| --- | --- | --- | --- |
| GP | 173.691→181.191 | +7.500 | 0.94 / 1.20 |
| RViz | 355.988→356.176 | +0.188 | 24.20 / 27.60 |
| runtime | 85.797→86.547 | +0.750 | 29.99 / 33.20 |
| CARLA | 2905.430→2908.992 | +3.563 | 108.66 / 110.20 |

14个原进程FD/线程数保持、没有退出或PID身份复用；360资源样本齐全，最大采样间隔5.250s。GPU为全设备采样、包含其他应用。GP RSS增长原因未定位，RSS不能区分分配器/DDS/业务保留和泄漏；新增诊断存储只保留单快照，不能据此排除其他增长。留作后续固定负载长时观察/剖析债项；本轮不自造RSS/CPU验收阈值，不宣称资源恒定或无泄漏。[资源事实](../../runs/extra-task-2/20261010/load-stability-174849/resource-summary.json)、[限定结论](../../runs/extra-task-2/20261010/load-stability-174849/resource-review.json)。

负向原日志保留：[分类/原日志增量](../../runs/extra-task-2/20261010/load-stability-174849/negative-log-summary.json)、[逐项解释](../../runs/extra-task-2/20261010/load-stability-174849/negative-review.json)。原主日志905条仅含362个GP2001日志（181次失败各原首因+诊断1条）、181条原false出口和362条原成功端点ERROR日志；后者原代码2854行即以ERROR记录匹配端点，但实际返回非空成功且完整清除，未过滤或修改日志等级。包括seed一次失败/清除，正式各180次；无未解释负向、额外warn/fatal/exception/abort或tick预算告警，逐文件重复不累计成独立故障。

前三轮不采用为30分钟门，原报告不改：164948完整0段后，测试姿态w误用整数，原setter拒绝且没有新增实体；171327准备1锥筒实际创建/删除成立，旧SDK按指定ID返回删除后的缓存描述，观测器错误判清理失败，独立新连接证实已删除；171603完整0/5段及第三段88转换后实际窗口从1620×1035变2490×1413，固定尺寸观察器失败。均保留FAIL/FAILED_CLEANUP、原日志与独立清理证明，不拼接不足600秒的段。第四轮以正帧+完整实体枚举排除指定ID缓存，以冻结模板平移定位适应布局；仅修测试工具，没有补充业务功能或放宽判据。校准第一次误用服务名而无请求超时也保存在 `calibration-attempt-1/`，随后按原 `/callroutepath` 修正。

原清理操作全部SUCCEEDED，未决创建为空；[独立最终回读](../../runs/extra-task-2/20261010/load-stability-174849/final-world-readback.json)在正帧135578→135579间全枚举[24,25,26]，自有49～69交集空、无锥筒，原数组/点云0；epoch1、EDITABLE/IDLE、runtime fault0、无控制授权、油门0/制动1、GP全字段清空。[资产与清除审核](../../runs/extra-task-2/20261010/load-stability-174849/asset-and-clear-audit.json)确认761源码、6地图几何、保存布局及冻结模板不变，181清除payload全部清空。用户现场新改的未保存布局/相机保留；仿真不重启，原布局文件不覆盖。控制面修改前备份在 `runs/extra-task-2/20261010/load-stability-174849/control-before-load-results/`。

[最终需求映射](../../runs/extra-task-2/20261010/load-stability-174849/et2-final-acceptance.json)覆盖T2-01～09。T2-01按批准的基础观测/未知灰色验收，独立健康灰色不是缺口伪装；T2-09仅现场字体/DPI、四页折叠/缩窄可读。此前28包正式构建、188业务/边界用例及colcon摘要总项437（包含业务用例、CTest包装和消息lint，0错误/失败、69跳过；不是另有437个独立用例）对应同一761源码版本，本轮无生产修改，复用其回归并新增真实安装态负载证据；跳过项不计通过。源故障九类/三次、真实换图回滚/取消及三次原回调输入锁存继续沿用前述限定证据。最终独立数据及文档审查均通过，审查所需直接证据引用和测试计数说明已补齐，已关闭批准的ET2范围。

保留边界：全模块独立健康、冷启动事务代次、完整事件历史；活动驾驶/LP/录包、整机容量、跨DPI矩阵、无限期稳定；回调输入锁存不证明物理碰撞检测，S8原生障碍停车仍待重新验收。ET3～ET7未自动实施。执行版本与复现前提见 [命令归档](../../runs/extra-task-2/20261010/load-stability-174849/execution.md)；不要在既有证据目录覆盖重跑。此前“部分验证/阶段开放”为历史状态，最终以本节和最终覆盖报告为准。


## 2026-10-12 补充修订实现与验证（尚未关闭）

用户要求继续完成 ET2 待实施内容；具体场景兼容方案解释后，用户明确选择“采用推荐的 v2 方案”。[当前需求](Extra-Task-2模块状态首页与全局规划故障需求与验收标准.md)、[具体兼容设计](Extra-Task-2模块诊断来源审计与实施设计.md)及[范围基线 v1.5](../01_总体与基线/Extra-Task-2至7阶段需求基线与决定记录.md)为本轮依据。修改前备份为 `runs/extra-task-2/20261012/revision-105555/before/`，未重置既有未提交修改。

| 要求 | 实现 | 已取得证据与剩余门 |
| --- | --- | --- |
| UI-01/02/07、R01 | 全局规划故障/模块状态/连接状态；模块实际灰绿红灯每 500 ms 改变亮度；模块详情及独立证据默认折叠 | 安装态插件实际样式、亮暗两相、默认隐藏和点击展开；四页及 600 px 缩窄截图已检查；当前现场 GUI 待重启确认 |
| UI-03、D01/02、R02 | 原 GP store 在首次真实成功时递增 state_sequence；无故障非零状态为绿，已有原码故障为红；仅心跳/初始零状态仍灰 | 首次非空真实规划、失败→成功、重开、源重启灰灯、未规划时原生初始化 GP2005 红灯；schema1 字段不变、旧源零序号不能证明成功 |
| D03～09、R06 | 直接链接原 planning_fault 目录，未知码即使原因看似已知也保持灰；来源/版本拒绝、多源、超龄均灰；旧成功/故障标历史 | 原 GP4001/4002/6004 三类每类三次真实失败及成功清除；受控未知 GP999123、多发布者、版本拒绝单独留证；原观察器旧序号/换图/身份回归通过 |
| P01～03、R03/04 | 编辑与初始回读不调用路网投影/方向校验；保留原姿态发给 runtime/原 MoveBase action | 原网关回调测试记录原请求、接受变换与原 Action 输入；隔离 GP 对离网起终点/朝向产生原码和证据，小幅离中心线/偏航由原生容差成功；完整 CARLA 摆车→规划入口仍待执行 |
| P04、R05 | 场景写 v2、读 v1/v2；空目标路网元素允许，原始初始请求可选保留；恢复不吸附、不强制目标元素重匹配 | v2 离网往返、v1 不改写读取、原恢复回调原姿态与旧元数据保留；CARLA 物理保存/恢复仍待执行 |
| P05、R07 | 保留原 frame/有限数值/四元数/epoch/编辑与物理安全门；未核验说明及 ID 等进入详情/证据 | 原 runtime 障碍重叠等回归通过；旧 epoch 的异步初始回读不写新场景。灯只表示 GP 最近调用结果；其余独立诊断未接入模块保持灰色 |

真实读数分开留证：`SCENE_POSE` 包含 operation_id、epoch、stage、x/y/yaw，区分 initial_request、runtime_accepted_transform、goal_request、planning_start/goal 和恢复接受变换；`SCENE_VEHICLE_TRUTH` 记录提交时 /chassis/odom 的 frame、stamp、位置和原四元数。现有 runtime actual_pose 是同步世界提交变换的接受响应，下一物理帧才可回读，不能用接受响应代替真实落位。本轮不改 runtime 接口、tick、业务算法、原地图几何、MoveBase/TaskContext、安全锁存或控制权。

验证记录：

- 四个受影响包构建成功：[build-authorized.log](../../runs/extra-task-2/20261012/revision-105555/build-authorized.log)；最终面板审查修正重建：[build-review.log](../../runs/extra-task-2/20261012/revision-105555/build-review.log)。保留原 route_planner 编译警告，本轮不夹带算法修改。
- 43 项适配器/原回调/原物理安全单元检查：[adapter-tests.log](../../runs/extra-task-2/20261012/revision-105555/adapter-tests.log)；加入实际真值日志断言后的 8 项受影响回调复核：[pose-flow-final.log](../../runs/extra-task-2/20261012/revision-105555/pose-flow-final.log)。后者为重复受影响检查，不累计为 51 项。
- 诊断存储 3 项及观察器 4 项 C++ 检查：[cpp-tests-retry.log](../../runs/extra-task-2/20261012/revision-105555/cpp-tests-retry.log)。总计 50 项不同单元/回调检查通过。
- 最终原 GP/map→安装态离屏插件为 ROS_DOMAIN_ID=87 的隔离实例，不连接 CARLA、不控制车辆；采用 [native-ui-reviewed/result.json](../../runs/extra-task-2/20261012/revision-105555/native-ui-reviewed/result.json)，37 项限定检查通过，22 个状态变化可见时延 P95=41.048 ms（门槛 1000 ms），由真实源变化快照时间至实际 Qt 状态探针记录计算；不宣称现场物理屏幕延迟或 30 分钟负载。
- [默认折叠预览](../../runs/extra-task-2/20261012/revision-105555/native-ui-reviewed/ui/settled-fault.png)、[证据展开](../../runs/extra-task-2/20261012/revision-105555/native-ui-reviewed/ui/folded.png)、[窄窗口](../../runs/extra-task-2/20261012/revision-105555/native-ui-reviewed/ui/narrow.png)；原码/原因/请求/返回与 UI 分别保存在该目录 JSON/JSONL。测试探针的 folded.png 文件名沿用旧版，内容为实际展开后的截图。

失败/重试均保留：首轮沙箱不能读取 /opt/ros/humble（build.log），授权读取后构建成功；首个 C++ 测试命令从根目录误发现证据备份中的同名包（cpp-tests.log），限定 --base-paths ws/src 后通过；native-ui-1 的真实规划检查通过，但受控消息连发循环没有等待 Qt 刷新而提前断言，修正为周期发布并保持判据后通过。native-ui-2 和 native-ui-final 为审查前版本的限定通过记录；仅 native-ui-reviewed 用于最终源版本。没有删除失败、改原生容差或伪造 GP 成功。

复现目录为工程根；先 source /opt/ros/humble/setup.bash 和 ws/install/setup.bash，再运行 `ROS_DOMAIN_ID=87 PYTHONDONTWRITEBYTECODE=1 python3 runs/extra-task-2/20261012/revision-105555/probe_revision.py runs/extra-task-2/20261012/revision-105555/reproduce-<新标识>`。预计约一分钟，输出目录必须不存在；成功标志 result.json 的 PASSED_SCOPE_LIMITED，失败查看 traceback.txt/driver 日志。会启动并清理自己的 GP/map/离屏面板，未启动 CARLA 或第二 tick owner。主助手自审的[源码/文档差异](../../runs/extra-task-2/20261012/revision-105555/review-diff.patch)与[review](../../runs/extra-task-2/20261012/revision-105555/review.json)记录最终修改范围及文件指纹。

当前 `log/startup-20261012-094145/` 的正常 CARLA/RViz 会话保持旧版运行，未重启、未覆盖配置或未保存布局。新版必须重启相关进程才能加载。关闭补充修订前仍须：保存用户当前布局并获准重启、现场三色灯/折叠确认、实际 CARLA 离网摆车及原始姿态→原规划入口→源诊断、离网场景保存/加载物理回读、受影响换图/取消/安全回归和追加代表运行稳定性证据。旧 30 分钟原版验收不覆盖新版；ET3–ET7 及 S8 待重新验收项状态不变。


## 2026-10-12 断线恢复后的真实联机验收（补充修订尚未关闭）

用户已批准重启并丢弃未保存布局。断线后确认旧进程已退出，使用正常入口重启至 `log/startup-20261012-123947/`，当前物理验收证据位于 `runs/extra-task-2/20261012/revision-105555/live/`。

- `physical-cases-2/result.json`：真实 CARLA 回读、原 SceneManager 服务、原 MoveBase/GP 链路验证离网起点 GP4001、车头方向 GP6004、离网目标 GP4002；三个用例均通过，原成功调用清除故障。车辆位置回读误差要求 <0.1m，朝向半角差正弦 <0.01；没有路网吸附或额外 tick。首次成功源序号亦有真实证据。该报告不单独证明现场灯像素或持续负载。
- `physical-cases-1` 保留为 FAILED：观察器误把上一条 EDITABLE 与当前 STOPPING 上下文组合，过早开始下一次设置。第二轮改为等待同一 task_id 的 FAILED 终态和 EDITABLE，未改生产逻辑或放宽判据。
- `restore-cases-1/result.json`：FAILED。真实保存 v2 包含空目标路网元素和原始初始位姿；加载操作返回 SUCCEEDED、SceneManager epoch=2，但 GP 和 MapSwitchSupervisor 仍为 epoch=1，约15秒后协调器发布 FAULT。不可据操作成功声明完整加载验收通过。原始结果、topic JSONL、scene-v2.json 和启动日志全部保留。
- 根因：SceneManager._restore_delete_next 调用 install_map(document.map) 自增代次；协调器只在换图事务中更新自身代次，GP诊断代次为启动参数。此路径在修订前已存在，此次真实加载验收暴露；未修改其代次/安全语义。
- 当前结论：实现与限定验证通过，真实三种规划失败通过；加载后的代次一致性阻塞补充修订关闭。50项单元/回调与37项安装态诊断检查不替代此失败。待确认统一加载事务方案后修复并重验。


## 2026-10-12 补充修订最终实现及受影响验收

用户确认协调器统一加载/重置事务方案后，已修复真实联机发现的加载代次分裂：MapSwitchSupervisor 独占公共 LoadScene/ResetScene 入口及 epoch 分配；同图加载保存独立请求快照并重启既有数据面，所有模块使用同一新 epoch。SceneManager 经内部恢复状态/提交确认通路执行实体恢复，保留原始坐标，不独立递增公共代次；车辆物理回读匹配后仍保持 STOPPING，只有协调器核验组件就绪并发出同操作/同代次提交确认，才解锁为 EDITABLE 并报告公共成功。运行时蓝图/物理拒绝导致明确 FAILED/FAULT、停止数据面，不伪造 GP 码，不宣称已恢复旧场景；此类失败需要正常重启恢复。

**本轮补充修订的实现与受影响验收完成。** 完整健康评估、权威 GP 实例与事务代次关联、活动行驶能力及 ET3–ET7 不属于本轮关闭范围。原30分钟负载结果仍只适用于原版本；本轮按实际改动面追加加载/生命周期、安全失败路径及24次真实可见转换，不将短时检查宣称为新30分钟长稳。

证据根：`runs/extra-task-2/20261012/revision-105555/`。详细机器报告以 `delivery-review.json`、`result.json` 与各子报告为准。

| 要求/回归 | 实现与采用证据 |
| --- | --- |
| T2-R01 真正三色闪烁、详情/证据折叠 | 安装态 `native-ui-reviewed/result.json` 37项；真实 RViz `live/rviz-after-restore.png`、`live/physical-cases-3/green.png` 与各红灯截图；说明及来源字段折叠，旧源/未接入模块不冒报健康 |
| T2-R02 未规划灰、首次成功绿、重开/重启 | 安装态首成功/重开/初始化故障；真实加载后的 GP 新实例序号0/无故障，现场灰灯；最终干净会话 `live/delivery-session-readback-2/result.json` |
| T2-R03/R04 原始选点到原生结果 | `live/physical-cases-2`、`physical-cases-3`、`physical-cases-final`：三轮真实离网起点 GP4001、错误朝向 GP6004、离网目标 GP4002；第二轮起使用加载事务修复版。请求、运行时接受变换、后续 odom 与原 MoveBase 输入留证；原生成功清除，无路网吸附或额外 tick |
| T2-R05 v1/v2 保存加载与重置 | `live/restore-cases-3/result.json`：v2加载、生成的v1兼容夹具加载、重置连续通过，epoch2/3/4一致；原位姿及离网目标往返保持、每次越过17秒健康窗口；旧v1输入文件不改写。`live/restore-negative-cases-2` 额外验证一枚真实锥筒恢复及坐标 |
| 加载安全/失败/互斥 | 真实并发加载、换图互斥及旧代次目标请求拒绝；无效文件保持当前数据面；不支持蓝图在runtime拒绝后整笔FAILED，控制禁止、油门0制动1、实体清理，GP无伪造故障。单元覆盖超时、错代次、子进程退出、错误物理位置和过期提交确认 |
| T2-R06/R07 未知/旧状态及说明边界 | `native-ui-reviewed`：未知码、多源、旧序号、停更、源重启及历史成功/故障灰灯；证据完整保留，健康未评估/事务代次未核验位于详情。统一加载epoch不等于新增权威GP实例接口 |
| 原任务控制回归 | `live/cancel-cases-after-restore/result.json`：恢复后三次真实任务启动/立即取消、停止及无新增GP故障；不据此声明到点/避障能力 |
| 新版真实可见显示预算 | `live/live-lamp-latency-2/result.json`：零锥筒IDLE下24次原生故障/成功转换，实际RViz灯像素匹配，源首次状态快照发布至截图完成上界 P95=430.370ms，最大450.027ms，满足原P95≤1000ms；不是物理扫描时刻或负载长稳 |
| 自动化/构建 | `restore-fix-adapter-regression.log`：169项Python回归；此前7项C++诊断存储/观察器检查仍适用于未再变化的C++版本；`restore-fix-build.log`及前述四包构建成功。61项定向检查包含在169项内，不重复计数 |

### 保留的失败与边界

- `live/restore-cases-1` 是真实产品缺陷：旧场景独立增代导致约15秒后整体故障；由本轮修复解决。
- `restore-fix-tests-1.log` 的旧回调测试假设 runtime 接受即完成，新增物理回读门后该假设失效；测试改为明确送入后续物理回读，并另测错误位置超时，不削弱判据。
- `live/restore-fix-launcher.log`：旧节点退出未完成，正常入口防重复启动成功拦截；`restore-fix-launcher-2.log`：空恢复启动参数被ROS拒绝，是本轮实现错误，已改为仅恢复时传参并覆盖命令测试。`restore-cases-2` 未走到恢复，不采用。
- `live/restore-negative-cases`：新CARLA只读客户端尚未收到世界帧时枚举为空；独立后续回读确认真实锥筒存在，第二轮加入等待原runtime下一帧的观察屏障，仍要求实体数/坐标和清理全部正确，不自行tick。
- `live/live-lamp-latency`：沿用了旧窗口滚动位置的单像素坐标，实际落在背景；第二轮经实际截图核对灯列，要求匹配连续灯色区域，所有截图保留，不改产品或延迟预算。
- 部分正常数据面SIGINT退出在原组件日志表现为KeyboardInterrupt/exit -2；不混同启动异常。Gtk可选声音模块缺失不影响已实际截图的Qt界面。
- 当前保存的RViz相机仍指向旧区域（渲染区可能为空）；本轮灯色/文本截图只证明相应面板，不声称地图相机已重新配置。用户保存的布局文件、活动地图与原始地图几何未改写。

恢复点包括原 `before/`、`resume-docs-before/`、`restore-fix-before/`；未提交/推送Git，不覆盖用户已有修改。现场读图与三色灯已由助手依据真实截图核验；所有受控消息/回调、实际原生规划、真实CARLA回读和短时显示时延的证据边界分别记录。


最终交付会话为 `log/startup-20261012-131804`，保持运行；实测 epoch1、EDITABLE/IDLE、GP序号0/无结果、runtime故障0、控制禁止、实际油门0/制动1。采用 `live/delivery-session-readback-2/result.json`；第一轮交付观察器在等待启动保护解除时超时，保留失败，不采用。此前运行目录均为历史验收会话。


## 2026-10-12 页面用语与ET7需求补充

用户确认将源实例等五处用语替换为：全局规划本次启动编号、当前场景轮次、诊断状态更新次数、模块运行健康尚未评估、尚未核实诊断是否来自本次启动的程序。显示仍读取原字段，不把epoch改成从零累计的切换次数，不更改诊断灯或控制规则。完整健康与权威启动归属已明确纳入ET7需求，尚未实施；不包含自动重试或GP任务/请求接口扩展。修改前恢复点及本轮验证位于 `runs/extra-task-2/20261012/terminology-135243`。

本轮文案修改已构建安装，并由安装态面板消费当前真实GP消息验证五处名称、默认折叠及点击展开；仅字符串变化检查、288个文档链接及diff检查通过。最终证据为 `runs/extra-task-2/20261012/terminology-135243/installed-result-final.json` 与 `review.json`。第一轮安装态命中了编译过程中旧的说明句，重新编译后核验最终精确文本通过，早期证据保留。当前已有用户选点/规划记录，未重启仿真或现有RViz；当前窗口需重开才加载新版插件。ET7仅补需求，未实施。
