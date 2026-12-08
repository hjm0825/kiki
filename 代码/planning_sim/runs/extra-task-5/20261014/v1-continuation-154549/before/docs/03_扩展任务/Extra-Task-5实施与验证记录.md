# ET5 实施与验证记录

2026-10-14。**ET5 OPEN：首轮选边、逐边属性及兼容实现已完成，有限验证通过；V1 未通过，V2/V3 未进入。**

本轮依据用户“按推荐”批准的[首轮方案](Extra-Task-5原生链审计与首轮实施方案.md)第4节。用户另要求独立改道、完整车体边界约束的修复时间先确认；本轮未修改原生规划算法、tracker 或几何生成器。

证据根：`runs/extra-task-5/20261014/implementation-143852/`。修改前恢复点在 `before/`、`before-manifest.json`；差异以该基线为准，不能将工作树原有修改算入 ET5。

## 1. 实现与证据映射

| 需求 | 实现 | 本轮证据与限制 |
| --- | --- | --- |
| 道路线直接选中、明确工具、交叉消歧 | 道路页/点选按钮使用现有 RViz Interact；保留障碍工具入口；单边高亮、交叉单独候选、epoch 清缓存 | `gui-8/result.json`：实际视口直线、曲线、交叉、两档缩放通过；合成服务端，DPR=1，不能外推真实全地图或 HiDPI |
| 点击反馈可靠接收 | 现有 InteractiveMarkerServer feedback QoS 深度从1改为10；保留 BUTTON_CLICK 判据 | gui-6 收到发布事件1/4/3/1/5而面板未选；改队列后 gui-7/8选中。仅证明该短事件串，不承诺任意负载零丢失 |
| 逐边模式/速度回读与编辑 | RoadSegmentConfig 增加 obstype/maxspeed 和 set_* 意图位；UI mode0/1/2、旧异常值显示、速度直接输入及0.05步进 | `gui-8`实际 Preview 请求核验；初始化宽度、组合无效输入、只改宽度保留旧3/12值通过 |
| 编辑范围及兼容 | 新速度0.1–8m/s且有限，模式0–2；未编辑属性保持原值，Get意图位false | `adapter-tests-1.log`：417 passed；25旧包、4896条安装态 ROS 消息序列化通过 |
| 持久化身份 | 新道路manifest v3，六字段配置；schema2保持旧四字段/旧hash；拒绝降级字段绕过；场景仍v4 | `existing-bundles.json`、道路配置/包与world_loader测试；真实v3属性事务及旧v2场景恢复另见下文 |
| 真实属性事务 | l_104只改maxspeed为0.2；保留模式、宽度、其他边及物理路面；旧epoch拒绝 | `v1-series/result.json`保留 Preview/Apply/Operation/Get；新bundle `d092044c…`，物理xodr hash仍`3ecf0577…`；事务通过不等于V1通过 |
| 原生限速 V1 | 保持tracker0.25；通过公共服务设置起终点/任务，原始PlanningInput及TrajectoryInfos留存 | 本轮系列失败，详见第3节；不能宣称原生严格限速、绕障或车体约束通过 |

构建：`build-3.log`三个受影响包成功，后续 RViz 最终为`build-10.log`。`rviz-tests-final.log`的两个 CTest 套件通过。独立 UI/backend review 的已发现问题已修复，当前未发现 UI/backend 阻塞项；V1观察器与恢复问题仍如实登记。

## 2. 失败记录与适用边界

- `build-1/2/5.log`分别保留缺少Qt头及新探针回调签名编译失败；后续成功不覆盖它们。
- gui-1 缺少 xvfb-run，未安装系统组件；改用现有 DISPLAY=:1、隔离 ROS 域75。
- gui-2/4投影误用了带边距父窗口尺寸；gui-3使用旧二进制；对应 classification 文件记录证据无效原因。
- gui-5/6为实际点击发布正常而面板漏选；现有反馈队列修复后消除。gui-7候选实际生成，但测试未显示道路页导致可见性断言失败；gui-8显示正确页面，原判据保留后通过。
- `save-scene-result.json`为旧 ROS 数据面已退出后的保存超时。用户明确确认之后没有新场景修改，并授权“恢复 ET4 的21对象场景”；使用 ET4 原保存文件，未覆盖它。
- 当前仍缺真实道路/障碍反复切换与完整ET4手势回归、候选控件手工确认、HiDPI及用户现场体验。隔离探针不替代这些验收。

## 3. V1 首次有限试验：未通过

冻结配方：l_104反向遍历（车辆仍前进），参数位置0.7→0.3，mode0；计划0.2/0.4/0.6m/s各3次，单任务60秒，tracker0.25保持。首档未通过，0.4/0.6未运行；跨边、模式1绕障及低速障碍停车交叠均待验证。

1. `v1-series/speed-0.2/`在Get前置回读超时，未启动驾驶任务。观察器串行执行CARLA采样与ROS接收，阻碍响应处理；不能归为原生限速失败。实际属性事务已成功。
2. `v1-single-retry/`改成持续ROS接收后，取得1次真实SUCCEEDED、204条轨迹、峰值0.20000000298023224m/s、零捕获collision事件及无身份变化。但脚本将LP目的地直接与请求目标比较，忽略原生goal_location_shift，故原结果仍FAILED，不追改成PASS。
3. 原生源码LP1523–1544用阶段路径末段切线及goal_location_shift移动目的地；该次204条记录的偏移均约0.03m，基于原始PlanningInput的诊断残差最大约1.36e-14m。观察器修正为“任务goal严格匹配 + 实际阶段终点/切线/参数关联”，未改变被测输出或速度门。
4. `v1-single-final/`在`/local_path_planner/get_parameters`实际参数回读超时，零新任务样本。分类为PRECONDITION_TASK_OR_EVIDENCE_FAILURE；未用硬编码0.03冒充实际回读，停止该系列。

因此当前既无完整V1通过结论，也无已确认的原生速度超限反例。一次峰值诊断不能代替三次及完整矩阵。后续先查明参数响应超时并完成观察器/恢复流程验证，再建立新的试验版本。所有旧失败和各次 `script-used.py` 保留。

观察器新增逐点有限性、符号/幅值、实际manifest/Get/world/tracker/空场景、FORWARD、任务epoch/目标/时间等门；身份变化立即阻止进一步测试操作，安全取消独立允许。StartTask响应不确定时尝试从新TaskContext识别本轮任务，否则记UNKNOWN停止。通过状态只能用于捕获样本，不能证明无ROS丢包或未采样物理帧全部安全。

## 4. 场景恢复

首轮正常启动后，`restore-scene-result.json`确认ET4的21对象恢复通过。V1属性事务会提交新的精确bundle，旧场景随后直接LoadScene被既有SCENE_WORLD_MISMATCH规则拒绝，记录于`v1-series/restore-scene-result.json`。这暴露了测试恢复流程缺步骤，不能算原场景丢失或恢复成功。

修正路径为正常停机→核验原manifest与场景中bundle/map/world三身份→备份当前指针→使用既有commit_active_map恢复原启动配置→正常启动→公共LoadScene并SaveScene逐项回读。恢复证据位于`final-restoration/`；最终状态须以该目录的实际恢复结果为准，不能只以指针写入为准。

最终 `final-restoration/restore-scene-result.json` 为PASS、21对象逐项匹配；`final-readback.json`独立核对实际CARLA OpenDRIVE哈希、原bundle/map身份、21个稳定ID、EDITABLE/停稳/无任务控制授权（TaskContext.control_allowed=false；未单独读取ControlLease）及tracker0.25均通过。正常仿真保持运行，加载的是新UI与原ET4场景。后续参数回读诊断与V1仍需新一轮证据。

## 5. 能力缺口与下一设计门

独立改道指遇阻后在路网中选择另一条可行路线。当前mode0/2共用局部停车，move_base后续重规划没有按这两种mode区别，故不能承诺mode2独有改道能力。

完整车体边界要求整个车身及转弯扫掠留在可行驶道路内。当前候选横向偏移检查未扣除车体半宽，障碍轮廓检查也不能代替道路包含检查；车头/车尾转弯扫掠缺完整约束。属于源码能力缺口，尚未证明所有场景都会越界。

建议先排除V1观测阻塞并完成现版有限验证；完整车体约束在ET5内单独原生版本、V2撤限之前修复并重验；模式2独立改道单列后续阶段。**此排期为建议，待用户确认，不构成算法修改授权。** V2/V3继续独立设计门，当前0.25限速及所有故障保护保持。

继续入口：本记录→首轮方案第4节→`v1-single-edge-protocol.json`与失败原始证据。旧 `run_v1_series.py`的直接LoadScene finally已证实不足，不应直接重跑；后续使用新版本恢复流程并独立review。

## 6. 2026-10-14 后续范围决定

用户明确确认当前阶段暂时允许车体实际越界；完整车体边界约束暂缓，独立路网改道后续再做。第5节排期建议已被本决定取代，当前不预设车体约束修复排期，V2范围仍须单独设计确认。原生缺口继续披露；旧试验及V1未通过结论保留，新试验另冻结更新协议，碰撞/物理异常与速度等门不变。当前需求及契约已同步。备份、原文与诊断：`runs/extra-task-5/20261014/scope-and-v1-153128/`。

本轮只读参数诊断：当前正常场景前台回读LP两次、tracker一次均成功；固定20次后台客户端请求全部成功、超时0，节点图未发现同名LP重复。证据为上述目录的`parameter-diagnosis.json`与`background-parameter-diagnosis.json`。仅证明当前空闲状态可回读，不证明此前超时根因已修复，不改V1未通过结论；下一轮需区分地图切换/任务后状态、客户端发现和回调调度。当前未修改生产代码、参数、地图或21对象场景，也未重新启动驾驶任务。
