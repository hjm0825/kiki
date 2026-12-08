# Extra-Task-4 实施与验证记录

日期：2026-10-14。状态：**首版实现完成，待联合验收；ET4 未关闭**。ET3 保持 `CLOSED_ACCEPTED_FINITE_SCOPE`，不扩大或重写其验收结论。

本轮依据用户确认的“单一比例缩放，不扩展 CARLA”及“按最小 ROS/v4 方案继续实现”。需求见[ET4需求](Extra-Task-4静态障碍形状与尺寸编辑需求与验收标准.md)，公共接口与保存格式批准范围见[实施方案第7节](Extra-Task-4实体能力审计与实施方案.md#7-拟议最小ros接口与场景兼容变更)。原独立 XYZ 拉伸及独立高度调整已撤回。

## 1 实现结果

- 面板仅保留障碍物类型、创建按钮及操作提示。类型为锥形筒、长方体、正方体、球形；稳定 ID 自动生成，资产代码为内部映射。
- RViz 创建候选随鼠标移动，点击地面连续摆放。点击已放置对象选中编辑；右键退出候选后，地面点击不再创建。尺寸框四角使用同一比例同时缩放 XYZ，保留移动和 yaw 旋转，左上角 × 删除。
- 拖动直接发送修改，无额外应用按钮；同一时刻最多一个请求，后续拖动合并为最新意图。显示依赖后端确认，不提前把未完成的实体修改判成功。候选仅为编辑提示，不产生物理实体。
- `UpsertObstacle.srv` 增加 `shape_type`、默认 1 的 `uniform_scale`；`ObstacleState.msg` 增加类型、比例、资产版本。新保存为 v4，读取兼容 v1/v2/v3，保存实际尺寸与固定资产版本。旧文件不原地升级；旧锥筒在用户主动缩放时转入新资产路径。
- runtime 保持唯一 actor 写入者和 tick owner；SceneManager 保持唯一场景事实来源。新增事务由既有 tick 的真实快照推进，不另建 tick 线程。创建/移动/缩放/删除/初始位姿在帧确认后完成；缩放受控替换保留旧 actor 直到新 actor 确认，再确认旧 actor 消失。
- 本地 `flock` 将物理编辑、任务运行与换图/恢复串行化，防止跨进程仅靠缓存状态产生竞争。锁不保存场景数据，不新增服务或进程。任务只有取得新鲜的里程计和应用控制回读、确认停止后才释放。RPC 结果未知或清理/回滚无法确认时进入 FAULT 并保留所有权，不伪造恢复成功。

源码入口：`ws/src/carla_sim_rviz_panel/src/{scene_panel,obstacle_tool}.cpp`；`ws/src/carla_sim_adapter/carla_sim_adapter/{obstacle_shapes,obstacle_runtime,scene_interlock,runtime_node,scene_core,scene_manager_node,map_switch_supervisor}.py`。ROS 消息位于 `ws/src/messages/carla_sim_msgs/`。

## 2 资产和使用边界

CARLA 0.9.16 原发行包保持不变。新障碍使用原生 `static.prop.mesh`，创建时设置单一 scale；用 mass=1 创建可移动、带碰撞的组件，立即关闭物理模拟，使其保持静态且可受控移动。mass=0 的早期试验不能正确移动，已记录失败，未采用。

| 类型 | 基础资产 | 1倍实际包围盒尺寸，米 |
| --- | --- | --- |
| 锥形筒 | `SM_TrafficCones_01` | 约 0.8825 × 0.8825 × 1.1333 |
| 长方体 | `SM_Box01` | 约 0.6525 × 0.6525 × 0.6915 |
| 正方体 | Engine Cube | 1 × 1 × 1 |
| 球形 | Engine Sphere | 1 × 1 × 1 |

当前长方体是固定比例箱体，底面为正方形、高度略有不同，不能拉成长条。统一比例范围为 **0.5～2.0**，不会提供独立轴或独立高度手柄。runtime 检查本地服务端版本及这四项资产的 8 个 uasset/uexp 文件 SHA256；远端或资产版本无法验证时拒绝新类型，不能推断任意 CARLA 安装均受支持。

RViz 显示与类型和实际尺寸对应的几何示意，不是资产贴图的完整复刻。规划输入复用实际 actor 包围盒生成保守矩形占用；球形/锥形不能把此矩形解释为真实圆形轮廓。缩放贴地、底面中心保持。实际物理碰撞仍来自 CARLA 原生资产。

拖动请求合并周期 50 ms；这是发送调度，不是端到端时延承诺。runtime 每阶段最多等待 10 帧，物理事务墙钟 5 s，SceneManager 8 s，GUI 10 s 后提示结果未知。时延和资源正式阈值仍须在联合验收实测。

## 3 需求到证据映射

本节路径均相对证据根目录 `runs/extra-task-4/20261014/uniform-scale-103228/`。

| 要求 | 实现与当前证据 | 未覆盖的正式验收 |
| --- | --- | --- |
| E01 面板简化 | ScenePanel 源码审阅、插件构建 | 正常启动后的现场面板验收 |
| E02 全类型统一缩放 | ObstacleTool + 资产白名单；原生 4类型×3比例、安装态 runtime 12组；GUI 角点 1.5倍 | 各类型现场手感、全部视角操作 |
| E03 合法尺寸、真实反馈 | 非法比例拒绝；事务等待、回滚/未知故障单测；安装态拒绝0/NaN/2.01 | 拖动端到端时延与故障显示联合验证 |
| E04 重叠与操作门 | 自车/障碍重叠拒绝；runtime 与 SceneManager/换图互锁单测 | 业务任务、保存、换图竞争实机回归 |
| E05 受控替换/清理 | 保留旧 actor、确认替换、真实消失；故障注入单测；真实 runtime 替换/删除 | 长时间多次替换资源稳定性 |
| E06 v4 保存/恢复 | 四类往返、旧 v1/v2/v3、资产版本拒绝单测；恢复转发/回读实现审阅 | 完整保存→重启→恢复及新 actor ID 实机核对 |
| E07 连续摆放 | `gui-protocol-final/result.json`：连续创建两对象 | 正常 CARLA 会话各类型重复操作 |
| E08 右键退出 | 最终 GUI 退出后点击不新增；`candidate-exited.png` | 正常会话现场操作 |
| E09 单体选择 | 候选状态点击已有对象选择，不新增第三个；`selected.png` | 多对象及不同相机视角 |
| E10 框上×删除 | 最终 GUI 删除1个、余对象保留；后端真实删除独立验证 | GUI→SceneManager→CARLA 联合确认 |
| E11 即时编辑同一权威链 | 安装态 runtime 实际帧回读、GUI请求合并/晚到回复处理、互锁单测 | 完整规划栅格/点云与碰撞同步、时延预算 |

## 4 已执行验证

| 证据 | 结果与准确范围 |
| --- | --- |
| `build-2.log`、`build-final.log` | ROS消息构建成功；最终 adapter、RViz panel 构建成功。最终构建耗时约22.5秒，不是性能验收 |
| `affected-tests-final.log` | **119 passed**：scene_core、obstacle_runtime、scene_pose_flow、task_phase_integration、map_switch_supervisor、s7_runtime_services、scene_path_visualization、task_recording |
| `panel-regression.log` | **4 passed**：既有全局规划故障观察器回归 |
| `native-session-4/probe/result.json` | `PASS_LIMITED_DIMENSIONS_MOVEMENT_CLEANUP`：12组资产尺寸/移动/静态保持/删除；仅有限原生能力 |
| `native-contact-session-1/probe/result.json` | `PASS_LIMITED_NATIVE_CONTACT`：12组原生车辆接触，碰撞事件归属和冲量、障碍静态保持；不是生产链联合验收 |
| `production-runtime-session-3/probe/result.json` | `PASS_LIMITED_RUNTIME_INTEGRATION`：安装态真实 runtime 服务、唯一tick、12组创建/替换/移动/重叠拒绝/删除；初始位姿帧确认；旧锥筒主动缩放至0.75；非法比例拒绝 |
| `gui-protocol-final/result.json` | `PASS_GUI_PROTOCOL_ONLY`：真实 RViz 工具渲染、合成 ROS 服务对端；连续摆放、单体选择、1.5倍缩放、×删除、右键退出；不包含 CARLA |
| `gui-protocol-final/scaled.png` | 直接捕获 RViz RenderWindow，已目视核对障碍、蓝色尺寸框、四角手柄、旋转柄、左上角×实际可见；不是桌面其他窗口截图 |
| `review-final.json` | 独立只读复审限定于实现状态机/失败门/GUI生命周期及测试真实性；不代替物理或人工验收 |

隔离物理试验使用独立 CARLA 2100端口及ROS域74，GUI协议试验使用域75；未用业务2000端口世界或域173作为试验场。GUI合成服务仅检验协议，不在其结果上推断物理能力。原生能力探针与安装态 runtime 证据分别保存。

## 5 失败与限制保留

- 早期原生试验包含启动等待失败、使用过时 actor 观察导致的清理判据失败，以及 mass=0 无法移动。原始 `native-session-1/2/3` 保留；后续修订另存，不覆盖失败。
- 物理探针断言通过后，独立 stock CARLA 在 SIGTERM/Vulkan 退出清理时仍出现 **退出码 -11**，日志及崩溃资料保留在各 session。不能把实体功能 PASS 写成服务端启停生命周期通过；正式联合验收需单独核对正常入口停止。
- 安装态第一次试验网格高度参数不足，初始化失败；`production-runtime-session-1` 保留。后续配置修正、服务测试另存2/3。
- GUI早期有 Snap库冲突、测试窗口未初始化、工具析构读取已销毁属性导致崩溃；已分别处理环境/测试入口/产品析构。另有 QWidget 被原生渲染窗口遮挡的问题，最终改为 Ogre 屏幕图形。4/5轮协议成功不代表可见性成功；6轮桌面截图被其他窗口遮挡，不能作渲染证据。最终轮直接读取渲染缓冲。
- `remaining-tests-1.log` 记录旧同步测试调用异步接口的10个失败；`remaining-tests-2.log` 记录测试协程过早唤醒及旧错误码断言的4个失败。测试改为显式外部帧驱动后才唤醒等待服务，增加确认前不得完成断言；未让测试实现产品缺失的功能。
- ET4仍缺完整业务会话联合证据：实际GUI与SceneManager/runtime/CARLA/规划输入同跑、v4保存重启恢复、关键操作至少3次、端到端时延/资源与人工交互验收。不能以分层测试相加宣布阶段关闭。

## 6 恢复材料与复现

本轮未提交/推送 Git，保留原有 dirty worktree。修改前源码位于证据根的 `source-before/`，最初十项指纹在 `implementation-inputs.json`；需求收敛前备份在 `before/`，本轮报告前治理文档备份在 `control-before-implementation-report/`。本轮专属差异与最终文件指纹见 `implementation.diff`、`implementation-result.json`，避免把既有ET2/ET3修改算作本轮成果。

构建复现：在工程根执行以下命令，通常几十秒到数分钟；主动验证日志应另存新文件，构建内部日志自动位于 `ws/log/`。成功标志为各选定包 `Finished` 且无失败；失败时读取首个有效编译错误及对应包日志。

```bash
source /opt/ros/humble/setup.bash
source ws/install/setup.bash
cd ws
colcon build --symlink-install --packages-select carla_sim_msgs carla_sim_adapter carla_sim_rviz_panel --event-handlers console_direct+
```

接口和插件均已改变，**正常业务会话需整体重启后使用，不能混用旧节点与新消息库**。本轮未替用户停止业务会话。现场操作仍复用工程根零参数 `./stop_simulation.sh`、`./start_simulation.sh`，按既有[启停说明](../04_使用与维护/一键启动与停止使用说明.md)执行；输出位于新 `log/startup-*` 会话。启动耗时取决于CARLA与地图，成功需看到模块就绪并进入可编辑态，不能仅以进程存活判断。

进入 FAULT 且物理结果未知时，不重复点击创建/移动来掩盖未知结果；保留日志，通过受管停止/重启恢复。互锁文件依靠进程退出释放，不手工删除锁文件绕过互锁。下一轮联合验收须保留正常启动会话及用户现场结论，届时再判定ET4是否可关闭。
