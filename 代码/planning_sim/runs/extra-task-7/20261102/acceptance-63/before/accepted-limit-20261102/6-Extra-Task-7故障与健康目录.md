# ET7 故障与健康目录

## 2026-11-02 当前模块与诊断证据归并（检查点63）

本节为当前导航，后文18～61的源码行号/候选预算/未接入描述保留历史适用范围。63最初复用阶段曾核对62冻结清单857份源码无变化，并新增真实方法接线14项及运动原分支接线4项通过。随后动态用例发现平台phase漏判与真实motion提交停滞：当前仅scene phase已最小修复，writer新增有界计时用于定位，不能称根因已修；1004项adapter回归、全28包构建和新180.002919秒安装态动态phase/录制/租约双独立审查已通过；旧writer停滞原因仍未决；当前最终1800.001230秒/601.451885秒活动及资源、档案、健康/租约/退出全部审计通过，阶段仅待接受已知中断限制。证据：[独立审查及17项需求映射](../../runs/extra-task-7/20261102/acceptance-63/diagnostic-final-review.json)、[新增原始XML](../../runs/extra-task-7/20261102/acceptance-63/diagnostic-branch-01.xml)、[新增测试](../../ws/src/carla_sim_adapter/test/test_et7_diagnostic_branch_wiring.py)。本节合并目录交付，不把静态声明改为逐码运行PASS；[用户现场视觉已确认](../../runs/extra-task-7/20261102/acceptance-63/user-visual-acceptance.json)；当前12行模块范围及真正未决项见[最终矩阵独立review](../../runs/extra-task-7/20261102/acceptance-63/final-matrix-review.json)，完整ET7尚未验收。

### 当前阶段—输入—工作—输出—恢复矩阵

所有模块均受已核验的实际启动身份/原GID/新鲜快照约束。源发布0.5秒，消费者0.1秒评估，源年龄>1.5秒提示/>3秒无法核验；恢复需连续2秒、至少4份不同快照、相邻不超过1.5秒。直接观测表示代码在真实调用点取证；间接或未知范围在末列明确，不能由心跳补齐。完整参数与阶段见[批准预算及63修订](Extra-Task-7最终诊断与长稳预算建议.md)。

| 模块/阶段 | 必要输入与依赖 | 实际进展/输出与健康判据 | 恢复与观测边界 | 已执行证据 |
| --- | --- | --- | --- | --- |
| runtime／TICK_COMPLETE | 原world/actor、控制上下文与原lease；空闲仍tick | 连续frame/sim time、原控制拒绝与实际输出分开、原安全锁；工作0.5秒 | 合法输入可恢复诊断，原安全锁只由原显式流程解除；锁不证明唯一根因 | 62 runtime wiring14、events17、current lease19；53/54物理故障恢复 |
| truth／PUBLISHED | 原actor位置/速度及实际发布odom/location/TF/chassis | 有限数、单位m/s→km/h、四元数模平方、frame、同帧stamp；工作1秒 | 新合法样本+恢复窗口；不等于全部障碍云语义或每个消费者新鲜度 | 62 runtime wiring、source37；42相邻浮点容差边界 |
| map_server／LOAD_MAP、GET_MAP、MAP_PUBLISH | 原路网文件/已加载图、真实服务请求 | 原加载/服务结果与2秒真实工作进度，心跳不替代I/O进展 | 原重载/依赖恢复+窗口；isLoaded不证明全图语义 | map-work-stall-01真实FIFO阻塞恢复；32/47换图；62 plan_validation |
| GP／初始化、实际规划调用 | 原图、TF、参数、原规划请求 | 原52码/结果、真实调用10秒工作门；无请求合法空闲 | 原依赖/配置恢复、后续合法请求；不新增GP精确请求关联 | ET2实际故障/成功清除、62 config/validation/dji；逐码见下方原CSV |
| move_base／任务与13段控制周期 | 原PlanningResult500ms等待、TF、四类服务；各阶段适用 | 整cycle1.5秒；TF/服务可用2.5秒、服务响应10.5秒工作门，原业务2/10秒结果保持 | 对应依赖与本调用恢复；其他调用成功不能清本调用条件 | 62 cycle/work/TF/service四CTest；原返回/超时保持 |
| decider／SCENE_DECIDER | 按原分支需要的route/curve/pose/planning result | 实际调用0.5秒、输出有限；输入frame/时间戳/批准年龄门 | 同源输入重新有效+窗口；header age不证明传感测量年龄 | 62 decider_input；42真实36输出等价；59非空消费者观测 |
| LP／PLANNING_INPUT、CONTROL_COMPUTE、轨迹发布 | planning_input/decider_output各自frame、stamp、有限数/年龄 | 每调用0.5秒；非空/空等待分开；原输出/轨迹有限数、原LP结果码 | 各流独立恢复，另一流/输出成功不清未恢复输入；不补物理可行性算法 | 62 input/trajectory两CTest；42安装DDS25步；59真实非空输入 |
| tracker／真实tick与各原状态 | odom、geometry、trajectory、stage、原0.5秒lease；任务许可决定适用性 | 原状态分支/控制输出/反馈、独立输入与工作0.5秒进展 | 原故障不因修复输入解锁，原新task入口恢复；等待新阶段不伪报损坏 | 62 core34/callback34/readiness63；63九种原拒绝→Source→新task恢复 |
| scene／状态回调、服务、异步操作 | truth/map/runtime/tracker/algorithm原就绪门、当前task/edit | 实际回调1.5秒；原响应/异步终态不充当工作成功；依赖分别记录 | 对应依赖恢复不清后端锁；原显式reset/load | 62 events17/source37/motion_scene9；63三种依赖恢复；47/54真实事务 |
| motions／STARTING、RUNNING、STOPPING、FAULT、IDLE | 原actor/frame、路线/速度、recorder ACK、scene authority | 实际逐actor速度/进展/停稳与原fault前缀；工作0.5秒；空场景idle | 原显式stop/reset/load；通信恢复不清锁；未知前缀UNKNOWN | 62 motion core/watchdog/safety/transactions；53/54/56物理证据；63四项原分支接线已补；dynamic02提交停滞中断仍待处置 |
| recorder／准备、RECORDING、IDLE、关档 | task/motion原消息、bag订阅准备、队列/writer/bag状态 | 回调1.5秒；仅有积压才1秒延迟/3秒停滞；写错/drop/关档分别记 | 原失败档案不因新成功恢复；flush不等于fsync或所有线上消息必达 | 62 recorder failure12/preparation26、60/62首包/关档；63两个错误通道 |
| authority／RViz连接与展示 | 唯一协调器实际Popen声明、boot/PID/start_ticks、真实publisher GID | 声明/源的CURRENT、历史、过期、冲突、未知；结果/健康/安全分别展示 | 新鲜匹配且无冲突才恢复核验；核验不授予控制 | 45/46/47实际进程/Panel/回滚；62 observer/render/identity30；63用户视觉已确认 |

### 当前码族—触发/动作/恢复—执行证据

[当前89个非GP活动码及52个原GP枚举索引](../../runs/extra-task-7/20261030/acceptance-61/current-ui-code-index.json)明确本表各码族成员。逐码原因/条件仍从本页后文、原始[源码目录JSON](../../runs/extra-task-7/20261026/continuation-01/diagnostic-catalog-18.json)和当前生产方法核对；不以历史计数或字符串命中代替执行覆盖。所有诊断只观测，实际控制动作由原模块执行；未专门覆盖的具体业务错误不外推。

| 码族与真实入口 | 触发/严重度/作用域、安全动作及恢复 | 已执行负向/恢复及范围 |
| --- | --- | --- |
| CONTROL_REJECT／runtime真实receive→Source | context/future/nonfinite/range/replay/stale六原拒绝；severity1、原task/epoch；原门忽略输入，上一合法输出按原超时；后续合法输入转历史 | 62 runtime wiring参数化真实回调，source全六拒绝/快照间恢复；不冒充CARLA危险控制注入 |
| LEASE_REJECT、LEASE_CURRENT／原LeaseGate及原valid结果 | 五原接收拒绝为完成历史；实际当前必要lease不可用才UNAVAILABLE；原禁控/超时锁不变，后续接收不能越权重新解锁 | 62 lease30/current lease19；62正式长稳10次首lease过渡与空闲禁控已独立分层解释 |
| RUNTIME、RUNTIME_EVENT | 原frame/time不递增、fault锁、真实碰撞/记录失败、上下文拒绝；根因事件与锁分开；原安全动作保持 | 62 source/runtime wiring/events；53/54物理失联锁；source序号测试不是伪造物理帧 |
| TRUTH／实际发布包→truth_sample | 非有限、四元数、frame、stamp、单位五类；FAULT且原数据不修复；合法真实包+窗口恢复 | 62 source/wiring，42精确容差边界；原发布异常继续传播 |
| HEALTH／Python Source、C++ Work | 输入无法观测→UNKNOWN；原异常记录继续抛出；工作停滞为活动FAULT、完成超预算保留历史；各调用独立恢复 | 62 diagnostic_source_test26个C++实际Source用例、Python source37/isolation9；地图真实阻塞，后台心跳不掩盖 |
| RESOURCE／原Sampler→Evaluator→Source | CPU/RAM/VRAM批准持续窗口、热Active/计数变化、必要采样缺失；severity1/2及UNKNOWN；只报告不制动，恢复仍需窗口 | 62 resources26及Panel资源渲染，34真实生产正常窗口、62全窗口资源审计；硬件过热负向为受控样本，不破坏硬件 |
| DECIDER／真实必要输入与输出观测 | frame/stamp/future/stale/unavailable/nonfinite输入/输出；条件按实际原分支适用；不改变原决策 | 62 diagnostic_decider_input，42实际输出等价及恢复；非有限输出原分支与一般输入不能互相替代 |
| LP／两原回调与轨迹发布 | 两输入独立有限/frame/stamp/年龄；输出/轨迹有限；原3/4/5/6/7/8/12/14/18/100按原结果分类，业务失败非一律模块损坏 | 62 input/trajectory，42安装双流恢复；26/28/29原LP4停车/实际UI；其余原LP业务码保留原来源层级，不宣称逐一物理触发 |
| MB／原TF、服务/周期调用 | 原MB9与TF_UNAVAILABLE及工作超时分开；调用作用域，不由其他请求成功清除；不修改原等待结果 | 62 TF/service/work/cycle实际方法与独立Source测试 |
| TRACKER／真实tick→tracker_status | SOURCE_FAULT保留原fault字符串/任务与原制动锁；geometry/truth/trajectory必要输入缺失severity1；原新任务恢复而非UI已读 | 62 callback/core/current lease；63九类真实拒绝接线全通过，修复输入仍锁存，新task后UNKNOWN→OK；27原到点失败保留 |
| SCENE／原状态→scene_status | 五必要依赖各自severity1；BACKEND_FAULT_ACTIVE保留原锁原因；原状态机控制不由诊断清除 | 62 source覆盖tracker/algorithm，63补truth/map/runtime及持续后端锁；47失败回滚/54显式恢复 |
| RECORDER／recorder_poll与原错误出口 | WRITE_OR_DROP、ROSBAG_EXITED、WRITE_PROGRESS_DELAYED/STALE、ARCHIVE/MOTION_ARCHIVE_INCOMPLETE、MOTION_RECORD_FAILURE、OPERATION_JOURNAL_FAILURE；旧档案失败保留 | 62真实writer/队列/bag failure12、准备26、source37；63补motion/journal通道，不以新task成功覆盖旧失败 |
| MOTION／原MotionProgress、ScenarioMotions→motion_frame | 原12前缀，按actor/motion作用域；原停车/锁存保持；未知前缀UNKNOWN；原显式恢复 | 62 watchdog、安全、实体事务及53/54真实失联；63补DRIVE_NOT_READY、RECORDING_NOT_READY、ENDPOINT_MISSED、SCENE_FAULT四原分支→after_tick真实发布→Source；原严格截止边界、原制动与禁止直接重启均通过，非物理CARLA故障注入 |
| MAP／原load/get/publish→Work | MAP_LOAD_FAILED/MAP_UNAVAILABLE保留原请求失败，严重度按原发码；原图/依赖恢复才清条件 | 真实map-work-stall与32/47加载/回滚；parse语义与工作停滞是不同证据 |
| REQUEST／原同步/异步service与OperationStatus | REJECTED/CALLBACK_EXCEPTION/OPERATION_FAILED作为完成事件，原错误/operation/actor/motion不修改；inactive不表示业务恢复 | 62 events真实原context分支与异步包装、47真实旧Apply拒绝/重试；所有原服务字符串不由一个REJECTED测试自动覆盖 |
| GP／原枚举、原PlanFault、原服务结果 | 原52码不重编。每码原因/触发/默认参数流/作用域/展示严重度/安全与恢复见[ET2逐码CSV](../../runs/extra-task-2/20261010/acceptance-151517/gp-fault-catalog.csv)；ET7新增工作健康与GP请求结果分开 | 沿用ET2已批准有限范围，未实测码明确静态；62 config/validation/dji补当前纯逻辑证据。既有GP清除不能清控制锁已有ET2三次原锁回查，不重新要求52次CARLA注入 |

本次已把源接入/阶段职责、身份矩阵和大部分诊断类的已执行证据归并，不能再以早期“未接入/预算未批准/未有负向”为由重复全套测试。本节发现的MOTION四分支接线已在[独立补测XML](../../runs/extra-task-7/20261102/acceptance-63/diagnostic-motion-01.xml)完成，测试[源文件](../../runs/extra-task-7/20261102/acceptance-63/test_motion_diagnostic_wiring.py)位于63批次以避免改动联机冻结源码；实际现场视觉仍待。原GP/LP业务码的有限/静态证据边界保持，不伪造全算法分支验收。完整道路/动态原生能力与ET7最终结果另从[验收覆盖与待办](Extra-Task-7验收覆盖与待办.md)进入。

修改前副本在`runs/extra-task-7/20261102/acceptance-63/before/diagnostic-review-before-catalog-20261102.md`，用于保留本次之前的用户/历史修改，仅按差异恢复；与本批证据同保留条件，2026-11-30复查，不自动删除。

---

状态：**源码映射与缺口审计进行中，不能作为完整 D02/H01/H02 通过证明。** 基线索引为2026-10-26检查点18对17冻结版本的分析；137项是历次增量记录的历史计数，不作为当前完整码总数或验收数量。2026-10-30按当前源码核对，UI活动码白名单含89个非GP码，另由原GP枚举/原因查询识别52个非零码；完成事件/原请求错误字符串另按其实际来源记录，不与活动码混算。[当前UI声明索引](../../runs/extra-task-7/20261030/acceptance-61/current-ui-code-index.json)带来源指纹，仅证明声明，逐码触发/恢复覆盖仍须按证据判断，不据码数安排重复物理注入。

## 证据与使用边界

本目录索引124项现有诊断码，覆盖15个命名空间。逐项源码位置、词法包围条件（不等于完整路径谓词）、源码片段、原始reason表达式、字段声明、静态测试引用和已出现的真实事件见 [机器可读目录](../../runs/extra-task-7/20261026/continuation-01/diagnostic-catalog-18.json)，复现脚本为同目录 `build-diagnostic-catalog-18.py`。该文件保存分析来源SHA256，后续源码改动需重新核对，不沿用旧行号。

静态测试中出现同名码，只证明有可搜索的测试引用，不证明该原分支执行或负向/恢复验收。真实事件引用仅证明那个场景观察到过该事件；未覆盖所有阈值边界、动作、恢复或重启。旧182个Python字面量候选及65个C++枚举并非已完成逐码目录，继续作为补充原业务分支审计输入。

原服务响应 `error_code`、tracker的原始fault字符串，以及原生算法内部分支仍可能细于外层命名码；不能把REQUEST/REJECTED一项当作所有服务拒绝均已实测。没有数值预算、未接入、未知码、证据丢失或身份不匹配应明确UNKNOWN；来源可信不代表业务成功，恢复窗口不授予控制。

## 公共状态与恢复语义

- Python Problem的默认severity=2；显式severity=1的依赖/拒绝按调用点保留。故障活动集合按namespace/code/scope/task/motion/actor/occurrence区分，条件消失时独立进入历史。历史容量256，丢失计数使完整性未知。具体原后端锁是否可清除仍由原状态机决定。
- 源健康OK恢复为连续2秒、至少4份新快照、相邻间隔不超过1.5秒；检查点33用户已批准这些数值，最终版本边界验证仍须完成。反复发送相同快照不累计恢复。
- C++ Work把真实调用开始/阶段推进/结束与后台心跳分开。阶段预算=0表示不可评估处理超时，不把它改写为无限正常。WORK_PROGRESS_STALE为活动条件；WORK_BUDGET_EXCEEDED为已完成超预算历史；SOURCE_EXCEPTION记录原异常继续传播。原程序仍可能在下一次快照前退出，消费者的来源存活与工作健康需分别判断。
- Python异常隔离和C++ broken状态使诊断UNKNOWN；不吞业务异常或补业务成功。完成事件inactive仅表示事件已记录，不等于原失败已恢复。
- 窗口/帧/资源数据只是观测。没有生产资源超限判定时，不得凭CPU/GPU采样存在宣称D04资源检测完成。

## 2026-10-29 当前核对说明

以下机器码表保留18及历次增量的历史来源行号，未刷新为最终完整码总数。检查点35已实施MB工作/周期预算，38/39/42已补LP与decider输入frame/必要输入/批准年龄门，41已修复记录器两项完整性缺陷，43完成控制六拒绝/真值方法接线，45在A复验并推进44联合退出/正常重启。最终逐码测试层/恢复证据矩阵仍需合并；不得沿用早期“预算0/年龄未实施/数值门待批准”作为当前事实。当前资料入口为[45](../../runs/extra-task-7/20261029/readiness-45/README.md)与实施记录相应检查点。

## 模块阶段—观测—缺口

| 模块 | 当前真实观测与阶段 | 已有负向/恢复证据入口 | 仍需补齐或确认 |
| --- | --- | --- | --- |
| runtime | 唯一tick完成、帧/仿真时间单调、原控制门结果、锁存、128帧完成窗口；空闲仍有物理帧 | 检查点14原runtime分支/真实旧epoch拒绝；检查点17连续帧、并发窗口 | 主线程异常的具体原因与跨进程退出证据；最终资源/耗时门 |
| truth | 实际odom/location/TF/chassis发布，有限数、四元数、frame、同帧stamp、速度单位 | 现有source单测与真实连续源；逐类原消费者故障矩阵待补 | 原真值与所有消费者接收新鲜度是不同能力，不能互相替代 |
| map_server | LOAD_MAP/GET_MAP/MAP_PUBLISH，原isLoaded、服务与定期真实检查；2秒候选预算 | 已有真实FIFO卡读、地图失败及恢复/换图记录 | 全图数据语义不是isLoaded保证；每类非法地图边界需关联原解析证据 |
| GP | 实际初始化、规划请求与原52码；请求结果与模块状态分类分离 | 真实初始化5组及既有ET2故障/成功清除证据 | 逐码触发点、默认参数流、初始化/规划状态分别恢复的完整映射与边界 |
| move_base | 实际控制cycle与PlanningResult原500ms等待分阶段；原MB9 | 现有source及原等待分支；其余真实边界待补 | 35已实施批准周期/工作预算并有限测试，45当前注册回归通过；最终真实活动窗口与原35/36停顿处置仍待，结果精确请求配对非本轮新增能力 |
| decider | 原SceneDeciderProcess调用及target点/速度有限数；0.5秒候选预算 | 原观测纯函数/安装态活动循环 | 39/42已补实际必要输入与批准年龄门、原真实方法等价/有限恢复；最终非空输入集成及完整阶段适用表待补 |
| LP | 两条真实输入回调有限数、原计算结果/错误快照、实际轨迹浮点有限数 | 真实DDS NaN/Inf双输入、独立恢复；轨迹字段观测受控测试 | 38/42已实施frame与批准年龄门并有限验证；最终非空路径真实集成待补。轨迹物理可行性/精确请求配对不由诊断新增，乱序按原可观测边界处理 |
| tracker | 实际控制分支、输入独立进展、工作进展、原0.5秒门、最大间隔 | 检查点16阻塞诊断出口、输入进展与工作停更、真实短回归 | 检查点22已接入五类LEASE_REJECT；真实坏租约UI和租约流有效性未全覆盖，所有SOURCE_FAULT原字符串仍需逐分支映射 |
| scene | 原事务/状态、必要truth/map/runtime/tracker/action依赖，原服务和FAILED操作结果 | 检查点14三类真实拒绝与事件历史；依赖独立恢复单测 | 全部服务原error_code与异步终态分支、可恢复/不可恢复动作逐项核对 |
| motions | 实际actor帧与原MotionProgress fault前缀、空场景idle | ET6/混合2车2人及原故障路径证据分层保留 | 每actor的异常、清理未知结果、全部原运动码及恢复矩阵 |
| recorder | 实际队列/flush进展、写错/丢弃、rosbag退出、任务/运动归档错误 | 现有source单测、真实任务/运动归档审计 | 真实写盘/队列/rosbag负向场景与恢复；flush不代表fsync耐久性 |
| 协调器/连接 | 当前权威锚、进程启动身份/GID、操作原结果及root自身journal；不冒充子模块 | 检查点10/14/15换图、旧epoch、插件重开/停机历史 | 其余重启/重试/声明冲突矩阵；Qt元数据整数范围/慢盘时延已披露边界 |
| 资源 | 只读CPU/RAM/GPU/显存、CPU/GPU温度、频率/热计数、日志/帧连续采样 | 检查点17短测与第二轮标定；NVMe慢读原始证据 | 检查点24已接入热标志/计数增加/不可评估三类生产诊断；33批准数值门、34已接入并有限验证；最终冻结窗口待验，CPU热插拔报UNKNOWN并重核覆盖 |

## 当前发码索引

各表中的来源是导航入口，完整条件与全部调用点在JSON中。原业务安全动作保持不变；下面的分类不授予控制，不把取消/停车/不可达请求当作原生算法成功。

### CONTROL_REJECT

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| context_mismatch | 原ControlGate.receive拒绝该输入；不代表上一合法输出立即失效 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):137；按原调用点/独立条件；详见JSON | 43真实runtime方法→ControlGate→Source拒绝/原输出保留/恢复夹具通过，45当前安装环境复验；非物理CARLA/DDS控制拒绝实测 |
| future_stamp | 原ControlGate.receive拒绝该输入；不代表上一合法输出立即失效 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):137；按原调用点/独立条件；详见JSON | 43真实runtime方法→ControlGate→Source拒绝/原输出保留/恢复夹具通过，45当前安装环境复验；非物理CARLA/DDS控制拒绝实测 |
| non_finite | 原ControlGate.receive拒绝该输入；不代表上一合法输出立即失效 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):137；按原调用点/独立条件；详见JSON | 43真实runtime方法→ControlGate→Source拒绝/原输出保留/恢复夹具通过，45当前安装环境复验；非物理CARLA/DDS控制拒绝实测 |
| range_error | 原ControlGate.receive拒绝该输入；不代表上一合法输出立即失效 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):137；按原调用点/独立条件；详见JSON | 43真实runtime方法→ControlGate→Source拒绝/原输出保留/恢复夹具通过，45当前安装环境复验；非物理CARLA/DDS控制拒绝实测 |
| sequence_not_increasing | 原ControlGate.receive拒绝该输入；不代表上一合法输出立即失效 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):137；按原调用点/独立条件；详见JSON | 43真实runtime方法→ControlGate→Source拒绝/原输出保留/恢复夹具通过，45当前安装环境复验；非物理CARLA/DDS控制拒绝实测 |
| stale_on_arrival | 原ControlGate.receive拒绝该输入；不代表上一合法输出立即失效 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):137；按原调用点/独立条件；详见JSON | 2个历史事件引用；不代表全边界 |

### DECIDER

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| NON_FINITE_OUTPUT | NON_FINITE_OUTPUT | [move_base.cpp](../../ws/src/move_base/src/move_base.cpp):2917；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### GP

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| 1001 | 路网地图服务调用失败 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):997；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 1002 | 获取车辆坐标变换失败 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):563；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 1003 | 路径规则文件读取失败 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):439；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2001 | 起点数据包含非法数值 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):959；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2002 | 终点数据包含非法数值 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):967；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2003 | 必经点数据包含非法数值 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):976；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2004 | 不支持的规划类型 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1305；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2005 | 不支持的底盘类型 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1311；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2006 | 阿克曼转角阈值无效 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1317；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2007 | 车辆起步方向阈值无效 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1322；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2008 | 连续规划点数量不足 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1706；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2009 | 交通规划没有可用停车节点 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1576；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2010 | 重规划没有可用的历史路网或路径 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1523；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 2011 | 全局规划参数无效 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):397；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3001 | 路网节点为空 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):53；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3002 | 路网边为空 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):59；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3003 | 路网节点数量超过索引范围 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):65；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3004 | 路网节点坐标或姿态包含非法数值 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):73；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3005 | 路网边端点下标越界 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):89；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3006 | 路网边权重无效 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):98；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3007 | 路网边方向编码无效 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):105；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3008 | 路网边类型无效 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):113；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3009 | 预录轨迹边的轨迹点数量不足 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):122；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3010 | 预录轨迹边的点和姿态数量不一致 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):129；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3011 | 预录轨迹边的采样数据无效 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):138；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3012 | 直线边的起点和终点重合 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):149；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3013 | 圆弧边参数数量不足 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):158；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3014 | 圆弧边参数包含非法数值 | [plan_validation.cpp](../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp):166；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 4001 | 起点距离可用路网过远，无法接入 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1624；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 4002 | 终点距离可用路网过远，无法接入 | [route_planner.h](../../ws/src/global_path_planner/route_planner/include/route_planner/route_planner.h):200；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 4003 | 必经点距离可用路网过远，无法接入 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1725；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 4004 | 重规划时车辆当前位置无法接入旧路网 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):2580；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 5001 | 搜索起点没有可通行出边 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):467；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 5002 | 搜索终点没有可通行入边 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):482；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 5003 | 起点和终点之间路网拓扑不连通 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):471；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 5004 | 路径搜索器未正确初始化 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):435；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 5005 | 路径搜索节点下标越界 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):438；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 5006 | 路网原始拓扑连通，但所有可行路径均被障碍封闭 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):463；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 6001 | 阿克曼搜索起点没有可用首边 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):602；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 6002 | 阿克曼起终点路网拓扑不连通 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):610；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 6003 | 路网存在连通路径，但全部被阿克曼转角限制拦截 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):756；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 6004 | 存在候选路径，但车辆当前朝向无法驶入任何候选首边 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):752；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 6005 | 阿克曼搜索状态回溯失败 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):746；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 7001 | 路径规则检查时找不到相邻路网边 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1079；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 7002 | 路径规则指定的附加节点不存在 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1118；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 7003 | 障碍物点云处理失败 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1535；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 8001 | 搜索结果节点数量异常 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):2158；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 8002 | 搜索结果包含越界节点 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):2165；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 8003 | 路径相邻节点之间找不到原始路网边 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1447；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 8004 | 最终路径包含已封闭或异常大权重边 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):1502；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 8005 | 搜索路径回溯失败 | [dji.cpp](../../ws/src/global_path_planner/route_planner/src/dji.cpp):504；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 8999 | 规划失败但没有记录具体原因 | [route_planner.cpp](../../ws/src/global_path_planner/route_planner/src/route_planner.cpp):167；UNKNOWN | 尚未绑定真实逐码事件；静态引用不算实测 |

### HEALTH

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| SOURCE_EXCEPTION | SOURCE_EXCEPTION | [diagnostic_source.cpp](../../ws/src/messages/carla_sim_msgs/diagnostic_source.cpp):354；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| WORK_BUDGET_EXCEEDED | WORK_BUDGET_EXCEEDED | [diagnostic_source.cpp](../../ws/src/messages/carla_sim_msgs/diagnostic_source.cpp):253；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| WORK_PROGRESS_STALE | 真实工作观测超过该模块声明预算 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):540；按原调用点/独立条件；详见JSON | 1个历史事件引用；不代表全边界 |

### LP

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| 100 | 内部计算失败 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；FAULT | 尚未绑定真实逐码事件；静态引用不算实测 |
| 12 | 定位回跳 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 14 | 栅格地图超时 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 18 | 外部紧急停止 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 3 | 定位异常 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；DEGRADED | 尚未绑定真实逐码事件；静态引用不算实测 |
| 4 | 障碍物停车 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；OK | 检查点26原CONTROL_STAGE error4及32项inactive完成历史；实际UI66份success文本，非故障恢复/全部分支通过 |
| 5 | 距离目标太远 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 6 | 偏离路径过远 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 7 | 初始航向角偏差过大 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| 8 | 超过目标点 | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):8044；OK | 尚未绑定真实逐码事件；静态引用不算实测 |
| NON_FINITE_DECIDER_INPUT | NON_FINITE_DECIDER_INPUT | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):7953；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| NON_FINITE_OUTPUT | NON_FINITE_OUTPUT | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):7933；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| NON_FINITE_PLANNING_INPUT | NON_FINITE_PLANNING_INPUT | [local_path_planner.cpp](../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp):7813；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| NON_FINITE_TRAJECTORY_OUTPUT | NON_FINITE_TRAJECTORY_OUTPUT | [diagnostic_trajectory.hpp](../../ws/src/local_path_planner/local_path_planner/include/local_path_planner/diagnostic_trajectory.hpp):39；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### MAP

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| MAP_LOAD_FAILED | MAP_LOAD_FAILED | [map_server.cpp](../../ws/src/route_map_server/src/map_server.cpp):53；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MAP_UNAVAILABLE | MAP_UNAVAILABLE | [map_server.cpp](../../ws/src/route_map_server/src/map_server.cpp):70；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### MB

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| 9 | 原PlanningResult等待500ms超时 | [move_base.cpp](../../ws/src/move_base/src/move_base.cpp):2791；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### MOTION

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| MOTION_ACTOR_LOST | MOTION_ACTOR_LOST: physical actor disappeared | [motion_runtime.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_runtime.py):297；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_DRIVE_NOT_READY | MOTION_DRIVE_NOT_READY: forward gear was not confirmed | [motion_runtime.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_runtime.py):234；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_ENDPOINT_MISSED | MOTION_ENDPOINT_MISSED: stopped outside endpoint tolerance | [motion_core.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_core.py):195；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_EXECUTION_FAILED | item.error | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):262；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_NO_PROGRESS | MOTION_NO_PROGRESS: less than 0.02 m progress for 5 s despite at least 0.25 m requested motion | [motion_core.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_core.py):192；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_RECORDING_LOST | MOTION_RECORDING_LOST: recording heartbeat failed | [motion_runtime.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_runtime.py):244；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_RECORDING_NOT_READY | MOTION_RECORDING_NOT_READY: no recording acknowledgement | [motion_runtime.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_runtime.py):242；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_ROUTE_DEVIATION | MOTION_ROUTE_DEVIATION: pedestrian is more than 0.5 m from the current segment | [motion_core.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_core.py):170；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_STOP_TIMEOUT | MOTION_STOP_TIMEOUT: no continuous physical stop within 10 s; braking continues | [motion_core.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_core.py):202；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_SUPPORT_FAILED | MOTION_SUPPORT_FAILED: actor fell or tilted | [motion_runtime.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/motion_runtime.py):319；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| SCENE_FAULT | item.error | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):262；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### RECORDER

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| ARCHIVE_INCOMPLETE | reason | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):395；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_ARCHIVE_INCOMPLETE | f'{item.error}; dropped={item.dropped_records}' | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):371；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOTION_RECORD_FAILURE | reason | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):399；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| OPERATION_JOURNAL_FAILURE | motions.operation_error | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):402；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| ROSBAG_EXITED | '任务记录期间rosbag已退出: ' + str(bag_exit) | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):406；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| WRITE_OR_DROP_FAILURE | str(row) | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):383；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| WRITE_PROGRESS_STALE | 连续观测到待完成写入且3秒没有实际flush进展；候选预算 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):391；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### REQUEST

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| CALLBACK_EXCEPTION | str(error) | [diagnostic_events.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_events.py):77；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| OPERATION_FAILED | status.error_code + ': ' + status.message | [diagnostic_events.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_events.py):123；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| REJECTED | result.get('error_code', '') + ': ' + result.get('message', '') | [diagnostic_events.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_events.py):66；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### RUNTIME

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| FRAME_NOT_INCREASING | 实际完成CARLA帧号未递增 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):172；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| SAFETY_LOCK_ACTIVE | 原runtime._faulted锁有效；根因需关联原始碰撞/动态对象/上下文事件 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):186；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| SIM_TIME_NOT_INCREASING | 实际发布仿真时间未递增 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):175；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### RUNTIME_EVENT

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| COLLISION | 原非忽略碰撞分支置安全锁 | [runtime_node.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/runtime_node.py):487；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| COLLISION_RECORD_FAILED | 原碰撞记录失败分支置安全锁 | [runtime_node.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/runtime_node.py):468；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| EPOCH_CHANGE_WITH_ACTIVE_MOTIONS | 原入口拒绝动态对象未停稳时切换epoch并置安全锁 | [runtime_node.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/runtime_node.py):780；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| EPOCH_CHANGE_WITH_OLD_IDENTITIES | 原入口拒绝遗留动态身份时切换epoch并置安全锁 | [runtime_node.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/runtime_node.py):787；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MOVING_CONTEXT_REJECTED | 原入口拒绝车辆行驶时切换任务上下文并置安全锁 | [runtime_node.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/runtime_node.py):802；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| STALE_CONTEXT_REJECTED | 原上下文入口拒绝旧epoch | [runtime_node.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/runtime_node.py):769；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### SCENE

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| ALGORITHMS_DEPENDENCY_UNREADY | 原SceneManager必要输入门未满足 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):326；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| BACKEND_FAULT_ACTIVE | status.fault_reason | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):317；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| MAP_DEPENDENCY_UNREADY | 原SceneManager必要输入门未满足 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):326；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| RUNTIME_DEPENDENCY_UNREADY | 原SceneManager必要输入门未满足 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):326；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| TRACKER_DEPENDENCY_UNREADY | 原SceneManager必要输入门未满足 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):326；按原调用点/独立条件；详见JSON | 8个历史事件引用；不代表全边界 |
| TRUTH_DEPENDENCY_UNREADY | 原SceneManager必要输入门未满足 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):326；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

### TRACKER

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| GEOMETRY_MISSING | 任务有许可但车辆几何尚不可用 | [diagnostic_health.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_health.py):133；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| SOURCE_FAULT | str(fault) | [diagnostic_health.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_health.py):123；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| TRAJECTORY_STALE | 任务有许可但轨迹未通过原新鲜度门 | [diagnostic_health.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_health.py):133；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| TRUTH_STALE | 实际控制周期未得到满足原0.5秒安全门的真值 | [diagnostic_health.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_health.py):133；按原调用点/独立条件；详见JSON | 9个历史事件引用；不代表全边界 |

### TRUTH

| 码 | 原因/原始表达式 | 来源/当前分类 | 证据边界 |
| --- | --- | --- | --- |
| CHASSIS_OUTPUT_INVALID | 实际z/底盘样本非有限或底盘km/h与真值m/s转换不一致 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):240；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| FRAME_CONTRACT_MISMATCH | 实际发布坐标系与既有map/odom/base_link契约不一致 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):231；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| INVALID_QUATERNION | 实际odom四元数非有限或模平方偏离1（候选容差1e-6） | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):227；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| NON_FINITE_OUTPUT | 实际真值发布样本含非有限数；原输出未被诊断修改 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):212；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |
| STAMP_CONTRACT_MISMATCH | 同帧发布的odom/location/TF/chassis时间戳不一致或nanosec非法 | [diagnostic_source.py](../../ws/src/carla_sim_adapter/carla_sim_adapter/diagnostic_source.py):235；按原调用点/独立条件；详见JSON | 尚未绑定真实逐码事件；静态引用不算实测 |

## 未关闭项与下一动作

1. 将动态原业务error_code、SOURCE_FAULT字符串、输出控制原因与统一事件逐分支关联；LeaseGate拒绝目前没有独立原因观测，不能借ControlGate六类拒绝代替。
2. 补齐逐模块适用的非法/过期/乱序/处理停顿/依赖失效及恢复；特别核对当前producer没有显式frame字段的输入，不能在测试适配层补字段制造通过。
3. 等待检查点17第二轮代表标定终止并审计后提出数值门。未确认的数值不得直接成为验收通过条件；资源生产检测需独立实施验证。
4. 保持原生任务取消与到点/避障成功分开，T7-01/03原算法能力证据不能由diagnostic OK补偿。P01退出Signal11及现场UI仍开放。

本目录不是阶段完成声明；最终D02关闭需要逐项触发/阈值、作用范围、安全动作、锁存/清除、恢复及负向证据齐备，独立review后再更新状态。


## 本轮独立审查修正与新增缺口

- `MOTION`统一Issue采用真实Problem默认severity=2，动作/恢复继承原ScenarioMotions构造；原 `.fault()`调用仅作为业务分支证据，不生成诊断严重度。完成事件REQUEST/RUNTIME_EVENT自始inactive，不能套用活动条件恢复模板；root journal和子模块DiagnosticIssue格式分别说明。
- `GP/4002`由updateGraph默认off_graph_code传入，原条件为最近节点距离与最近边距离均不小于node_check_dis_；省略该参数的调用包含终点及TSP点。LP数字码100为FAULT，3/12/14为DEGRADED，其余已登记数字为OK请求结果，未知码UNKNOWN。
- ControlGate六个条件按源码顺序首个命中即返回；目录guards只显示词法包围条件，尚不等于穷尽所有前置条件的路径证明。
- **未登记原故障 `SCENE_AUTHORITY_LOST`**：`motion_runtime.py`在存在STARTING/RUNNING/STOPPING对象且scene wall年龄≥1.5秒时保持原安全锁；仅当此前not r._faulted时写入该scene_error（已锁存时不覆盖原错误字符串），随后传入原progress.fault。该前缀当前不在MOTION_FAULT_CODES，motion_frame保留原串并报告UNKNOWN，未形成已登记活动码。需在标定结束后按原分支只读接入、补负向/恢复测试；当前冻结版本不改写为已覆盖。
- `MOTION_EXECUTION_FAILED`字符串拼接与`SCENE_FAULT`动态fallback已补源码追踪。初版生成器误填的严重度/恢复模板、GP4002来源描述已修正，初稿与审查前生成器保存在 `catalog-18-before-review/`，不把初稿作为正式语义证据。


## 检查点19增量：SCENE_AUTHORITY_LOST已登记

前文124项及“未登记”描述属于检查点18冻结版本。当前增加MOTION/SCENE_AUTHORITY_LOST，severity2/FAULT，按原object_id、actor_id、motion_id及源scene_epoch归属；原1.5秒失联停车与runtime锁存不变。已锁存时仍沿用此前原scene_error，不覆盖首个已有错误。

新增项原因/原触发条件/安全动作/恢复边界及单测、真实源、实际UI证据见 `runs/extra-task-7/20261026/continuation-01/diagnostic-catalog-delta-19.json`。原124项加本增量合125项源码映射；仅本项新增单行人场景失联验证，不关闭其他逐码负向/恢复，也没有完成本项显式reset恢复验收。历史索引和原失败不改写。


## 检查点22增量：租约拒绝接收历史

增加LEASE_REJECT五项：context_mismatch、sequence_not_increasing、non_finite、future_stamp、stale_on_arrival；按原context→sequence→fresh短路顺序报告真实命中分支。均为severity1、inactive的已完成历史，原拒绝不代表上一合法租约立即失效，后续成功也不撤销历史或原安全锁。原124项＋检查点19一项＋本次五项共130项源码映射，非130项完整验收。

逐码触发条件、安全/恢复边界、证据及缺口见 `runs/extra-task-7/20261026/continuation-01/diagnostic-catalog-delta-22.json`。接收快照只说明接收时历史，不能判断当前有效性；lease流缺失/到期仍未完整检测。四类整数ROS可表达拒绝经隔离DDS实际安装回调验证，non_finite只由纯门/单测覆盖。真实生产运行只出现正常接收，实际UI拒绝码历史、完整CARLA runtime负向输入仍待验证。前文“无独立原因”是检查点18状态，现由本增量更新。


## 检查点24增量：生产资源热证据与不可评估

在既有130项上增加RESOURCE/GPU_THERMAL_ACTIVE、THERMAL_COUNTER_INCREASE、OBSERVATION_UNAVAILABLE，累计133项源码映射。具体原触发、作用域、完成/活动语义、恢复与验证边界见 `runs/extra-task-7/20261026/continuation-01/diagnostic-catalog-delta-24.json`。不把CPU/GPU利用率、RAM/显存/温度和增长观测当成已批准数值超限检测。

真实runtime/安装插件有限接入、启动不可评估/陈旧检测与恢复已留证；GPUActive与计数增加没有在本次生产会话出现，相关负向测试属于隔离源码层。完整D02/D04/H01/H02仍未关闭。


### 检查点26：LP/4真实受控停车证据

原生规划制动先于实际降速；CONTROL_STAGE error4在停车附近出现，不是最早减速触发时刻。32项已完成COMPUTE_FAILED历史不冒充活动故障或失败恢复；66份实际安装插件文本保留LP/4且健康OK。详见实施记录检查点26、`native-obstacle-26/physical-trajectory-audit.json`及独立原bag因果复核；只覆盖这一路径，不关闭LP/4全部发码分支或完整D02。


### 检查点27：真实TRACKER/SOURCE_FAULT及场景连带

原tracker `destination_overshoot_outside_arrival_tolerance`在阶段距离0.150511716米处触发，随后scene BACKEND_FAULT_ACTIVE/依赖不可用；具体原门0.15米、along<-0.08且distance<1及原bag/odom精确对应见 `native-repeat-27/failure-audit.json`。已证明此字符串分支的真实源诊断与原任务FAILED/撤权，未捕获对应UI、未验证同进程恢复，也不关闭其他SOURCE_FAULT字符串。原诊断不修复业务，不将终态位置误差小于归档0.3米改判为成功。


### 检查点28：重复事件归属与消费者有限窗口

两个固定障碍任务各31项新LP4在原task单调时间窗内产生；原生障碍停车语义和当前健康分离。第一case6份实际插件新event文本，第二case因探针90秒退出未采到；不以同source保留旧LP4补当前事件消费证据。原始窗口审计失败及按monotonic纠正均保留，未删除原事件/更改控制。三次物理停车不关闭完整D02/消费者矩阵。


### 检查点33：LEASE_CURRENT/UNAVAILABLE

在133项基础上新增1码，runtime/tracker分别归属实际控制周期、task和epoch；当前上下文请求控制且原门本次无效时为severity1/DEGRADED，不推断闭锁根因或线程损坏。租约接收拒绝仍为独立历史。仅原有效判定或原上下文不再请求控制可结束该活动；同context观测缺失不伪恢复；诊断恢复不续租/解锁。初始化-inf仅按原未接收哨兵显式显示，其他非有限输入仍UNKNOWN。

新增19项回调/门夹具及全适配器737项通过；真实正常任务/空闲的源和实际UI观测有限通过。两条启动间隙无效历史在DDS observer首次采到时已恢复；实际UI另采到1份tracker活动UNAVAILABLE文本（visible=false），不当作真实过期注入或现场视觉验收。详见 `runs/extra-task-7/20261027/lease-current-33/diagnostic-catalog-delta-33.json` 和 `lease-live/lease-audit.json`。原所有有效门、0.5秒、控制、接口保持。最终资源/工作预算已批准，但截至此检查点资源数值/父任务阶段预算尚未全部实施；旧“待批准”源文案将在实施预算时一起更新。


### 检查点34：批准CPU/RAM/显存压力门

新增RESOURCE/CPU_PRESSURE、RAM_PRESSURE、GPU_MEMORY_PRESSURE，累计137项源码映射。两档85/95各自scope，severity1/2；CPU完整30秒时间加权、RAM/显存连续5秒，缺样/缺字段/过期/身份切换不能伪恢复。当前健康与保留旧压力区分，原工作FAULT不被资源缺证据遮蔽，资源自身FAULT不能掩盖历史丢失/快照竞争。UI同时补齐33已发码LEASE_CURRENT/UNAVAILABLE，不新增未知码豁免。

源码/窗口/恢复边界、隔离测试和正常真实采样证据见 `runs/extra-task-7/20261027/resource-budget-34/diagnostic-catalog-delta-34.json`。766回归与实际Panel对象9边界通过；真实正常负载生产路径和UI通过有限核验，未做硬件过载。启动前已恢复stream不可评估事件保留，完整D02/D04/H03及最终长稳仍OPEN。


### 检查点35：工作预算及MB/TF_UNAVAILABLE（累计138项源码映射）

此前137项加MB/TF_UNAVAILABLE共138项映射，不代表138项逐码验收。原TF失败在所需调用内保持DEGRADED，阶段推进/其他调用不能清除；原TF成功恢复，结束只结束调用相关性。真实方法级TF与服务预算测试见35证据；完整action/负向组合未全。move_base整周期预算现为不可重置1.5秒，父任务使用批准阶段预算，旧表“整cycle预算0”为历史状态。原业务等待保持。正常联机因runtime tick停顿/租约闭锁而失败，LP也发生超预算，仍需定位；不得据源码接入关闭H02/H03/T7-07。


### 2026-10-27检查点38增量：LP输入声明与时间字段

新增两码（累计静态映射140项不等于140项全部验收）：`LP/INPUT_FRAME_MISMATCH`与`LP/INPUT_STAMP_INVALID`。真实触发分别为LP实际callback header非空且非map、nanosec≥1e9；planning_input/decider_output独立条件，severity1，仅DEGRADED观测；后续同路合法输入和既有2秒/4快照稳定窗恢复，保留历史。空map约定、未来/相等stamp及默认目标姿态不据此报错。实现`local_path_planner/diagnostic_input.hpp`与两实际callback；隔离真实安装13步、生产Panel16项及相关2/5注册测试见`input-contract-38/`。消息年龄记录但无已批准新门，非完整时序契约验收。


### 2026-10-27检查点39增量：嵌入式decider实际输入

新增DECIDER/NON_FINITE_INPUT、INPUT_UNAVAILABLE、INPUT_FRAME_MISMATCH三项（累计静态映射143项，不等于143项逐码/物理验收）。按当前handler分支的选中输入数据完整性、原缺路前置条件和绕障frame检查触发，severity1；仅对应有效当前输入重查或新分支不再需要该条件才结束活动状态，保留历史和原稳定恢复窗。缺metadata提前UNKNOWN，不能假称frame恢复。实现move_base/diagnostic_decider_input.hpp与实际调用点；24真实方法安全边界/输出等价、Panel25项及39正常非空路径输入/UI有证据。无新消息年龄门、精确配对或业务能力补偿，适用边界见检查点39实施记录。


### 2026-10-27检查点42增量：已批准实际消费年龄与不可评估状态

本节更新38/39关于“年龄无批准门”和“缺metadata提前结束”的历史描述。共享实现为`carla_sim_msgs/diagnostic_input_age.hpp`，Source状态选择位于`diagnostic_source.cpp`，LP两实际回调和decider输入观察调用；不校正/拒绝输入，不改变控制授权、原请求结果或安全锁。

| 新增码 | 真实触发与严重度 | 清除/恢复与测试证据 |
| --- | --- | --- |
| LP/INPUT_STALE、DECIDER/INPUT_STALE | 当前实际消费且年龄可评估，receiver ROS ns > header ns +250000000；severity1/DEGRADED | LP两路独立、decider独立；同流实际新输入不再超限才关闭，原2s/4快照恢复。42 LP25安装步骤、decider36方法、Source/Panel边界；真实非空输送集成待最终版本 |
| LP/INPUT_FUTURE_STAMP、DECIDER/INPUT_FUTURE_STAMP | header ns > receiver ROS ns +100000000；severity1/DEGRADED，不推断未来偏差唯一根因 | 等值边界不触发；无严格stamp递增或精确请求配对；恢复条件/证据同上 |
| DECIDER/INPUT_STAMP_INVALID | 实际PlanningResult nanosec≥1e9，severity1；年龄同时不可评估 | 可评估的合法新输入清除；时钟/metadata缺失不能清旧异常。实际decider方法非法/零时钟/恢复用例及Panel |
| HEALTH/INPUT_OBSERVATION_UNAVAILABLE | 实际消费缺metadata/合法stamp/活动且>0的模拟clock；severity1事件，源健康UNKNOWN，已有severity2故障优先FAULT | 既有Source按输入流保存条件，只同流可评估新消费清除；其他流或空等候不清；42跨流>2s/恢复快照/实际停用clock/Source输出恢复和Panel用例 |

捕获构造异常不能留可信条件时，Work::observation_failed转既有Source broken UNKNOWN直到重启，不提前结束实际Work。仅为诊断故障，不是控制安全动作。true/false输入条件保留旧异常，输出真实恢复仍独立。真值容差40已批准，本轮显式固定与相邻可表示浮点边界验证，源码原比较行为保持。数值信息只是表示/单位一致性；不证明所有传感器或物理状态正确。

全部证据入口为`runs/extra-task-7/20261027/input-age-42/review-final.json`及同目录原始日志。新增6个namespace/code映射不等于完整逐码或物理验收；完整D02/H01/H02与最终冻结场景仍待。


### 2026-10-27检查点43：控制与真值原接线负向证据

无新码、无生产修改。CONTROL_REJECT六类原接收拒绝经真实_on_control→ControlGate→DiagnosticSource验证；TRUTH的NON_FINITE_OUTPUT、INVALID_QUATERNION、CHASSIS_OUTPUT_INVALID、STAMP_CONTRACT_MISMATCH经实际_publish_truth构造/发布方法及真实Source验证，含异常/有效恢复与原输出等价。14项源码及安装环境方法夹具通过，详见`runtime-wiring-43/review-final.json`及原始产物。合成CARLA读取、受控时钟和捕获发布器不冒充物理或DDS故障；完整模块负向/系统恢复与最终冻结验收继续待办。


2026-10-29检查点55–56补记：55只读退出现场捕获scene的/json_route_map GeometryGraph take_message转换异常，处理时context_ok=false；56正常SIGINT后tracker也出现同异常文本并exit1，scene本轮正常。未证明共同根因，不改原退出语义或吞异常。56另实证原S8按任何obstacles_observed分类为obstacle_stop，原SUCCEEDED的混合到点任务aggregate=false；独立T7-04行为审计不补齐原自动分类能力。上述均OPEN，非新增诊断码/逐码验收通过。范围及原证据见[56](../../runs/extra-task-7/20261029/arrival-motion-56/README.md)。
