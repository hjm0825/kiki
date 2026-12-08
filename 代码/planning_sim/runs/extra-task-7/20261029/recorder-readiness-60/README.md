# ET7 检查点60：任务启动前的录包准备协议提案

2026-10-30：用户已明确批准本方案及10秒预算，进入实施；同时批准短时卡顿按实际影响验收，保留历史事实与业务安全门。下文“待确认/尚未授权”为方案形成时的历史状态，以本条为准。[批准与修改前指纹](approval-20261030.json)及`before/`保存本次六份输入，含原未提交修改；仅定点恢复，不覆盖后续变更。测试与运行结果分别追加，批准不等于实现或验收通过。新增内部协议仅限同一数据平面代号，公开StartTask/CancelTask字段保持。

当前实现：s7基础设施launch为scene/recorder生成同一个UUID，内部PrepareTaskRecording服务按该代号命名；scene以操作序号及10秒单调时钟截止时间等待，回执匹配后重核依赖并执行原action路径。recorder先建任务目录/启动具名bag，逐项核全部原bag_topics的订阅/类型/QoS与活动模拟clock。取消序号退休，旧请求不能复活；准备阶段不计入执行轨迹/控制统计。新版manifest为schema2，准备证据及execution_started参与完整性；原历史格式保持原义。正常准备取消为CANCELED且不冒报模块损坏，真实bag/写盘失败仍报告；显式禁用录包不冒充ET7完整档案。

验证进行中：2包构建通过（build-01.log）；初轮7失败/122通过中，QoS返回类型差异已修复、fixture补原tracker消费禁控准备上下文；第二轮仅QoS系统默认枚举fixture未解析而失败（1失败/128通过）。已实测本机真实发现图解析为AUTOMATIC/兼容，fixture使用同样实际值；随后全适配器921项通过（regression-01.xml/log）。后续补取消正常结果与真实记录错误区分，定向结果见targeted-03。旧失败日志保留，不覆盖。

联机预声明：使用本目录probe-live-recording.py启动一次自有正常会话，经公开SetInitialPose/SetGoal/StartTask完成原10m任务；探针不启动bag、不提供就绪信号、不在StartTask前等待bag。逐流核实际最早20条业务输入payload和TASK_ACCEPTED是否存在于原始bag，并核新版准备证据、原任务终态及归档完整性；这是录包启动链验证，不替代150m基线、道路组合或最终长稳。运行上限480秒，观察流256MiB；原会话日志/录包预计小于2GiB，超限停止自有会话；正常停止入口最多150秒。源文件运行前后指纹核对，生产源码冻结。宿主无仿真进程/2000端口占用、注册为空、GPU可用，见preflight-live.json。结果写独立live-01，失败保留；原始流/恢复点至少保留至ET7验收及回退/争议结束，2026-11-30复查，不自动删除/迁移。

## 2026-10-30 实施结果与边界

已完成获批的录包准备实现、两包构建和最终适配器回归：[921项通过](regression-02.xml)（23.17秒）；版本及本次自审见[implementation-review.json](implementation-review.json)。负向测试覆盖身份错配、迟到回执、取消、10秒截止、依赖失效、写盘错误和缺必需话题；为真实方法/实际档案加受控传输，不冒充完整联机故障矩阵。

- `live-01`：探针误用Humble Subscription接口，在发任务前失败；已修探针，原日志保留。自有会话正常停止、注册清空、生产源码未改。
- `live-02`：真实公开StartTask执行；录包约1.595秒就绪，36个声明话题的订阅/类型/QoS核验完成，就绪先于任务接纳且均在10秒预算内。三路算法流各首20条及TASK_ACCEPTED共61条payload在原始包中全部匹配，见[离线原包审计](live-02/offline-prefix-audit.json)。manifest完整、队列丢记录0、writer_error为空；证明本次启动覆盖，不证明整场成功或所有时序下均无缺口。
- 同场任务未正常到点：车辆距目标约4.802米停住，末态PlanningResult无障碍（index=-1、distance=-1）、DeciderOutput目标速度持续0。任务仍处于VEHICLE_MOVING，探针全量保存输入触及256MiB上限后按既定规则停止，原任务记FAILED。原业务算法保持；端点预瞄置零分支是候选原因，尚未完成因果验证，不作定论。
- 停机入口返回0、注册清空、源码指纹不变；但原move_base在终止活动goal时报`Asked to publish result for goal that does not exist`，recorder在档案落盘后发布状态时报ROS context失效。两项保留为退出异常，不能以清理完成宣称全子进程干净退出。它们不是录包前缀匹配通过的替代条件。

已将探针改为仅保存原计划的每流前20条，后续只计数；修改后未再启动相同短跑，不将未运行版本当验证通过。`probe-live-recording-v1.py`、`-v2.py`分别保留两次实际运行的探针版本；原始失败数据不删不改。当前[检查点](checkpoint-60.json)包含旧提案状态历史；完整ET7仍OPEN，后续按既有覆盖合并需求、道路综合、最终冻结构建/回归、30分钟且至少600秒活动及现场验收推进。

原始会话位置为工程根相对`log/startup-20261030-165715/`及`log/startup-20261030-165845/`，后者任务为`tasks/s8-1-1793350755220-3/`。`live-02/events.jsonl`及会话录包/日志留本机，报告、脚本、测试摘要和指纹可随Git携带；Git索引不等于原始数据备份。构建内部`log/build_*`、测试缓存/临时输入为可重建过程数据，不迁移；现有资产未删除。原始失败证据/修改前恢复点至少保留至ET7验收、回退与争议结束，2026-11-30复查。

复现：在工程根加载`/opt/ros/humble/setup.bash`、`ws/install/setup.bash`后，`python3 audit-prefix-offline.py <case目录>`须用本批脚本实际路径；该脚本输出以独占创建保护已有审计，复核应另存结果。测试命令为`ROS_DOMAIN_ID=188 ROS_LOCALHOST_ONLY=1 timeout 600 /usr/bin/python3 -m pytest -q -p no:cacheprovider ws/src/carla_sim_adapter/test`；本批XML和日志为原始结果。仅使用正常启动入口生成的同一recording_generation，单独启动scene而未配置握手时拒绝任务。

所属planning_sim，fearture，当前生产为57修复版。输入：[59确认的启动前缀缺口](../nonempty-age-audit-59/startup-gap-analysis.json)、[独立审计](../nonempty-age-audit-59/review-final.json)、[准备协议风险审查](../nonempty-age-audit-59/review-next-readiness-design.json)。当前仅设计提案，未改生产、未启动新的仿真、未更新正式协议契约；先按AGENTS §2.2确认生命周期/接口/记录格式及新增等待预算。

## 问题与目标

56原任务有135条有限消费年龄证据，其中9个早期输入payload在task bag缺失。bag首包比TASK_ACCEPTED晚1.550000023秒模拟时间；rosbag实际等待clock后才建订阅。manifest.complete/进程exit0没有证明启动覆盖。目标是完整保留任务算法开始及其后原始消息，并明确录包准备/任务接纳/执行/结束的记录边界。不能让测试等待rosbag后再调用StartTask来补偿生产缺口，不能事后拼bag或缩掉未录前缀。

## 推荐实施范围

1. scene仍是任务与控制许可唯一所有者，recorder仍是档案/rosbag唯一所有者；保留现有rosbag子进程，不新增常驻进程、算法状态机或第二控制写入者。
2. 加一个只供当前数据平面使用的录包准备请求/回执。使用当前launch生成并同时交给scene/recorder的唯一录包代号命名内部service，隔离旧session/旧launch；请求包含当前epoch、task_id、原目标与操作标识，回执返回对应身份和实际准备结果。ROS service按原请求关联响应，不用UI recording布尔、诊断健康或任意String通知触发控制。服务字段/启动参数是新增内部接口，待本方案批准后实现并登记；默认公开StartTask/CancelTask消息字段保持。
3. 用户StartTask请求仍可异步返回已受理及task_id、OperationStatus.APPLYING；在准备完成前保留禁控和既有场景事务互斥，尚不发布原TASK_ACCEPTED执行上下文、不发送move_base action。recorder先为此唯一task保留目录/开启bag；准备阶段数据明确标作preparation，不混为业务任务耗时/轨迹统计。准备成功后scene仅一次发布TASK_ACCEPTED并执行原send_goal_async，原规划/控制及到点门不变。
4. recorder采用独特rosbag --node-name，检查其自有Popen实例仍存活；固定声明bag_topics集合中的必要订阅须在当前记录节点实际出现，类型/QoS契约相符，clock条件满足。不能只检查当前已经存在的topics，也不能依日志关键字或sleep宣布ready。若某必需topic仅动作后才建立，须报告该结构冲突并先解决，不能静默删掉该topic。graph只能证明可见订阅创建，不能冒称每个writer已匹配/消息已落盘；这点必须通过真实首业务消息→bag对照补证。
5. 准备总等待建议10秒墙钟，异步推进，复用现有timer/执行器；不阻塞ROS回调。超时、子进程退出、错误身份、配置缺项、准备写盘失败均不发action，留明确原故障/操作失败和档案不完整状态，不自动重试。等待期间取消按原task/epoch核对，结束本次准备并保持禁控；取消/超时/换代后的迟到ready不能复活任务。异常清理仍走原会话所有者。
6. 新档案追加实际准备起止、就绪身份/订阅、任务接纳和首次业务证据范围；完整性判定同时保留writer/drop/退出条件并检查新准备契约，不把进程启动当已录包。准备前未广播的业务TASK_ACCEPTED不能由人工补写伪造；旧历史包/原metrics/manifest不批量改写。新/旧记录版本分开解释，旧格式可读但未知准备覆盖不能冒充新版验证通过。显式关闭rosbag的既有运行配置须明确标记未录包，不作为ET7完整录包验收。

## 修改面、风险与验证

修改面预计为现有消息包新增准备service（不改既有service字段）、algorithm launch内部参数、scene任务准备/取消分支、task_recorder准备/身份/生命周期及task_recording字段/完整性、相应测试与文档。实现时先备份当前未提交文件；不碰原算法、CARLA库、地图内容、原租约/停稳门或100ms时序门。57轮角RPC失败独立保持OPEN。

风险是准备失联、取消竞态、旧回执或部分启动留下录包进程；在one-shot action、任务代际、deadline和原清理入口逐项验证。先做真实原分支的身份/超时/取消/写错/childexit负向与恢复测试，构建新service及受影响包；再核安装态实际录包订阅/clock准备，最后一场公开StartTask实测。必须逐项核TASK_ACCEPTED/首规划输入、首PlanningResult/DeciderOutput、控制与真值记录的实际bag覆盖，不能靠探针预先sleep。旧59九项缺口保留，以新源码版本单独重验。真实重复取消/准备失败不允许触发move_base或控制。

回退仅撤回本批新增service与被修改入口/记录字段，先核后续差异；修改前恢复点留本批before/。小报告与脚本随工程，后续原始失败证据留本机，2026-11-29在验收/回退/争议结束后复查；不自动移动、删除或提交。

## 待确认

批准上述最小录包准备握手、任务接纳/执行顺序、10秒等待预算和新增内部接口/记录字段后才实质修改。若实现前发现实际ROS能力或现有状态所有权不支持此方案，应先报告明确缺口再调整，不能降为graph看到即宣称全量录制。

只读依据：本机ros2 bag record --help支持--node-name，保存于59/rosbag-record-help.txt；官方Humble [recorder.cpp](https://raw.githubusercontent.com/ros2/rosbag2/humble/rosbag2_transport/src/rosbag2_transport/recorder.cpp)显示writer.open、clock等待与订阅建立路径。源码解释与本机日志一致，但不以上游分支代替安装二进制实测。

2026-10-29用户最新要求“这一阶段做完就先暂停”：58只读线程基线与59原始输入/录包覆盖审计完成并已独立复核，收尾后暂停。849生产源及原56输入校验保持；57时序FAIL、59录包起始1.55秒/9已观测消息缺口仍OPEN。60只有具体提案，未获实施确认、未改生产；未启动新道路用例或最终长稳。恢复后先读59 checkpoint与60提案，不重复同恢复短跑，也不将本阶段结束写成ET7验收通过。
