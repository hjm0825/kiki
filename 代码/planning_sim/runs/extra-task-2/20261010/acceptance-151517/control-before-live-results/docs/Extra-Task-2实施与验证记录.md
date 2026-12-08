# Extra Task 2 实施与验证记录

日期：2026-10-10（Asia/Shanghai）  
状态：**已按确认方案实现并完成部分验证；完整 ET2 联机验收未完成，阶段保持开放。**  
范围：[需求](Extra-Task-2模块状态首页与全局规划故障需求与验收标准.md)、[基线 v1.3 / D14–D15](Extra-Task-2至7阶段需求基线与决定记录.md)、[已确认设计](Extra-Task-2模块诊断来源审计与实施设计.md)。

本轮授权：用户确认“成功后清除故障”，随后要求“方案定好了就开始修改代码”。按最小四包方案实施；不延伸到任务/请求关联、move_base、业务规划或控制能力。独立源码审查和主助手证据复核已执行。实现状态见[机器报告](../runs/extra-task-2/20261010/implementation-141754/result.json)。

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
| 四页、折叠和 11 个模块 | 模块状态、地图/道路、障碍、任务/记录；区域标题保留摘要；已有基础回读和未接入范围逐行说明 | 实际插件四页和 600×650、900×740 离屏截图；准确定位 GP 折叠按钮后触发真实故障，隐藏详情时摘要继续更新；实际 RViz 窗口/DPI 仍需现场确认 |
| 诊断不得改变业务能力、安全门 | 诊断初始化/捕获/发布异常隔离；展示层没有控制写入或安全锁清除权限 | 实際诊断参数类型错误产生 `GP_DIAGNOSTIC_INIT_ERROR`，原 GP 仍返回非空真实路线；既有适配器 141 个测试回归 |

变更仅涉及 `communication_msgs`、`route_planner`、`carla_sim_rviz_panel` 和 `carla_sim_adapter` 的两个 launch 文件。原始 755 个源码文件中 10 个修改，新增 6 个；其余 745 个原文件字节不变。修改前副本和[实施补丁](../runs/extra-task-2/20261010/implementation-141754/implementation.patch)已保留，不重置或覆盖用户的 AGENTS/template 改动。详见[源码核验](../runs/extra-task-2/20261010/implementation-141754/source-integrity.json)。

消息 schema_version=1，共 16 字段，不含 task/request/action 标识。初始无记录与成功清除可区分；取消、超时或恢复收包本身不清除。没有任务关联意味着任何一次原 GP 成功都能清除展示故障，不能据此清后端安全锁。历史失败记录继续保留。

## 验证结果与原始证据

证据根：`runs/extra-task-2/20261010/implementation-141754/`。

| 层级 | 结果 | 证据 |
| --- | --- | --- |
| 源码/语法/差异 | 修改范围受控；Python AST 解析及 diff 检查；原服务、任务 schema 与业务包保持原字节 | `source-integrity.json`、`implementation.patch` |
| 原码映射 | 52/52 原枚举、中文原因及审计目录一致；静态映射通过，不是 52 类全部真实触发 | [码表报告](../runs/extra-task-2/20261010/implementation-141754/gp-code-coverage.json) |
| 构建 | 工作区 28 包构建成功；后续 UI 小修再次重建面板；没有系统安装或逐包 make.sh | `build-workspace.log`、`build-final-affected3.log`、`build-final-ui-title.log` |
| 单元/回归 | 188 个业务及边界用例，无错误/失败：新增 6、GP 原测试 35、首因库 6、适配器 141 | [测试摘要](../runs/extra-task-2/20261010/implementation-141754/test-summary.json)、`tests-final-layout.log` |
| 工具测试摘要 | colcon 总计 437 tests、0 errors、0 failures、69 skipped；包括 CTest 包装和生成消息 lint，不等同 437 个独立业务用例 | 同上；69 项生成消息 cppcheck 跳过明确保留，不计作通过 |
| 安装态 | 新消息实际可导入/显示；algorithm launch 参数可解析且包含 scene_epoch；实际 pluginlib 加载已安装 ScenePanel | `install-entry-check.log`、最终探针 |
| 隔离真实消费者 | `ros-probe-8` 的 44 项检查 PASS_SCOPE_LIMITED，所有自有进程正常清理 | [探针结果](../runs/extra-task-2/20261010/implementation-141754/ros-probe-8/result.json)、`source-messages.jsonl`、`ui/ui-events.jsonl`、`gp-*.log` |
| 负向/恢复 | 实际请求和初始化错误、停更、实例重启、诊断设施错误、面板关闭重开均留证；失败历史未删除 | [负向报告](../runs/extra-task-2/20261010/implementation-141754/negative-evidence.json) |

真实链路探针使用安装态 GP、原地图服务和通过 pluginlib 加载的实际 ScenePanel，用测试 ROS node 调用原 `connectRos()`；Qt 使用 offscreen 平台。它不创建 CARLA 客户端、不调用 tick、不合成原规划成功或故障。路线成功选择原业务地图已有可通行直线边 l_110（p_365→p_366），按原方向和切线构造请求，并要求返回非空路线/TSP。完整 RViz DisplayContext 和 CARLA 物理运行未在本轮验收。

最终 37 个源状态转换延迟样本的 P95 为 **13.655 ms**，度量是“同机源快照生成→离屏面板标签采样”；不是内部故障最初发生→用户可见像素，也不是满载 CARLA/RViz 指标。分布、最大值和逐样本数据见[延迟报告](../runs/extra-task-2/20261010/implementation-141754/latency-summary.json)。2.5/5 秒仍是 GP 消息通路的探针预算，正式参数门未关闭。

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

ET2 剩余门：真实 CARLA/RViz 消费和窗口缩放；真实 ET1 换图/回滚、计划停止/取消及安全锁存保持；原生离图、拓扑、障碍封路、TF/地图服务故障等类别；消息多源/矛盾注入与候选溢出实测；完整故障目录的严重度、安全动作和恢复证据；真实负载预算固定及完整 T2 回归。冷启动同 epoch 的事务代次未核验、完整事件历史未接入，其余模块健康保持已披露的灰色/未知。

S8 原生障碍减速停车继续待重新验收。ET3–ET7 没有在本轮自动开启；本轮不修改安全门阈值或补偿业务算法以制造通过。
