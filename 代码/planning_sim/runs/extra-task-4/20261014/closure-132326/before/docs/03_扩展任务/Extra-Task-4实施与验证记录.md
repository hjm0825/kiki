# Extra-Task-4 实施与验证记录

日期：2026-10-14。状态：**缺陷修复后用户已确认当前使用无问题，本轮人工复验通过；量化时延及快速操作失败分析仍待收尾，ET4 未正式关闭**。ET3 保持 `CLOSED_ACCEPTED_FINITE_SCOPE`，不扩大或重写其验收结论。首轮实现证据保留如下，最新人工结论见第9节。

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

## 7 2026-10-14 继续联合验收

用户授权“继续验收”。本轮证据根为 `runs/extra-task-4/20261014/joint-115624/`。进入本轮时源码与上轮交付指纹一致；原业务会话 `log/startup-20261014-094342` 已是 FAULT、数据面退出，CARLA请求超时。已核对受管进程归属，按正常零参数入口停止、重启，没有把故障会话当作就绪会话。当前道路 bundle 始终为 `6b24386608c97ba59da3f22aa44ccc89eb0af6d154e1eb8f0323ec2e9de0b1a1`。

### 7.1 实际缺陷与修复版本

原实现第一次在当前道路朝向下将锥筒放大到2倍时返回 `DIMENSIONS_MISMATCH`，证据为 `exercise-120140/result.json`。这是产品失败，不能因此前隔离世界通过而忽略。

只读实际回读显示：actor当前yaw约168.34°，缓存box.rotation却仍约179.80°，1倍XY尺寸也偏离基础值。对应 stock 0.9.16 的[BoundingBoxCalculator实现](https://raw.githubusercontent.com/carla-simulator/carla/0.9.16/Unreal/CarlaUE4/Plugins/Carla/Source/Carla/Util/BoundingBoxCalculator.cpp)在网格包围盒组合时旋转extent，并将actor旋转保留到box；结合实际回读，确认带初始yaw创建使本流程取得的局部包围盒不可靠。

修复仅在生产 `obstacle_runtime.py`：新类型先零yaw创建原生网格，关闭physics后，在唯一owner的下一次tick之前 `set_transform` 到请求目标；继续等待真实目标帧确认。没有伪造box、改写真实尺寸、放宽校验容差或改CARLA发行包。原文件及单测已备份到本轮 `before/`；修复范围与SHA见 `revision-1.json`、`revision-1.diff`、`revision-1-fingerprints.json`。新版本重建 adapter 成功，直接回归20项、完整受影响回归 **120项通过**，对应 `neutral-spawn-build.log`、`neutral-spawn-tests.log`、`regression-final.log`。

### 7.2 联合证据和准确结论

| 验证 | 证据（相对本轮根目录） | 结果及范围 |
| --- | --- | --- |
| 四类×0.5/1/2倍、移动、重复创建删除 | `exercise-120656/result.json` | 41次公共场景操作，24次实体/输入检查；四类实际尺寸回读通过，额外3轮创建删除无遗留；该轮输入仅为中心/附近检查，完整几何由后续行补充 |
| 同帧实体与规划包络 | `geometry-120752/result.json` | 4类：actual yaw与场景相符、box局部yaw=0；CARLA snapshot与grid/cloud/odom/applied同帧；点云边界和角点、栅格无外溢检查通过 |
| 精确负例及旧态保持 | `negative-120825/result.json` | 4类重叠拒绝及0/NaN/2.01比例拒绝共7例；固定错误码；只读比较真实actor集合/位姿/尺寸前后相同 |
| 三轮真实数据面重启恢复 | `restore-120830/result.json`、`restored-1/2/3.json` | 3次LoadScene→新epoch→重新生成实体→回读→再次保存；共12次同帧几何检查。world身份或actor身份更新，未复用旧物理对象 |
| 保存字段核对 | `restore-numeric-comparison.json` | 地图、稳定ID、类型、比例、资产版本一致；尺寸差0，位置最大差约0.0000153m，yaw最大差约0.000000533rad。精确浮点字节比较不同的原始结果另留在`restore-content-comparison.json`，不等于几何恢复失败 |
| 真实GUI公共服务链 | `gui-live-2/result.json`、`scaled.png`、`exited.png`、`candidate-*.png` | 安装态生产RViz工具→SceneManager→runtime→CARLA；真实创建3对象、候选状态选择旧对象、角点缩放约1.5、×删除、右键退出后不新增。没有合成服务；自动注入视口鼠标事件，不替代人工手感判断 |
| 完整正常启停后的恢复 | `restore_once-121337/result.json` | 从`log/startup-20261014-120504`完整停止，到`log/startup-20261014-121233`冷启动五项就绪，再加载此前v4文件；四类恢复及几何核对通过 |
| 请求目标→场景→实际实体 | `rotation_strict-121445/result.json`、`geometry-*.json` | 4类×0°/45°/90°，12次均明确核对本次请求yaw/位置/比例，再核对同帧实体、box、点云/栅格。实际输入与几何原始采样另存各case JSON；此前仅actual↔state的rotation结果保留为较弱证据 |
| 移动及版本错配 | `move_version-121549/result.json` | 4类请求目标移动确认；资产指纹错配明确`ASSET_REVISION_MISMATCH`，道路world版本错配明确`SCENE_WORLD_MISMATCH`，两次拒绝后world、epoch、实际实体均不变 |

几何核对是保守矩形包络的一致性检查：点云边距≤0.05m、角点距≤0.06m、栅格外溢容差为一格0.05m；不是精确网格碰撞面或逐格覆盖证明。本轮恢复样本点云边距最大约0.0000127m、角点距最大约0.0000165m。原生车辆接触能力仍引用首轮独立12组接触证据；本轮正常业务会话没有制造车辆碰撞。

服务提交到终态的耗时保留在每条操作中。早期27次编辑中位约110ms、最大167ms；严格旋转12次中位约52ms、最大约917ms。后者的尖峰必须保留，不能只选最快一轮作为“立即生效”结论。这些是有限样本、含测试观察负载的服务耗时，不是鼠标到渲染时延，也不是已批准性能预算。50ms合并周期继续不作端到端承诺。

### 7.3 失败、复审与待办

- `exercise-120044` 使用固定旧地图原点造成首个坐标断言失败。验收工具改为读实际runtime参数后重验；没有改生产坐标变换。此失败与随后真实尺寸缺陷分开标记。
- `gui-live-1` 连续创建和实际缩放成功，但测试把已排序列表中的首个ID误当首次创建对象，导致断言等待失败。只读回读证明正确对象已缩放至约1.5；v2测试在第一次创建时捕获稳定ID，原失败、脚本v1和实际回读保留。
- 两次立即重启被启动器的旧ROS节点发现检查拒绝：`log/startup-20261014-120434`、`log/startup-20261014-121137`。等待旧节点发现消退后正常启动成功；不绕过重复owner保护。`restore_once-121207`和`rotation-121228`因未就绪超时、零次操作失败，完整保留。
- 受管停止/恢复过程中仍有`KeyboardInterrupt`/重复`rcl_shutdown`及非零退出日志；首轮stock退出异常也未在本轮改写为通过。当前节点恢复就绪不等于退出生命周期无异常，相关问题另行核对，未借ET4扩大修改既有启停框架。
- 独立只读复审要求补齐请求目标核对、精确负例、真实旧态与同帧轮廓；这些判据已补测。生产修复及测试协议未发现新增实质源码阻塞。证据复审结论限定于本轮有限用例，不能替代人工操作或全场景碰撞证明。

当前已保留4个`et4-accept-*`测试障碍用于现场确认，主会话为 `log/startup-20261014-121233`。已请求用户核对面板、连续摆放、移动/旋转/统一缩放、框上×与右键退出的实际体验。**尚未收到人工结论；ET4不关闭**。ET6动态运动门仍按原计划在ET6接入后回归；端到端编辑时延与连续高负载资源预算尚未正式固定。后续结论继续追加，不覆盖此次失败记录。

## 8 2026-10-14 人工验收发现长时间操作卡死

用户反馈“开始正常，操作多后无法编辑和创建障碍物”，因此人工验收未通过，ET4继续OPEN。证据根：`runs/extra-task-4/20261014/edit-stall-125237/`。现场保留后只读核验：SceneManager仍EDITABLE、五项ready、无fault；已有18个障碍，最近`delete-2-167`已SUCCEEDED。不是以进程存活推定UI正常。

根因：RViz工具将终态结果放入`std::map<operation_id,...>`，超过100条时按ID字典序删除首项，且在删除后才匹配当前请求。新delete ID排在已有upsert ID之前，或数字序号跨位数，均可能把刚收到的成功结果删除，使前端永久保留pending，阻断创建与编辑。

修复限于RViz包：新增有界结果缓存，按到达顺序保存最近100项，按epoch＋ID匹配后消费；换场景清空旧结果。FAILED结果仍完整回读，10秒未知结果继续阻止重复提交，未假设成功、修改公共接口或CARLA。修改前源码和文档备份见`before/`；中途诊断打印已移除。

旧/新版同条件GUI协议对照均先在RViz节点收到120条历史终态，再执行连续摆放、选中、统一缩放、×删除、右键退出。`old-controlled/result.json`为FAILED（仅一次创建，停在正在应用）；`new-controlled/result.json`为PASS_GUI_PROTOCOL_ONLY（5次upsert、1次delete，缩放1.5）。这使用隔离域合成服务，只验证前端协议，不冒充CARLA验收。`final-build.log`构建成功，`final-tests.log`两组共8个gtest通过；新增4例覆盖字典序删除、1500次序号递增、epoch/FAILED和去重淘汰。

初期`before-fix-repro`、`after-fix-repro`、`after-fix-diagnostic-2`等失败均保留。`instrumented-repro.log`表明这些测试在旧通知尚未消费完时就执行后续断言，不能单凭该轮count=1归因缓存；修正测试发布节奏并加入120条接收前置断言后才做上述对照。`diagnostic-probe-build.log`曾编译失败，随后运行的旧测试二进制结果为INVALID_OLD_TEST_BINARY，不能算新版本证据。缓存仍有100条容量边界，超量无关消息与极端延迟不由本次有限回归作无限保证。

重载前通过公共SaveScene两次保存18对象，`user-scene-before-reload-v4.json`与`user-scene-final-before-stop-v4.json`全文一致；`save-scene-result.json`、`verify-scene-result.json`均PASS。真实连续操作复验及重载恢复结果继续追加；当前不据协议对照关闭ET4。

### 8.1 真实连续操作与场景恢复

正常入口已由`log/startup-20261014-121233`停止并启动`log/startup-20261014-130624`，等待旧进程和节点发现退出，没有绕过唯一owner保护。只在新会话的测试对象上操作，用户原场景保存在上述文件。

- `live-stress/result.json`仍为FAILED：49次移动手势后，第50次目标位置未在5秒内观测到；收到104条成功通知、无失败通知。`live-failure-status.log`与`live-failure-operation.log`显示后端仍EDITABLE、五项ready、104号成功。该轮未记录当时前端状态，不能据后端成功认定产品正常，也不能断定该失败仍由缓存导致。
- 生产代码没有因该轮失败再改动。检查发现旧压力脚本只等后端位置，然后发下一次按下；生产工具在pending时会忽略新的按下。强化脚本改为观察真实前端完成状态后再按下，并记录前端状态与最终位置。该调整限定了测试范围，**不证明快速连续按下无丢失或无停顿**，前一失败保留待人工复核。
- `live-stress-strict/result.json`为PASS_LIVE_GUI_SERVICE_CHAIN：真实RViz工具→公共SceneManager→runtime→CARLA，110次移动手势、**228个当前epoch内不同ID的障碍成功操作**、0个障碍FAILED；跨越原现场167次操作后，目标×删除和再次创建成功。删除核对目标稳定ID消失、其他ID集合不变；操作ID全量保存在报告。没有合成服务、直接actor修改或放宽尺寸判据。
- `restore-scene-result.json`为PASS：公共LoadScene恢复原场景至epoch2，重新保存`user-scene-after-reload-v4.json`并核对全部18个稳定ID、类型、模型、比例、资产版本、地图；尺寸差<0.005m、XY差<0.01m、yaw差<0.1°。同时核对车辆配置/初始位姿、目标点、控制、仿真设置和场景名；恢复后五项ready、EDITABLE、无fault。测试对象由正常场景恢复替换，未覆盖原始用户备份。

最终变更与指纹：`fix.diff`、`fix-fingerprints.json`；独立复审及证据分类：`review.json`、`evidence-classification.json`。完成本次确定性缓存缺陷修复及有限复验，**ET4保持OPEN，待用户重新人工验收，尤其快速连续操作**。本轮不宣称退出生命周期、无限负载、任意消息洪泛或端到端时延通过。

## 9 2026-10-14 用户人工复验通过

缓存修复重载、原18障碍恢复后，用户先反馈“现在可以操作了”，随后询问缩放上下限。已核对前后端均限制为固定基础资产的0.5～2倍、XYZ统一缩放；说明这是当前程序范围，不是单比例缩放概念本身的上限。用户随后明确反馈：“那我现在使用没有发现问题了”。据此登记本轮人工复验为 **PASS_REPORTED_CURRENT_USE**，不再将现场反馈列为未收到。

该反馈证明用户本轮实际使用未发现问题，不推定用户逐项执行了全部测试，也不等于量化时延或无限高频输入通过。第8.1节的快速操作FAILED及原因未定结论继续保留；按完成回读节奏进行的228次成功不替代该失败分析。当前0.5～2倍范围保持，用户未要求扩大比例或变更尺寸规则。

本次只更新验收状态及文档索引，不修改源码、运行场景或历史原始证据。人工结论及修改前备份：`runs/extra-task-4/20261014/manual-acceptance-131903/`。ET4人工复验通过；正式阶段关闭仍待量化时延与上述快速操作失败技术收尾，ET6接入后操作门继续按原计划回归。ET3关闭状态不变，未启动ET5。
