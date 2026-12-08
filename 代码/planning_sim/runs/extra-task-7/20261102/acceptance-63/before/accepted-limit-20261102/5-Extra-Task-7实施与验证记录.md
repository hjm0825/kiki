# ET7 实施与验证记录

2026-11-02 当前入口：[检查点63](../../runs/extra-task-7/20261102/acceptance-63/README.md)。30项要求/12交付门/12模块声明范围已归并；1004适配器回归及全28包构建通过，当前动态180秒/phase/录制与租约有限通过。最终版本固定1800.001230秒长稳、601.451885秒有效活动及独立档案/安全/退出审计已通过；30项要求/12交付门按声明有限范围VERIFIED。旧writer实际运动中断原因仍未决，阶段为READY_PENDING_KNOWN_LIMIT_ACCEPTANCE，尚未完整验收。后文按原日期保留各检查点当时状态；以[当前矩阵](../../runs/extra-task-7/20261102/acceptance-63/final-acceptance-matrix.json)为准。

2026-10-30录包准备实施结果：2包构建、最终921项适配器测试通过；真实任务约1.595秒完成36话题准备，TASK_ACCEPTED及三流首20条共61条payload全部匹配原始bag。原任务未到点、探针容量中止及停机异常保留，不称整场通过；完整ET7仍OPEN。详见[60实施结果/证据/剩余边界](../../runs/extra-task-7/20261029/recorder-readiness-60/README.md)。偶发短时卡顿按已批准的实际影响口径处理，原业务安全门不变。

2026-10-26（Asia/Shanghai）。状态：**实施与联机排障中，尚不可验收**。

## 当前范围和恢复点

沿用 2026-10-19 用户“按推荐方案推进”的批准：完整诊断与平台综合回归；原生能力失败分别留证，不由外围补算法。新增数值门须先标定再确认，30 分钟代表长稳已批准。原生文件本轮增加只读观测，不再沿用 ET6 的原生文件 hash 不变结论。

本轮进入时 HEAD 为 `b56cee8`，已有 ET7 未提交实现。43 个原有修改/新增文件及完整初始 diff 已备份于 `runs/extra-task-7/20261026/continuation-01/before/`、`initial-diff.patch`，清单见同目录 `preflight.json`。未重置工作区、未提交或推送。不存在新的工程根或外部服务。

## 本轮实现

- 诊断连续接收失败现在始终留在观测异常边界内；普通业务订阅仍走原执行器路径。
- move_base、内嵌 decider、LP 接入实际工作起止和原返回结果；LP 规划快照与控制计算序号分别记录。业务调用、返回值、控制输出和异常传播不改。move_base 未逐阶段标定的外层任务保持 UNKNOWN，避免拿上次完成的控制周期代表整个任务线程正常。
- 场景源观测实际状态发布、必要输入门和后端锁；记录器观测实际 flush 进展、持续积压、丢弃、rosbag 退出、初始化和关档失败，以及已结束 motion 的异步最终化错误。flush 不声明为 fsync 耐久性。
- C++ 持续条件只由明确重验成功清除，UNKNOWN 空码不清旧故障；普通请求结果保留历史，不自动作为模块损坏。
- RViz 消费实际启动信任记录、协调器全量绑定和实际 DDS GID；缺失、过期、冲突和退休身份不显示已核验。GP 原灯继续表示最近规划结果，另列模块健康；所有显示无控制授权/解锁副作用。界面与协议测试不替代现场视觉验收。

## 已取得的证据

全部路径前缀为 `runs/extra-task-7/20261026/continuation-01/`。

| 证据 | 结果及限制 |
| --- | --- |
| `baseline.log` / `baseline.xml` | 沙箱禁止读取 ROS，17 项收集错误；不计测试通过 |
| `baseline-permitted.log` / XML | 获准读取系统 ROS 后，原 629 项回归通过 |
| `regression-01.log` / XML | 631 通过、两条测试对象析构警告；后续修正测试夹具，保留原记录 |
| `regression-02.log` / XML | 634 项 Python 回归通过，无前述析构警告 |
| `native-source-tests-01.log` / XML | 6 项生产 C++ 诊断库测试通过：并发调用隔离、瞬时超预算历史、原异常传播、观测异常隔离、历史溢出、持续条件恢复 |
| `ui-observer-tests-01.log` / XML | 4 项消费者协议测试通过；含晚订阅、错来源、过期、同 epoch 回滚、乱序和非法字段；纯协议层，不是实际 GUI |
| `build-native-01.log` | FAILED：LP 的 ament PUBLIC 参数位置错误；已修正，不删除失败 |
| `build-native-02.log` | 3 个选定包构建完成；未证明旧 GP/map 安装态已一致 |
| `build-integration-01.log` | 5 包构建完成；保留原编译告警 |
| `build-full-01.log` | 全工作区 28 包构建完成，修复漏重建消费者的 ABI 不一致；尚待再次真实启动核验 |

## 第一次真实启动：FAILED

正常入口启动 `log/startup-20261026-111831/`，30 秒只读订阅证据为 `live-observation-1792984767680176125/`。地图服务和 GP 因仍链接旧版 `Work::complete` 符号退出（127）；协调器将其标为 RETIRED，场景地图依赖不就绪。其余 9 个逻辑模块具有实际来源匹配证据。这轮不是综合平台通过，也不是全部模块接入完成。

根因是前序未提交诊断库签名变更后，选包构建遗漏其两个已有消费者。后续执行正式全工作区构建，不能以该构建成功覆盖首次启动失败。此事说明库、生产源与安装消费者需一并冻结指纹。

使用未修改的正常停止入口后，再次发现 CARLA `Signal 11` / `CommonUnixCrashHandler`；多个 Python 组件清理过程中遭遇第二次 `KeyboardInterrupt`，协调器又调用了已关闭的 rcl context。日志为上述启动目录 `carla-server.log`、本轮 `startup-01.log` / `stop-01.log`。ET5-P01 继续 OPEN。

## 已批准、待实测的停机修复

`lifecycle-proposal/proposed.patch` 候选v4经独立审查无新增阻断，用户明确批准后已应用生产入口。当前入口备份、批准及指纹见同目录 `approved-before/`、`user-approval-and-application.json`。改为现有 launcher 唯一停止入口、SIGINT 交给 launch 父进程转发一次、ROS 完整退出后才停止自有 CARLA；保存和核验 PID/start_ticks/进程组/会话，超时保留状态。候选 helper 的实际自有进程测试见 `lifecycle-proposal/proposal-validation.json`，不代表正式平台验证。

该变更依 ET7 方案第 2 节已完成单独确认。候选helper实际身份/残留测试和原子锁测试见 `proposal-validation-v2.json`、`proposal-validation-v4.json`；协调器16项回归通过（`lifecycle-unit-01.log`）。正式会话 `log/startup-20261026-113754/` 已开始验证，未得出P01关闭结论。RViz实际插件探针已扩展记录所有模块实际label/lamp，构建见 `build-ui-probe-01.log`。

## 未完成门

完整逐码/逐模块输入、依赖、线程卡住、恢复与否定证据仍需补齐；move_base 全任务阶段预算尚未固定。新 RViz 消费者需要安装态真实来源与窗口检查；停机方案需要重复恢复实测；T7-01～13 的真实事务/混合运动矩阵、长稳、最终数值门确认、全量测试、版本指纹与独立收尾审查均未完成。原需求矩阵保持开放，不能从以上单元测试数推导 ET7 可验收。

## 后续联机、停机与根因分离

- `idle-source-ui-02-summary.json`：正式 `startup-20261026-113754` 的30秒空闲窗口，11个逻辑模块全部实际启动身份/GID匹配，无接收错误，最大接收间隔约0.511秒。实际安装插件的 `ui-live-02/module-ui-events.jsonl` 与截图显示已核验来源；GP规划结果仍灰色“尚未评估”，健康独立显示OK。仅为空闲来源/显示证据，不覆盖活动任务和全部健康条件。
- `stop-02.log`：FAILED。后台父进程继承SIGINT忽略、扫描无关的预存sd-pam环境权限失败。保护逻辑未提前停CARLA，保留状态。随后仅按已核验身份回收该会话，`recovery-02-result.json`、`recovered-session-02-state/`保存结果和记录。此次恢复不是正式stop通过。
- 在已批准方案内修正：`exec-child`在exec ROS前恢复INT/TERM默认处理；残留扫描不读取比本次启动更早且不属本组的进程环境。真exec测试见 `lifecycle-signal-reset-test.json`。旧实现备份 `lifecycle-proposal/failure-02-before/`。独立审查未发现新阻断。
- `startup-20261026-114341` / `startup-03.log` / `stop-03.log`：正式启动五项就绪，正式停止确认全部ROS退出再停自有CARLA，状态清空；无重复KeyboardInterrupt或Python traceback。但CARLA仍Signal11，故P01整体仍FAIL，退出确认不等于无崩溃。
- `carla-sigint-isolation-01/`：原版默认世界、无ROS、无业务换图，SIGINT停止仍Signal11。`carla-gdb-shutdown-01/gdb.log`捕获第一SIGSEGV，栈为Vulkan `FMemoryManager::DumpMemory` → resource heap析构 → memory manager/device/RHI shutdown → engine exit。仅证明本机首次故障位置，尚未证明导致资源残留的根因。
- gdb在打印后续DWARF帧时自身内部断言失败并自动进入转储，已精确结束自有调试器/Engine，失败见 `debugger-failure.json`；未改vendor或系统配置。该诊断不能冒报完整gdb成功。
- 真值埋点扩为读取真实已发布odom/location/TF/chassis对象，检查四元数、frame、同帧stamp、底盘速度单位与有限值，不修改消息；候选数值容差仍待确认，障碍点云/栅格语义尚不包含。`regression-03.log` / XML：636项通过。此前联机证据发生在该扩展之前，不代替扩展后的安装态验收。

## 当前版本的阶段进展、停机与消费者验证

- C++ 工作观测新增真实线程阶段进展，保留任务起点、阶段起点和进展序号；心跳不能推进工作。合法长等待与未标定阶段分开，缺预算保持UNKNOWN。move_base 在原分支中观测暂停、TF不可用、规划、控制和终态；未扩大业务超时、不重复执行有状态判据。`native-source-tests-04.xml`：9项通过，含并发时间戳、阶段进展中断与恢复历史。`build-full-04.log`：28包成功；后续 `build-move-base-05.log` 与 `build-ui-05.log` 成功。
- `startup-20261026-120044` 的停止失败原因为退出瞬间读取新进程 `/proc/environ` 的权限竞态；不把不可读当作已退出。helper现将其视为待核验候选，下一轮重验，持续不可读则超时保留状态。自有进程单测 `lifecycle-unit-06.xml` 3项通过；前一轮夹具错误的 `lifecycle-unit-05.xml` 失败保留。恢复证据 `recovery-04-result.json` 不冒充正式停止通过。
- 该轮只读观察器关闭文件早于执行器回调退出，`live-observation-1792987356312044457/observer-audit.json` 标为 INVALID_FOR_FINAL_ACCEPTANCE；现先关闭执行器再关文件。失败原始日志未改写。
- `lifecycle-ui-05/result.json`：当前正常入口启动 `startup-20261026-121202`，11个源身份/GID均匹配、观察器正常退出；正常stop完成ROS回收后停止自有CARLA，状态释放；实际安装插件全部灯值在源退出后变UNKNOWN，旧样本标为历史。所有7项有限检查为true，但CARLA仍Signal11，`p01_pass=false`、总状态 `PARTIAL_WITH_CARLA_EXIT_FAILURE`。UI为offscreen且visible=false，只证明真实消费者状态，现场可见画面待确认。
- 三个原版独立CARLA退出试验（norhithread/norenderthread/offscreen）均仍Signal11，见 `p01-isolation-summary.json`；未将试验参数引入生产。P01首次故障已定位到Vulkan资源销毁链，尚无根因修复。本地未找到匹配UE4.26完整源码/构建环境，CARLA发行包及引擎重建仍属受保护范围，不能以退出码或进程消失掩盖此失败。

下一组证据为当前版本公共接口2车+2行人、v5保存恢复和自车取消链，源指纹在运行前冻结；这组任务未完成前不计入通过。

## 当前物理场景与真实源负向测试

- `regression-04.xml`：639项Python回归通过。
- `mixed-ego-06`：公共协议检查通过，但归档审核发现4份运动INCOMPLETE；测试清理只等待stop操作回执，未等待实际停稳便关闭会话。`archive-audit.json` 明确FAILED，原档案保留，不改写成功。该轮只能支持所列协议结果。
- `mixed-ego-07`：生产版本不变，测试补齐实际停止终态与原记录器异步关档等待后重跑。2车+2行人真实运动、单独停止/续跑、编辑拒绝、v5配置保存恢复及新actor身份；自车原生真实运动后取消，实际连续停稳后全局/局部/实际轨迹同一stamp清空，独立对象继续运行。9份运动档案和1份CANCELED任务档案complete，writer/drop为零。`rosbag-topic-audit.json` 只读核对含124条ModuleHealth、12条启动清单及路径/控制话题，不外推所有消息语义完整。运行前源码指纹与运行后零变化、239个安装ELF指纹同目录保存。
- 两轮均从正常入口空场景开始。最初SaveScene因未配置初始位姿/目标被原服务以SCENE_INCOMPLETE拒绝，保存实际状态/odom证据，未伪造备份。测试只使用独立ET7对象ID和公开服务，不直接tick或写actor控制，不改变业务地图文件。正常停机释放状态；CARLA Signal11仍在。
- `map-work-stall-01`：隔离ROS域176运行当前安装map节点，唯一测试FIFO阻塞其真实文件open；诊断快照继续递增而LOAD_MAP完成数为0，WORK_PROGRESS_STALE有效。释放FIFO后原解析失败保留MAP_LOAD_FAILED，再仅替换测试输入为原地图的字节副本，同一进程约3秒后恢复健康、历史保留、正常退出0。没有CARLA、权威绑定或UI主张；其状态名FINITE_CHECKS意为有限范围，不是浮点有限数测试。
- 上述测试仍不证明原生到点/障碍停车/绕障全通过，亦不替代三轮关键组合、全部故障/事务矩阵、长稳、最终预算或现场验收。

## LP输入观测与真实同epoch回滚

- LP两条真实回调增加只读有限数检查：PlanningInput的位姿/速度及携带曲线几何，DeciderOutput的位姿/目标位置/速度。原消息、原分支、业务错误码和输出不变；不声称已覆盖输入年龄、请求精确配对、完整几何语义。两类条件独立恢复，severity=1为DEGRADED，界面灰灯带具体原因。
- C++ `Source/Work::condition` 不推进输入/工作/输出计数，不假造阶段进展。独立审查发现恢复/替换会覆盖旧输入证据，现保留原键值并追加恢复/替换时间；两次快照之间发生并恢复的异常也保存来源证据。变更前5文件副本为 `native-input-before/`。最终静态review无新增阻断。
- `build-full-08.log` 全28包通过；最后历史证据修复仅重建诊断库/测试，`build-source-09.log`通过。`native-source-tests-09.xml` 11项通过。`lp-inputs-01/result.json` 隔离域177启动真实安装LP，在原无路径分支向两条业务话题发送NaN/Inf，再分别恢复；实际源报告两个故障，一个恢复不清另一个，稳定窗口后健康，保留两个历史，原无路径分支未产生规划输出，进程正常退出0。这不是活动路径中非法输入的算法容错证明。
- `map-identities-10/matrix/summary.json` 6项有限检查通过：公共同bundle操作不重启；缺地图文件在校验阶段失败不重启；严格核验本次候选launch父进程的PID/start_ticks、会话token、真实启动计划/操作号后，用pidfd仅向该父进程发SIGINT，实际事务触发MAP_SWITCH_ROLLED_BACK。同epoch恢复原bundle，各源重新分配launch/PID并标ROLLBACK；活动地图指针字节与备份完全一致。
- 随后向生产协调器重放11条原启动捕获载荷，协调器实际拒绝日志覆盖11模块，新绑定保持。此项明确为**旧载荷/新DDS GID的合成负向流量**，不是原发布者存活的延迟消息，不能替代所有跨会话保留传输案例。实际权威拒绝原始记录和新旧绑定均在该目录。
- `map-identities-10/result.json`：观察器/正常stop退出0，会话释放，源指纹运行中无变化；CARLA Signal11仍存在。测试候选只保存在新生成bundle中，未覆盖原地图/指针。
- 用户已明确回复“没有现成源码或构建环境”。因此P01需要后续单独的匹配UE4.26源码获取、构建可行性及修复方案；现有授权不扩为修改受保护发行包、安装系统依赖或引擎重建。其余ET7工作可继续，不能把P01开放状态改成通过。

当前剩余重点：完整逐码/逐模块必要输入、依赖、资源与恢复目录及真实边界；其余换图/重置/人工重试/晚订阅矩阵；原生能力独立实测、关键组合重复；当前最终版本30分钟代表长稳与标定后数值门确认；现场UI/时延及独立收尾审查。上述证据不是阶段验收关闭。

## 统一诊断三项遗漏修复（检查点11）

独立审查发现并修复三项可定位遗漏：scene 原任务入口使用的 tracker/action 依赖未计入统一健康；GP 初始化失败仅进入旧故障通道；LP 实际 TrajectoryInfos 的非有限输出未检查。修改前副本为 `runs/extra-task-7/20261026/continuation-01/coverage-before/`，增量差异为同目录上级 `coverage-11.patch`。

- scene 只读消费原 SimStatus 的 `tracker_ready`、`algorithms_ready`，分别记录活动故障、恢复和历史。Action 端点可用仍不代表算法工作健康。局部26项通过，适配器完整回归 `regression-11.xml` 为640项通过。
- GP 在真实 initialize 起点建立 Work，参数加载、内联规则、规则文件打开/解析四个原失败 return 前记录原码、原因、阶段和证据；不改原返回或旧诊断。初始化条件独立，不被普通服务成功清除。`gp-initialization-11/result.json` 在隔离域178启动真实安装GP：上述四个失败及正常默认初始化均通过，旧/新码一致，每个进程只有一次真实初始化工作，输入/输出计数未伪增，正常退出0。此测试没有CARLA、权威身份或UI主张。
- LP 两个实际轨迹 publish 返回后只读观测同一消息：轨迹位置/方向、全部浮点标量、目的地、旋转中心和旋转量。`LP/NON_FINITE_TRAJECTORY_OUTPUT` 为独立FAULT条件，仅该输出流再次有效才能清除。检查不修改输出、不补算法能力、不新增工作计数；有限性不等于几何、归一化、物理可行性或新鲜度。
- 新 `Source::observe` 把诊断参数构造也纳入异常边界；异常只锁存UNKNOWN，不抛回业务。`native-source-tests-11.xml` 12项通过。`lp-trajectory-tests-11.xml` 2项通过，逐字段NaN/正负Inf边界，以及实际DDS诊断条件跨其他正常工作保留、有效输出稳定窗口恢复与历史保留。该LP测试使用受控消息调用真实观测代码，**不声称真实算法在活动场景产生过这些非法轨迹**。
- `build-full-11.log` 28包成功；新增LP测试目标后 `build-lp-tests-11.log` 成功，原编译告警保留。只读独立复审 `coverage-review-11.json` 无新增阻断；本轮最终源码/安装ELF指纹分别为 `source-fingerprints-11.json`、`installed-elf-fingerprints-11.json`。前一轮物理场景不能代替本轮版本运行。

H01/H02仍未关闭，D04资源超限的生产检测仍未实现；只读资源采样不能替代检测。下一步以本轮版本准备已批准30分钟代表配置标定（至少10分钟实际活动闭环），如实保留缺测与失败，然后提出最终数值门。P01、其余矩阵、现场UI与最终独立验收仍开放。


## 首轮30分钟标定审计及控制拒绝证据修复（检查点13）

本轮标定 `runs/extra-task-7/20261026/continuation-01/calibration-11/` 已终止并完成只读审计。就绪后实际观察1804.147秒，10个原生任务累计601.195秒符合已声明的双端点、实际速度、新鲜控制及轨迹条件；原始重算发现0个被虚增计入的区间。另完成2车2人公开接口生命周期、v5恢复及自车运动取消。11份task与9份motion归档完整、无写入丢弃，记录中未发现碰撞；原生任务均取消，原goal_reach判定仍失败，不能改写为原生到点通过。

1789个资源样本无采集报错/缺失已核验根进程，最长采样间隔5.335秒，不能称严格1Hz连续覆盖。采样窗口日志增长约5.84GB，GPU两类热降频标志均未激活；CPU降频计数/频率及空闲阶段逐帧时延未覆盖。RSS相加重复计共享页，主机/GPU数据含其他负载，不据此宣称无泄漏或整机容量通过。

观察到16个后来恢复的源事件：启动/恢复期间真值过期、任务启动附近依赖未就绪、控制输入过期，以及空闲阶段约1283秒处的工作停更/真值过期/依赖未就绪/控制过期。最后一组与资源采集耗时5.335秒在时间上相近，**共同根因未确定**；原始事件元数据不足，不作正常事件排除。结束时11源均核验匹配且无活动事件，仅代表最后时点。详见 `calibration-11/audit.json` 与 `calibration-audit-13.json`，原始日志不改写。

正常stop退出0、状态释放，源码855项/安装ELF239项/探针指纹均未变化；CARLA仍Signal11。根入口进程回收成功不等于P01修复。标定冻结已在终止后解除，后续源码版本不能继承这次长稳结论。

诊断后续修复仅涉及ControlGate实际拒绝的只读呈现：六类现有拒绝纳入UI目录，活动拒绝将OK降为DEGRADED，保留UNKNOWN/FAULT优先级；拒绝及后续合法输入关闭事件均重启诊断恢复窗口。Python IssueLedger增加内部事件区分键和原始证据，恢复追加时间不覆盖首次证据。控制授权、原拒绝分支和实际输出均未改。恢复副本见 `event-coverage-13-before/`。独立审查发现的事件晚于快照发布时间问题正在按同一取样时点及版本检查修复；失败测试轮原样保留，最终结果见本节后续记录。

ET7继续开放：操作拒绝/异步失败的统一历史、runtime具体安全分支、逐码目录、资源检测与数值门确认、其他真实矩阵及最终版本长稳/现场UI/P01均仍未完成。用户仅确认有GitHub账号与现有CARLA为发行包安装，未确认Epic关联引擎仓库访问；未下载引擎、安装依赖或修改发行包。

检查点13最终验证：`control-evidence-review-13.json` 及 `control-evidence-13-final.patch` 保存最终差异与独立审查。35项针对测试、最终645项Python回归通过，28包统一构建通过（其后仅symlink安装的Python修复）。中间整段快照持锁方案被原业务不阻塞测试判失败（13b），已弃用并保留失败证据；最终使用锁内一致时点复制、锁外序列化和控制条件版本检查，两个交错回归通过，reviewer复审无新增阻断。上述属于受控原分支及源码/构建证据，新版本真实DDS拒绝至UI矩阵仍待验证。


## 原操作结果与runtime具体原因接入（检查点14）

按已审事件覆盖方案接入 scene/runtime/supervisor 的现有服务出口，含SceneMotions转发及runtime异步Future完成。原accepted/success=False响应、FAILED终态、原回调异常（随后原样抛出）进入完成事件历史，保留原码、operation、请求/实际epoch和对象信息，不改变返回/await语义，不虚增工作或制造模块故障。协调器仅以自身session/authority/PID/start_ticks/event sequence写现有journal，不冒充11行子模块；其可信UI日志投影仍待实现。

runtime原碰撞/碰撞记录失败/旧上下文/活动动态对象时换epoch/遗留身份/行驶换上下文分支保留具体事件。独立review要求补齐碰撞source actor归属，已保留source_actor与other_actor分别的实际ID，受控原回调验证source=42/other=5不混淆。现有SAFETY_LOCK_ACTIVE继续独立；历史事件不等于故障解除，runtime故障锁仅在原构造时初始化false。scene依赖事件也保留首份原tracker、task和epoch证据。

恢复副本 `event-outcomes-14-before/`、增量 `event-outcomes-14.patch`、复审 `event-outcomes-review-14.json`、9项新事件语义目录片段 `outcome-event-catalog-14.json` 均位于 `runs/extra-task-7/20261026/continuation-01/`。目录片段不是全D02目录，旧182字面量/65枚举候选清单不改写为已覆盖。

验证：655项Python回归通过、最后10项定向测试通过、28包统一构建通过。新增测试覆盖原runtime拒绝和碰撞分支、Future未完成不提前留结果、异常原样传播、诊断失败隔离、历史丢失UNKNOWN及root身份/非有限证据标记。独立review复审未发现剩余阻断；受控回调层级不冒称物理故障实测。

真实安装态核验 `operation-events-14/result.json`：正常启动会话 `log/startup-20261026-134752/`，向scene set_goal、runtime set_initial_pose、协调器reset_scene提交过期epoch，三者原响应均STALE_SCENE_EPOCH且拒绝。11源实际GID/启动身份匹配，真实插件显示scene/runtime操作号和拒绝历史，协调器journal的生产者身份与当前权威锚一致。最终11源健康OK、场景epoch1/EDITABLE、无fault、实际静止，证明本组请求拒绝没有被误当模块损坏；不替代全部拒绝类别/异步失败/UI矩阵。正常stop退出0、状态释放、857项源码指纹无变化；CARLA仍Signal11，P01开放。


## 协调器可信历史投影（检查点15）

协调器原操作历史现已接入“地图/换图”详情。读取当前已核验权威锚所在目录的唯一日志，核对producer/session/authority/PID/start_ticks/boot及事件序号、时间；拒绝符号链接/FIFO、错误身份、乱序/未来事件和文件替换/截断。每次最多256KiB、单行1MiB、展示最近8项/每项8192字节；未读完、末行未完成、丢序/非法、文本截断均明确。显示使用原JSON字节保留大整数证据，不通过Qt重序列化改写。未知代码显示未映射。根生产者退出后仅保留历史，新authority重新建投影，不改变健康灯、控制、恢复或11个子模块身份。

真实正常会话 `log/startup-20261026-140704/`、`authority-ui-15/result.json`：三类旧epoch服务请求仍按原规则拒绝；11源实际GID/启动身份匹配；原协调器操作号和核验标识进入实际安装插件，地图灯保持原模块健康。关闭并重新打开插件后仍能核验来源并显示已有历史；正常stop后root标历史、原事件保留、所有灯未知。源码及安装ELF指纹运行期间不变，停机回收成功；CARLA仍Signal11。

本次offscreen实际插件文本状态测量：root服务响应收到→首次UI记录0.399秒；新插件进程启动→核验且显示已有历史2.639秒。各一份样本，不是P95或用户实际屏幕可见验收；仅约622KB本会话journal，不代替大日志追赶、慢盘或持续增长时延。普通文件O_NONBLOCK不提供磁盘/元数据墙钟超时。当前Qt JSON元数据整数范围≤2^53−1，主机单调时间超过约104.25天时事件会拒绝核验；未宣称完整uint64时间域，原日志仍保留。

验证为28包完整构建、RViz包20项注册测试（新增8项）通过，独立只读review未发现当前环境阻断。第一轮7个测试因夹具没有实际锚文件而失败，修正夹具前置后通过；原失败留证。另一次误在工程根执行构建，被重复包检查阻断、未进入包编译；仅marker的根build/install已可恢复保存，源hash相对检查点14只有本轮3个预期UI文件变化。详见 `root-build-attempt-15/incident.json`，不将误执行当验证成功，不猜测恢复旧log/latest指针。最终正确工作区构建为 `build-full-15d.log`。

恢复副本 `authority-ui-15-before/`，差异 `authority-ui-15.patch`，验证及边界 `authority-ui-review-15.json`。根UI缺口本轮有限关闭，但完整D02目录、各模块负向/恢复、资源探测与门确认、首轮未解释停更、最终版本长稳、原生能力、现场UI和P01仍开放。


## tracker同步诊断输出隔离及短回归（检查点16）

首轮标定原日志三个相邻记录证明：on_odom同步诊断输出代码段耗时1.711884秒，随后实际tick间隔1.748143秒并进入stale_state。计时包括dict/JSON构造、logger调用及区间内调度停顿，不能唯一归因于logger内部I/O、磁盘或系统调度；相近的资源采样5.335秒延迟仍不能据此认定共同根因。原始行及路径保存于 `runs/extra-task-7/20261026/continuation-01/tracker-log-block-evidence-16.json`，原日志未改写。

tracker现已移除receive/timing/reason三处同步console输出。原输入、规划、状态话题、控制命令、安全门和故障ledger未改变；复用现有DiagnosticSource后台线程发布固定大小的最近输入、最近tick及进程生存期最大间隔，未新增线程、队列或控制所有者。快照中的 `tracker_input_at_snapshot` 独立呈现输入进展，`callback_timing.receive_at_tick` 保留该工作时点的输入；输入继续不能推进工作完成或解除WORK_PROGRESS_STALE。最大值携带原task/epoch，字典替换而不原地改写。观测是抽样加最大值，不是逐回调档案；非故障瞬态reason转换不保证逐条持久化，原20Hz状态话题仍保留。

修改前四文件副本 `tracker-observation-16-before/`，最终增量 `tracker-observation-16.patch`，审查 `tracker-observation-review-16.json`。659项Python完整回归通过，28包统一构建通过；最后Python观测补充由安装态symlink直接加载，实际导入路径已核验。阻塞真实诊断publish出口时20轮真实ROS消息回调仍输出控制；输入继续但工作停更仍FAULT，诊断异常隔离且UNKNOWN。独立review发现的输入证据依赖tick盲区已修复并复审通过。

真实安装会话 `log/startup-20261026-142832/`，`tracker-live-16/result.json`、`audit.json`、`tracker-audit.json`：就绪后103.435秒，一项原生任务有效运动60.105秒，双端点/新鲜控制及轨迹原始重算无虚增，随后按原接口取消。11源身份/GID匹配、无接收错误、源码/安装ELF/运行探针指纹无变化。tracker源发布最大间隔0.506秒，进程生存期最大tick间隔0.150秒、最大输入间隔0.353秒；新输入与时间证据实际到达。两条TRUTH_STALE历史均发生并恢复于ready之前，无ready后新增故障事件；不把历史删掉。任务1332帧、无记录丢弃/写入错误/碰撞，rosbag退出0；33条归档未接受控制由原control_not_allowed分支产生，观测探针含前后窗口共41条同原因，不能当作新ControlGate输入拒绝。任务CANCELED，原goal_reach仍NOT PASSED。

资源采样102份无采集错误，最长间隔1.551秒。本轮分阶段计时将最长采集中的温度读取定位至1.463秒；仍不是严格1Hz，也未定位到具体通道。CPU降频计数/频率和空闲逐帧覆盖仍缺失，无生产资源超限检测及最终数值门主张。此短回归未复现旧长停顿，不证明任意主机/存储负载下不会再停顿，不能代替最终30分钟长稳。

正常stop退出0、状态释放，launcher130属正常SIGINT；CARLA仍Signal11，P01开放。全ET7仍待完整逐码/健康矩阵、真实负向与恢复/身份矩阵、资源探测与数值门确认、原生能力与关键组合、最终版本长稳及现场UI验收。需求文档页首“未实施”已按事实更正为“实施与验证进行中，未验收”，验收标准未放宽。

补充只读核验：停机后逐温度通道三轮共48次读取，最慢约0.013秒（`temperature-channel-read-16.json`）；未复现联机温度阶段1.463秒耗时，不能据此锁定具体通道或宣布采样延迟解决。下轮联机需带逐通道计时。


## 连续帧证据与资源采样补齐（检查点17）

runtime现通过既有DiagnosticSource保存最近128次真实帧完成记录，包含源内连续序号、观测单调时间、CARLA帧号/仿真时间、原tick耗时、task/epoch及原控制结果。固定窗口与工作报告同锁提交，快照复制后锁外序列化；无新增线程、tick或控制所有者，不改变原物理/业务/控制流程。窗口重复发布，消费者按source identity+sequence去重并核对缺口；缓存滚动不等于持久化，未留存起点与观察器退出后的范围必须披露。耗时是原tick主体至诊断入口的度量，不是渲染GPU帧时间，也不含该诊断调用自身开销。RViz仅显示窗口字节数及原始日志位置，完整帧数据仍在源消息/会话日志中。

新资源探针采24个CPU scaling_cur_freq路径、48个thermal_throttle计数路径，逐温度通道记录读取起止与耗时。三样本全传感器探针真实捕获NVMe温度读取0.820秒和0.437秒，证据 `resources-smoke-17/`、原脚本 `sample-resources-17-all-sensors.py`。默认代表配置资源采样明确使用本机coretemp的13个CPU温度通道及nvidia-smi GPU温度，3个NVMe通道列为范围外跳过；需要额外磁盘温度时可显式选择，不能把它冒称已采集。CPU频率变化不直接判热降频，共享package计数不相加；缺路径/读错保留错误，CPU在线集合变化时原覆盖不可继续宣称完整。

验证：661项Python回归、28包完整构建、RViz colcon汇总24项零错误/失败，帧审计器6项负向用例通过。新增并发测试在帧窗口序列化被阻塞时仍完成130次runtime观测，旧窗口不变；跨epoch允许原帧号重置而源内序号连续。审计器检出窗口漏段、重复序号冲突、未来时间、空证据及非法耗时，不能通过补帧制造成功。独立审查的锁一致性、UI文本负载和非法统计异常均已处理。恢复副本 `resource-frame-17-before/`，差异 `resource-frame-17.patch`，审查 `resource-frame-review-17.json`。

真实会话 `log/startup-20261026-144838/`、`resource-frame-live-17/`：就绪后103.246秒，原任务有效运动60.102秒，原始重算无虚增，随后正常取消。重建2077条真实帧记录（该源内序号从1开始），观察窗口内无序号缺口/物理帧跳号，包括51条无task帧、1295条控制接受帧。原tick耗时P95 26.597ms、峰值46.036ms；观测完成间隔P95 73.282ms、峰值92.468ms，两者不同，不混称渲染FPS。runtime_tick诊断调用峰值0.195ms，snapshot峰值3.577ms、publish峰值3.981ms。该数据仅是本次短场景的实测，无新性能门通过主张。

104份资源样本无采集错误、无根进程缺失，24/48接口均覆盖且CPU在线集合稳定；采样间隔最大1.001211秒，采样执行最大0.115158秒，未观察到CPU热计数增加，GPU两类热降频标志均Not Active。11源身份/GID匹配且最终OK，两条tracker启动真值历史均在ready前恢复，无ready后新增源故障。实际offscreen插件178份状态，帧摘要可见且不展开原始窗口，采样间隔最大0.536秒；不等于用户屏幕可见延迟或P95验收。

原始诊断单份evidence最大约39.9KB，源会话journal约14.1MB；本轮日志主要为约582MB任务rosbag，不能把全部增长归因帧窗口。发现旧采样的文件大小相加会重复计glog软链接别名；原样本不改写，后续探针以device/inode去重并注明是逻辑文件字节、不是分配磁盘块，修改前脚本保存为 `sample-resources-17-before-log-dedup.py`。

源码/安装ELF/探针冻结期间无变化；正常stop退出0、状态释放，CARLA仍Signal11。上述不是原生到点或全ET7验收。第二轮30分钟代表配置标定 `calibration-17/` 已启动，使用当前冻结版本，至少10分钟原生有效运动并复用既有独立动态/取消场景；新增CPU与连续帧证据用于后续数值门建议。标定未结束/审计前不宣称长稳通过，期间不修改生产源码。


## 源码目录审计与第二轮标定中间证据（检查点18）

新增[故障与健康目录](Extra-Task-7故障与健康目录.md)，机器可读 `diagnostic-catalog-18.json` 索引15命名空间124项码定义/发码映射，保留原词法条件、来源hash、测试文本导航和exact namespace/code的历史事件引用。静态引用不作为分支执行或边界通过证明；完整D02/H01/H02仍未关闭。独立review纠正初版MOTION严重度、完成事件恢复模板、GP4002默认参数及LP数字码分类，初稿保存 `catalog-18-before-review/`；一致性检查为 `catalog-checks-18.json`，审查为 `catalog-review-18.json`。

发现确定缺口：SCENE_AUTHORITY_LOST可以由原动态状态失联分支进入MotionProgress.fault，但MOTION_FAULT_CODES未登记，当前原串保留且UNKNOWN；已锁存时不覆盖此前scene_error。另LeaseGate实际拒绝原因、部分输入frame/年龄、move_base整体cycle预算0及生产资源超限判定仍待补。当前30分钟标定期间保持生产源码冻结，不提前修改或把目录当作实现证明。

`calibration-17/audit-interim-18.json` 是运行中只读中间审计，非最终结论：10个原任务有效运动601.412秒，重算无虚增，混合动态/v5恢复及ego取消探针均已完成。前1277资源样本无读错/根缺失，最大间隔约1.00234秒；观察到12个后来恢复的源事件，必须逐项解释。

其中LP真实调用call_token4366耗时978545528ns，产生WORK_PROGRESS_STALE/WORK_BUDGET_EXCEEDED，并伴随tracker TRAJECTORY_STALE。原glog同线程在14:58:56.486347的onPlanningInput输入日志与14:58:57.461884的setGlobalLimit首条日志之间有0.975537秒间隔。只读解码该已完成任务原rosbag，匹配输入pose(360.26,-228.40)、sim 239.822秒且has_curve=false，排除了这次调用的嵌入curve setPlan分支；期间runtime真实物理帧仍推进。证据 `lp-overrun-timeline-18.json`、`lp-overrun-original-inputs-18.json`、`lp-overrun-frames-18.json`。

此区间包含同步LOG(INFO)、简单条件/限制赋值及可能调度停顿，尚不能唯一证明日志I/O或调度根因。原LP main明确FLAGS_logbufsecs=0，本机glog 0.5.0+really0.4.0-2头文件说明该参数是最大缓存秒数；这只是定位线索，未修改日志策略、算法或预算。不得通过扩大0.5秒原安全门/候选预算消除失败；最终标定审计后继续定位。


检查点18最终标定审计：`calibration-17/result.json` 已终止，`audit.json`、`resource-audit.json`、`frame-window-audit.json`及`calibration-audit-18.json`完成核对。就绪后1802.515秒，活动601.412秒，原始重算无虚增；11份任务与9份motion归档均完整、无写错/丢弃/非忽略碰撞。任务仍全部CANCELED，不是原生到点通过。

1801份资源样本无读错/根缺失，最大采样间隔1.002906秒，采集执行最大0.107614秒；CPU在线集合稳定，未观察到热计数增加，GPU两类热降频标志均Not Active。原始频率/温度仍保留，不以频率变化直接判断热降频。13个CPU温度通道峰值最高87°C，GPU峰值74°C；这些是实测，不是未经确认的温度通过门。自有RSS和峰值约4.40GB仍含共享页重复，不作无泄漏证明。

两个runtime source分别重建13594、22283条记录（合35877），各自源内从序号1起无窗口缺口/物理帧跳号；跨进程替换/加载和观察器退出后的区间不拼成一个连续运行源。原tick主体耗时分别P95约29.218/31.863ms、峰值48.566/54.511ms；观测完成间隔峰值约92.199/98.763ms。诊断窗口不等于渲染GPU帧数据。去重inode后的会话逻辑日志增长约6.054GB/1801.719秒，仍主要受任务rosbag影响。

12个事件最终均inactive，但原始first和latest issue分别保存：预就绪/恢复真值过期、零仿真时间制动命令被原门拒绝、预期MOTIONS_NOT_STOPPED双投影、一次新task制动命令到达时runtime实际task仍为空，以及LP超预算与tracker轨迹过期。启动先后关系只能按已观测字段说明，未直接追踪的TaskContext回调顺序不冒称已证明。**LP约0.979秒停顿仍未解释，因此不能宣称本轮长稳正常通过**。

最终11源身份/GID匹配且OK只代表最后时点。正常stop退出0、状态释放、launcher130；源码/安装ELF/探针运行期间指纹无变化，CARLA仍Signal11。源码冻结已在正常终止及指纹核验后解除。下一步优先修复SCENE_AUTHORITY_LOST统一码遗漏、增加LP可区分日志/实际计算的只读计时并复现，不放宽原0.5秒安全门；其余完整输入/恢复/身份/原生组合、资源生产检测/数值门及现场UI/P01仍开放。


## 场景权威失联统一码与真实停车验证（检查点19）

补齐原`ScenarioMotions.before_tick`已有的`SCENE_AUTHORITY_LOST`统一诊断与RViz码目录，原1.5秒失联条件、停车、runtime安全锁及恢复行为不变。新增原分支单测核验1.5秒边界、actor/motion归属，以及收到健康状态不擅自解锁。目录增量为 `diagnostic-catalog-delta-19.json`，原124项冻结索引保留，合计125项源码映射仍不等于逐码验收。

LP在原输入LOG前后、原setGlobalLimit前后增加steady_clock计时，结果附在原完成证据内；原算法、日志策略、0.5秒预算/安全门不变。原生诊断完成历史现在复制同一次调用的evidence并加`source/`前缀，避免短失败/超预算被下一次成功调用覆盖；已有事件元数据不被覆盖。边界：空global_plan提前返回不带这组计时；四时点不覆盖此前mutex/日志和后续计算/publish；256条历史数量上限不是字节或执行耗时硬上限。差异/恢复点为 `scene-loss-lp-timing-19.patch`、`scene-loss-lp-timing-19-before/`，独立审查见 `scene-loss-lp-timing-review-19.json`。

验证：662项Python回归通过，全28包构建通过；本轮受影响27项实际gtest通过（诊断源13、权威历史8、消费者4、轨迹有限值2），XML已复制到证据目录。编译保留原LP告警，不把构建通过当联机成功。

真实会话 `log/startup-20261026-154827/`，证据 `scene-loss-live-19/`：先通过原生公开任务完成60.141秒有效运动并正常取消；任务仍CANCELED，不是到点通过。随后仅配置一个原生行人，确认RUNNING、实际速度及runtime/recorder均OK，核验本次SceneManager启动绑定、authority、祖先关系、boot/start_ticks/executable并持有pidfd后，只对该进程SIGSTOP。观察到实际T态，2.501807秒后finally通过同一pidfd SIGCONT；没有暂停runtime或新增控制/tick来源。

暂停期间runtime真实帧14415～14463共49帧继续推进，recorder有5份正常源快照、实际工作完成计数148→152，并保存50行运动记录。目标actor27 / motion-97975071d40c4c828767c2e1b77e6cf1原FAULT为SCENE_AUTHORITY_LOST，MOTION severity2、对象/轮次及source GID/身份一致；原runtime安全锁有效。订阅观察到故障距SIGSTOP约1.384秒、连续停稳确认约2.483秒，实际速度0；原阈值从最后接受的scene状态开始计时，早于SIGSTOP，不能将这些接收延迟当成精确1.5秒边界测试。边界由原分支单测覆盖。

恢复通信后101条真实motion消息对应连续物理帧14465～14565，仿真时间递增、最大接收间隔约0.051秒，保持FAULT/停稳/速度<0.05；10份后续runtime快照均保持原安全锁。恢复最先收到的1条EDITABLE比同期motion真值陈旧约2.55秒，不能算新鲜健康恢复；随后10条原FAULT通过同轮次motion时间戳新鲜度及递增核验，不冒称真实健康恢复场景通过。实际offscreen安装插件有12份含明确MOTION/SCENE_AUTHORITY_LOST文本的状态：scene仍失联时组合灯2次UNKNOWN，通信恢复后10次FAULT；详情默认折叠，不等于用户已看见或现场视觉验收。motion档案complete=true、outcome=FAULT、无写错/丢弃。最终11源身份/GID一致，诊断FAULT是本例预期，不能要求全灯绿。

负向证据共10事件：2个启动ready前tracker TRUTH_STALE已恢复；本例runtime安全锁、motion失联及scene后端fault保持；scene工作停更及4个依赖未就绪在恢复后消退。后者发生在恢复最初回调处理阶段，不用它们替代目标失联因果链。所有原始first/latest事件保留在audit.json。独立复审将仅“CONT后收到消息”的弱新鲜度判据改为同期真值/仿真时间戳，并加入连续物理帧及持续安全锁断言；初版结论保留在audit-initial-19.json、audit-before-freshness-review-19.json，不改原始数据。审计脚本首次因误读窗口键`frames`而KeyError，实际格式为`samples`，修正读取后运行；未更改原始样本。

**LP计时尚未完成联机取证**：本次2Hz源快照中0份包含分段计时，后续CONTROL_COMPUTE会覆盖模块最近完成的evidence；本例也没有真实LP超预算。超预算历史保存的单测通过不能补作真实LP证据。先前约0.979秒停顿根因继续OPEN，下一步需保证低频快照可观测分阶段结果后重新复现，不能放宽门槛。

正常stop退出0、状态释放、launcher130，运行冻结期间源码/安装ELF/探针无变更；CARLA仍Signal11，P01未修复。源码冻结已解除。该有限场景的真实失联/停车/显示/锁存通过；完整故障恢复矩阵、最终资源数值门/生产检测、剩余输入/身份/原生组合及现场UI仍开放，ET7不可验收。用户确认只有GitHub账号及已安装CARLA发行包，没有现成引擎源码/构建环境；Epic关联及对应引擎源码访问能力未确认，不推定已有源码条件。


## 原生阶段完成证据留存与联机核验（检查点20）

针对检查点19真实快照始终被CONTROL_COMPUTE覆盖的问题，现有原生DiagnosticSource在原mutex内按模块及原完成phase保留最近一次完成记录。快照追加 `completed_phase/<phase>/` 下的call_token、完成单调时间、完整调用/末阶段耗时、原结果和`source/`证据；不伪造额外工作，不新增线程、消息字段、控制来源或业务接口，不改算法/日志策略/预算。缓存不是逐调用历史，原超预算完成事件仍独立留存。阶段记录的旧时间不能当当前模块进展；并发同phase调用可能逆序完成，token不保证递增。

新增缓存上限为每模块16个phase、phase及result各128字节、每phase32对证据且key/value合计8192字节；检查后才复制。超限仅保留已标明旧调用身份的旧缓存、增加专用丢弃计数并持续UNKNOWN，原finish仍移除在途调用、更新原工作/输出/结果及条件。以上只约束新增缓存，不声称原任意evidence、历史事件或序列化传输具有同样字节上限。恢复点 `phase-evidence-20-before/`、差异 `phase-evidence-20.patch`、独立审查 `phase-evidence-review-20.json`。

全28包构建通过；31项本轮受影响实际gtest通过（诊断源17、历史8、消费者4、轨迹2）。新增4项覆盖跨phase隔离/同phase替换、16/17容量、8192/8193字节、32/33对和128/129元数据边界，超限不虚增/跳过原工作并明确损失。原并发测试也执行新缓存路径；没有把建议补充的新字段并发断言说成已新增。Python生产源码本轮未改，沿用检查点19的662项证据，未重复执行。

真实会话 `log/startup-20261026-160128/`，`phase-evidence-live-20/`：就绪后103.839秒、原任务有效运动60.141秒，正常取消及路径清理，原始重算无虚增。205份真实快照包含132次不同PLANNING_INPUT完成，全部在模块CONTROL_COMPUTE完成后仍保留相应规划计时，调用身份/时间/同次证据不变，缓存丢弃0；实际offscreen插件174份含相关字段，不是现场视觉验收。132次可见调用的原LOG区间P95 0.134814ms/峰0.166034ms，至setGlobalLimit前间隔峰0.002004ms，setGlobalLimit区间峰0.055756ms，完整调用P95 3.496850ms/峰5.126593ms。这些是快照采到的调用子集，不能外推全调用分布，更不能把此前0.979秒停顿判已修复。

新审计初版错误省略module_id，导致同一move_base进程内decider/move_base各自INITIALIZATION token1被误认同一调用；实际二者有不同模块及完成时间。原失败 `phase-evidence-audit-initial-module-key-error.json`、反例 `auditor-module-identity-correction.json`保留；修正为source/module/phase/token后原始记录核验无冲突，不改生产数据。

观测到2108个源内连续物理帧，原tick主体P95 26.062ms/峰44.090ms；观测完成间隔峰91.450ms。104份资源样本无读错/根进程缺失，采样间隔峰1.001152秒、执行峰0.111937秒；未观察CPU热计数增加，GPU热降频标志Not Active。原生消息evidence key/value实测峰值LP2065字节、map1078、GP854、decider853、move_base1213；不是序列化总大小。上述不建立新增性能通过阈值，也不替代原生诊断finish函数自身开销的专门测量。

负向保留：ready前一次runtime stale_on_arrival和两次tracker TRUTH_STALE均已恢复；ready+1.726秒出现scene TRACKER_DEPENDENCY_UNREADY。原证据显示已发布新task，而SceneManager最近tracker_status仍task_id空、reason=no_task_lease；约0.468秒后收到tracker_ready=true。这里只证明任务切换期间存在真实短暂未就绪，不推断未记录的内部回调顺序。11个源最终身份/GID匹配，实际LP未见超预算；正常stop退出0、状态释放，源码/安装ELF/探针指纹不变，CARLA仍Signal11。

短测通过“阶段证据可观察”有限项；原LP偶发停顿、P01、其余输入/故障恢复/身份/原生组合、资源生产检测及最终数值门、现场UI仍OPEN。准备以同一生产版本执行下一轮已授权30分钟代表场景，继续≥600秒真实原生有效运动、混合动态与取消，使用新计时定位偶发停顿；运行期间冻结生产源码，结束后再审计，不能以达到时长自动判通过。

检查点20运行补记：`calibration-20/` 已启动并进入原生任务阶段，会话 `/home/leador/planning_sim/log/startup-20261026-160801`。生产源码/安装ELF/探针冻结，等待本轮正常终止及审计；未提前宣称长稳通过。运行句柄与下一入口见 `checkpoint-20.json`。


## 租约拒绝观测候选与运行中审计（检查点21）

`calibration-20/` 仍在原句柄运行，生产源码/安装产物冻结。本轮只在 `lease-observation-proposal-21/` 准备下一步精确候选及测试，**没有应用到ws/src或安装态**。原LeaseGate.receive只返回bool，runtime/tracker均未记录拒绝原因；原True也可能因已关闭锁而不授权。候选保留原context→sequence→fresh短路次序和fresh/valid/reset控制语义，仅增加实际分支last_receipt_reason，分类context_mismatch、sequence_not_increasing、non_finite、future_stamp、stale_on_arrival。

核心原/候选对照14个明确边界/锁存案例、2000组共100000次receive/valid/reset调用，逐步比较原返回值及全部原门状态，无差异；只排除新增诊断字段，不包括任意重载Python类型或真实ROS/物理验证。`equivalence.json`、`check-equivalence.py`保存种子、原/候选hash和范围。

六文件集成候选 `integration-proposed.patch`：原runtime锁内捕获本次输入/同次sim与wall/原bool和原因/门状态，锁外记录诊断；tracker同次时间，不调用会改变锁存的valid。已有DiagnosticSource持有接收/拒绝计数和固定最近receipt，按捕获时间防止慢观测覆盖较新receipt；拒绝作为LEASE_REJECT历史severity1保存，接受且closed明确分开。receipt里的门状态只表示接收后历史，不代表快照时仍有效；无新输入时valid仍能关闭，reset后旧receipt身份不变，不能继承为新任务授权。完成历史仅覆盖接收拒绝，不宣称租约流缺失/超时完整检测已实现。

精确原/候选callback AST配合真实纯Gate、假node/time/message/sink完成runtime/tracker×正常/抛异常sink×7次共28次调用对照，原门状态一致；runtime诊断sink证明业务锁已释放，reset不改已捕获历史。该证据不是安装态回调验证，见 `callback-equivalence.json`。

独立审查发现初版在Source外层RLock中调用completed_event，导致JSON编码实际上仍持共享观测锁。已在候选修正为共享_completed_problem锁外构造，再锁内原子更新计数/最新receipt/ledger；前版以before-lock-review保留。10项候选Source层测试（真实ROS消息类、假Node/Publisher）通过，覆盖两消费者历史身份与不虚增工作、accepted但closed、旧capture晚记录、257项历史丢弃UNKNOWN、未知码内部错误及JSON受控阻塞时真实runtime_tick/tracker_received继续推进。见 `source-tests.xml`。仍待正常标定结束后备份/应用、正式包测试/构建、安装态与真实消费者验证，未把候选测试算生产能力。

标定运行中 `audit-interim-21.json`：10个原任务有效运动601.461秒，原始逐帧重算无虚增；混合2车2人/v5恢复和ego取消探针结束，11份task均CANCELED且complete，9份motion档案complete。前881资源样本无读取错误，启动/切换依赖、原拒绝及预期MOTIONS_NOT_STOPPED事件仍保留；本中间时点没有LP超预算事件。中间阶段计时样本不是终态/完整覆盖，也不能证明此前0.979秒根因已消除。

P01条件核验仍未完成：用户只有GitHub账号和发行包；已再次核对[CARLA 0.9.16官方构建说明](https://carla.readthedocs.io/en/0.9.16/build_linux/)，其修改版UE4.26仓库需要GitHub与Epic关联。本轮向用户发起的是登录后能否查看CarlaUnreal/UnrealEngine文件的访问结果询问，不请求密码/令牌、不推定有下载/系统安装/引擎重建或替换vendor授权。等待访问条件期间继续其他ET7工作。

检查点21候选复审补充：共享锁范围修正通过独立复审；另从稳定OK补验一次历史拒绝保持OK、257项历史溢出变UNKNOWN且成功接收不能消除丢失，候选Source测试现12项通过。原10项结果及测试前版保存before-overflow-review；六个生产目标文件hash仍与候选前相同，未应用。详细边界见 `lease-observation-proposal-21/review.json`。


## 租约接收诊断落地与第三轮标定终审（检查点22）

检查点20标定已正常结束，源码冻结解除。`calibration-20/` 共1801.029秒观察、601.461秒原生有效运动，11份task档案全部complete且CANCELED，9份motion档案complete；取消不等于到点通过。1800份资源样本覆盖完整，两个runtime来源分别记录13624、22301个源内连续帧，不跨重载拼接为连续帧。1272次可见LP完成调用最大4.811ms，分段留存有效；此前约0.979秒停顿未复现，根因仍开放。

资源原始样本seq684明确出现一次GPU硬件热降频Active，GPU核心72°C，前后样本Not Active；不能据此推断持续1秒、72°C触发阈值、实际降频幅度或CARLA唯一因果。CPU热计数无增加，不能抵消GPU证据。14个诊断事件最终均inactive：4次启动/重载真值未就绪、2次原控制拒绝、6次任务切换依赖未就绪、2次预期运行中编辑拒绝。详细分类、原始证据及边界见 `calibration-review-22.json`、`calibration-20/thermal-original-rows-22.json`。本轮不判T7-07通过。

已将检查点21独立复审后的六文件租约观测候选应用到生产，hash与候选一致，修改前备份 `lease-observation-22-before/`。原LeaseGate短路次序、fresh/valid/reset、0.5秒安全门及控制行为保持；新增五类LEASE_REJECT完成历史、实际接收/拒绝计数及最近接收的历史状态。runtime锁内捕获、锁外观测；JSON构造在Source共享锁外。accepted且closed明确保留，诊断不调用会改变原锁存的valid，不将旧receipt当当前有效租约。此次不是完整租约流失联/到期健康检测。

692项Python回归通过（新增30项实际生产单测），全28包构建通过，20项实际UI gtest通过。证据 `regression-22.xml`、`build-full-22.log`、`ui-tests-summary-22.json`；wrapper数量不算测试数。

隔离DDS179实际安装态验证 `lease-dds-22/result.json`：完整TrackerNode与真实CarlaRuntime._on_lease回调fixture分别接收7项，4项拒绝（错误上下文、重复序号、未来、过期）；每项完成历史inactive/severity1，实际GID及来源身份匹配，accepted且closed不授权。runtime fixture没有CARLA/完整runtime初始化、工作完成计数保持0，无控制消费者；不能外推完整生产runtime负向联机通过。非有限时间只由纯门/单测覆盖，不伪造整数ROS时间携带NaN。

生产真实会话 `log/startup-20261026-164743/` 正常租约短测：103.702秒观察、60.136秒原有效运动，runtime/tracker各663次接收、0拒绝；177份实际安装插件记录含租约证据，拒绝码历史显示0份，故实际UI拒绝历史仍待验证。2076源内连续帧、104资源样本无读错，源/安装/探针指纹不变，11源最终身份核验通过，正常取消与路径清理完成。证据 `lease-live-22/lease-audit.json`（13项检查通过）、通用/资源/逐帧审计。offscreen文本不替代现场视觉验收。

通用审计器旧CPU字段硬编码UNKNOWN_NOT_SAMPLED与现有原始资源事实冲突，已修正为按原始采样组是否存在报告；逐路径覆盖、读错、计数变化仍以resource-audit.json为准。旧审计器及两份旧报告以before-cpu文件保存，没有改原始日志或将采样覆盖判成性能通过。

两次会话均正常stop退出0、状态释放、launcher130；CARLA仍Signal11，P01未修复。用户明确回复引擎仓库404/无权限；已记录 `p01-access-check-21.json`，源码修复需用户完成官方Epic/GitHub关联与邀请授权后再核验。不下载/安装/重建/替换vendor；其他ET7工作继续。

当前ET7仍不可验收：资源生产检测与最终数值门、GPU热标志解释、LP历史停顿、完整逐码/输入/恢复/身份/原生组合、现场UI及P01仍开放。后续入口 `checkpoint-22.json`；没有正在运行的仿真，源码已解冻。


## GPU热标志只读核验与采样证据补强（检查点23）

独立终审确认检查点22租约实现未发现新增阻断，但真实生产没有拒绝、UI拒绝历史0份；calibration-20早于租约修改，不能作为当前最终版本长稳。书面摘要 `lease-final-review-22.json`。

针对第三轮标定热标志，只读查询驱动、温度/性能/计数接口及对应时段内核日志，没有启动仿真或修改硬件。原nvidia-smi查询CSV列顺序与请求一致，未发现列交换。事后硬件热计数0us、软件热计数51387126us；原标定未采累计基线，不能归属到该会话，也不能用事后0抵消原Active。当前硬件温限100°C、软件98°C、显存温度N/A；这些非同期读数不足以解释此前72°C样本，仍OPEN。内核过滤查询无匹配条目，不等于日志覆盖完整或事件不存在。原始查询 `thermal-readonly-23.json`、`thermal-query-schema-23.json`，官方语义见 https://docs.nvidia.com/deploy/nvidia-smi/ 。

新只读标定探针 `sample-resources-23.py`＋`gpu-observation-23.py` 增加GPU UUID/driver、两类热计数、实际查询起止单调时间和原始有表头CSV。按字段名核验列集/重复/宽度，不再仅靠位置zip；不可用计数保留未知，缺样/设备或驱动改变/计数回退不拼接成正常连续delta。旧探针、旧报告和原始标定数据不改写。`audit-gpu-23.py`独立报告覆盖、Active、计数增加/回退，不产出性能验收PASS。

8项解析/反例测试通过；8秒无仿真只读探针采8份，无读取错误，GPU身份稳定、无本段计数增加。此为idle工具验证，不是生产资源检测或负载长稳通过。详细统计 `thermal-diagnostic-summary-23.json`、`resource-idle-probe-23/gpu-audit.json`。无生产源码修改，因此未重复构建28包。

资源生产检测架构草案已写入 `resource-production-design-23.json`：由既有runtime诊断源拥有隔离采样，保持业务/心跳不被IO阻塞；先报告真实硬件标志/计数与不可评估，新增资源数值门继续待确认。草案尚未实施，线程/子进程退出、进程归属、资源状态与原健康合并及失败边界需审查后再落地。当前无仿真，完整ET7剩余范围不变。


## 资源热异常生产诊断接入（检查点24）

资源检测已从外部验收探针推进到实际runtime DiagnosticSource。新增source-owned采样线程，业务回调和诊断心跳不等传感器IO；读取主机CPU/RAM、CPU频率/热计数/coretemp和GPU身份/显存/温度/时钟/热标志及累计计数。数据明确为全主机，不能归因于CARLA或某模块；没有用旧S8进程名匹配充当可信进程归属。无新ROS节点、消息字段、常驻外部服务或系统依赖，原任务/算法/控制许可/安全锁不变。

增加RESOURCE三类码：GPU_THERMAL_ACTIVE活动条件；THERMAL_COUNTER_INCREASE已完成历史；OBSERVATION_UNAVAILABLE表示必要观测缺失、比较区间或数据完整性未知。CPU/RAM/GPU数值、温度/增长超限门尚未批准，因此本次只关闭热证据与不可评估的有限接入，不关闭全部资源超限D04。1秒采样、整批起始年龄3秒仍为候选观测预算，不能悄然转成最终验收门。

关键边界：事件evidence逐项JSON编码；GPU缺失/未知不得清除此前Active；缺计数/设备或driver变化打断delta，回退报未知；初次无baseline不得绿。源始终保留业务工作计数，资源采样不冒充工作/输出。资源历史溢出与评估/提交失败保持证据不完整；新增持久resource_observation_losses，后续成功不能消除此前丢失，同时保留已知原工作FAULT。3秒按started_ns判断整批最大年龄，慢采样完成也不变新鲜。

停止信号贯穿读取和提交；查询创建/取消同锁，仅操作自己持有的Popen子进程，不按名称/进程组清理。close取消并回收自有短GPU查询，禁止关闭后新启动或提交；线程/查询未及时结束会stderr显式RESOURCE_SHUTDOWN_INCOMPLETE。sysfs阻塞不能声称有硬实时上界；关闭超时如实失败，不改根入口回收顺序。独立审查判断这些受管内部线程/短查询在原资源观测授权内；未引入需另行确认的生命周期所有者。

候选与恢复：`resource-proposal-24/proposed.patch`、`manifest.json`、`final-review.json`；应用前hash核验，生产备份 `resource-observation-24-before/`。独立review发现并修正事件格式、FAULT覆盖、整批年龄、停机后查询和提交失败后历史丢失五类反例。初始恢复测试以1秒模拟工作误触发原0.5秒工作预算，修正测试工作节奏，未放宽生产门；初版失败及修改前文件保留。正式新增26项资源测试，总718项Python通过，20项实际UI gtest及全28包构建通过。候选实际主机+假发布器试跑另证12份快照、工作计数0、两线程与查询均正常回收，不代替DDS联机。

真实会话 `log/startup-20261026-174311/`：就绪后102.627秒观察，60.162秒原生有效运动，原取消与路径清理完成，task仍CANCELED。实际runtime202份快照、102份不同资源样本seq6～107连续；采样跨度峰0.098803秒、起始间隔峰1.001260秒，提交损失0、原工作持续推进。实际安装offscreen插件176份摘要，标明“最近主机资源采样评估”和年龄，原始路径/stdout保留源日志不堆叠在界面。11源实际身份/GID匹配，2070帧连续，原tick P95 24.087ms/峰44.021ms，完成间隔峰90.422ms。103份外部资源采样覆盖完整、GPU计数不增且无Active；这不是资源性能门通过。证据 `resource-live-24/production-resource-audit.json`、通用/逐帧/资源/GPU审计。

**启动负向不能被就绪后窗口覆盖**：原authority journal显示sample2跨度3.246913秒，其中GPU查询前3.172168秒、GPU查询约0.074744秒；所有采到该慢样本的快照均UNKNOWN，正确没有因完成时间更新而绿。sample3未被最新快照捕获，不能宣称全启动1Hz完整。首次baseline缺失、启动流超时最终恢复；就绪后3份UNKNOWN来自已有连续恢复窗口，随后199份OK。启动慢采样具体CPU/内存/sysfs读取或调度原因未唯一定位，后续可补分段证据，不能用本轮测量阈值放宽掩盖。详见 `startup-resource-evidence.json`、`startup-resource-summary.json`。真实GPU热Active/计数增加未出现，相应负向目前为隔离测试层，不冒称真实硬件注入通过。

正常stop退出0、状态释放、launcher130、未记录RESOURCE_SHUTDOWN_INCOMPLETE；源码/安装/探针指纹不变，冻结解除。CARLA仍Signal11，P01未修复。审计首次误用逐帧脚本--run参数被参数解析拒绝，已按其已有--observations/--output重跑，记录 `frame-audit-invocation-correction.json`，未改原始输入。ET7完整逐码/输入/恢复/身份/原生组合、最终数值门和最终版本长稳、历史LP停顿/热标志、现场UI及P01仍开放。下一入口 `checkpoint-24.json`。


## 当前版本单次空障碍到点与标定证据复核（检查点25）

会话 `log/startup-20261026-175808/` 的原150米任务 `s8-1-1793008720209-3` 自行SUCCEEDED；没有取消服务调用，也没有修改算法、控制或原验收阈值。3274帧重算末位置误差0.165763476米、航向误差0.005997439弧度、末速度约8.15e-8米/秒、连续停稳尾段1.100000017秒；原交叉误差峰0.019972814米，全部9项原到点判据通过。三类路径最大3002/300/819点，实际有效运动152.495秒。

独立复核确认场景无障碍、3283份动态对象观测为空；车辆在trajectory_stop且控制仍被接受时先停稳，约1秒后才终态撤权。末帧tracker reason=canceled不等于任务取消。归因限定为“原生规划→既有已披露tracker执行及到点反馈→原Action成功”的整链路，不推广为脱离tracker的原生控制器能力。成功后恢复初始位姿未进入任务归档。

11源身份核验、逐帧窗口、166份资源采样审计通过有限覆盖检查；4项诊断历史均起于ready前且最终inactive（runtime资源baseline/stream、tracker真值未就绪），没有用后续成功删除启动负向。原始记录和审计 `native-goal-25/`；主结论 `native-goal-audit.json`，独立审查 `native-goal-review-25.json`。正常入口stop0、状态释放、指纹不变；CARLA仍Signal11。

`threshold-evidence-25.json` 只整理已有标定事实，独立按source/module/phase/token重算6926个调用、13组，min/P95/max一致、重复冲突0。这是采到的每phase最近完成子集；whole-task时长不能当单cycle预算，旧LP约0.979秒仍保留。未批准或应用新的数值门。

本次仅一个空障碍到点场景，不关闭三次重复、完整T7-01或完整ET7；其余模块/负向恢复/身份/原生组合、最终数值门和最终版本长稳、历史LP与GPU热事件、现场UI/P01继续OPEN。生产源码未改，复用检查点24已通过的718Python/20UI/28包验证，没有无意义重跑。


## 当前版本单次固定障碍原生停车因果验证（检查点26）

公开静态编辑接口仅允许EDITABLE，因此在启动前放置边长2米cube于初始方向前方60米，再启动原150米任务；没有任务中绕过状态门编辑。会话 `log/startup-20261026-181432/`，任务 `s8-1-1793009707494-4`，1175帧、49.746秒有效运动，原12项障碍归档判据通过：最小边界净距7.701176米，OBSTACLE_STOPPED原帧保持2.950000秒，交叉误差峰0.024924509米，无碰撞、记录丢弃或写错。停止观测完成后才公开取消以按原S8语义归档CANCELED；取消不造成此次首次停车。

本次没有沿用旧S8的阶段目标假阳性。独立读取原rosbag与glog：sim66.784250231秒原PLANNING_STAGE已plan_status=1/plan_speed=0/goal_reached=false，obs_index1103、obs_distance14.45米；sim72.284250313秒原轨迹首次降速，72.334250314秒tracker投影目标速度下降，72.534250317秒原帧出现制动且控制accepted；74.184250342秒实际速度首次低于0.05门，74.234250342秒CONTROL_STAGE才出现error4。这一后续error4不能误写为最早减速前触发。

目标始终仍在停车位置前方约102.5米，estop/taskcommand均0，无stage_arrived、tracker fault或提前撤权。对停止窗口149份tracker记录，按原odom_stamp/trajectory_stamp及真实轨迹独立投影重算目标速度，误差0、缺配对0、同stamp冲突0；没有新增请求输出关联契约。支持“原生障碍规划→速度轨迹→已披露tracker执行→物理停车”的单次有限因果链。原几何净距和碰撞统计保留原producer归属，没有声称独立重建全部几何。

LP/4的32项真实完成历史均inactive，请求结果COMPUTE_FAILED保持，模块健康与受控停车分开；实际安装offscreen插件66份文本包含LP/4且灯为success，详情visible=false，不能替代用户现场视觉验收。另5项启动诊断均在ready前产生且最终inactive。2058源内帧连续，101份外部资源采样、CPU/GPU观测检查通过有限覆盖，热计数无增加且无Active；不是资源性能门或长稳通过。

原障碍已通过公开delete确认清理，正常root stop0、状态释放、launcher130，源/安装/探针hash不变；CARLA仍Signal11。证据 `native-obstacle-26/physical-trajectory-audit.json`、通用/逐帧/资源/GPU审计及独立因果review。GPU审计首次误传--run被参数解析拒绝，已按原--samples/--output重跑；错误及修正记录保留，未改原数据。探针在异步upsert已成功但等待超时时未必删除对象的失败路径未被覆盖，本次已确认删除且root正常回收，不能外推所有失败清理通过。

此处关闭单次固定障碍场景，未关闭三次重复、移动障碍、完整ET7、最终阈值/长稳、现场UI/P01。随后检查点27以同冻结版本补两次空障碍与两次固定障碍，运行状态见 `checkpoint-27.json`；不得提前宣称重复通过。


## 空障碍重复发现既有到点边界失败（检查点27）

计划同会话补两次空到点与两次固定障碍；实际 `native-repeat-27` 在第二个任务原FAILED后停止后续案例，最终为FAILED_OR_PARTIAL。会话 `log/startup-20261026-182223/` 第一任务 `s8-1-1793010177330-3` 原SUCCEEDED，3273帧、位置误差0.165777051米，原9项判据及独立到点审计通过；第二任务 `s8-1-1793010343837-7` 原FAILED，3208帧，后两次障碍未执行。连同25，空到点重复结果为2成功/1失败，不是三次连续通过。

首次tracker fault在sim345.937160646秒、seq3208。原bag精确匹配其消费的trajectory stamp345.887160646：161点全零速、task/estop=0；阶段目标(234.350904764,-228.848395841)，对应真实odom位置(234.200434054,-228.844882712)。独立重算阶段距离0.150511716米，超既有ARRIVAL_DISTANCE_M=0.15约0.512毫米；沿目标方向-0.150457502米，满足原along<-0.08且distance<1的越界停车门，航向误差0.002949371弧度。先原tracker锁存 `destination_overshoot_outside_arrival_tolerance`，后SceneManager原分支标FAILED、撤权并取消Action；探针requests仅set_initial_pose/set_goal/start_task，没有cancel服务。

阶段目标与用户请求目标本次相距0.030007263米。最终请求目标误差0.180518686米虽小于归档0.3米门，terminal_semantics仍明确FAIL；不得把两个目标/两个既有门混为一个，或把tracker门放宽至0.3来制造通过。原始数据支持触发机制，但未唯一解释为何停车位置较上次相差约15毫米；没有诊断直接控制入口，不代表已通过A/B排除诊断线程时序影响。改变容差、控制/规划行为、目标映射或安全门需要独立方案授权，当前未修改。原生能力失败按已确认ET7范围独立留证，不豁免平台缺陷，也不据此关闭T7-01。

主审计 `native-repeat-27/failure-audit.json`，独立复核 `independent-failure-review.json`。原任务归档完整、无碰撞/写错/丢弃、rosbag0；终态失败即失败。失败源保留TRACKER/SOURCE_FAULT与SCENE/BACKEND_FAULT_ACTIVE及依赖连带；本次停止前未采到对应安装UI文本，不能声称真实失败UI通过。启动stale_on_arrival与两个任务交接瞬态依赖未就绪分别留历史，不归为本次终点首因。

每任务原归档路径按自己的TaskContext sim时间窗核对，三类路径均有新stamp，非空旧样本0，排除跨任务保留路径充当重复证据。329份资源采样、6625源内帧连续，tick峰39.737ms、完成间隔峰86.724ms，CPU/GPU覆盖检查通过且无新热Active/计数增加；这些不等于性能门或长稳通过。正常stop0、状态释放、launcher130，源/安装/探针指纹未变，CARLA仍Signal11。

检查点27已结束；随后28单独补两个固定障碍重复，不改27失败结论。原到点失效、最终数值门/长稳、逐模块完整诊断恢复/身份组合、现场UI/P01继续开放。


## 固定障碍三次物理因果复核及UI覆盖边界（检查点28）

27的空到点失败保留不变；28只独立补两次静态障碍场景。会话 `log/startup-20261026-183451/`，任务 `s8-1-1793010925785-4` 与 `s8-1-1793010986585-11` 原12项判据均通过，分别1175/1093帧、49.548/48.850秒有效运动，最小边界净距7.666123/7.736120米，各60个连续低速且accepted停车帧、原停稳2.950000秒；之后才公开取消归档。两次障碍均公开删除确认，初始位姿恢复，正常root stop0/状态释放/launcher130，CARLA仍Signal11。源/安装/探针指纹不变。

独立原bag核验：第一任务原PLANNING制动sim67.572999850（plan_status1、plan_speed0、goal_reached=false、障碍14.45米），轨迹降速73.072999932→accepted制动73.372999936→实际低速74.472999953→tracker零速75.072999962；第二任务对应124.473000698→129.973000780→130.273000784→131.323000800→131.773000806。CONTROL_STAGE error4分别75.022999961/131.723000806，为停稳附近后续证据。两个目标距离均>102米，task/estop0，没有stage_arrived/原tracker fault。各149份精确ns配对重算原轨迹投影目标速度一致，无缺配对或odom同stamp冲突。

重复审计未用前任务缓存补证：LP事件限于本task首次context至取消前实际观测的单调时间窗，各31项新事件；UI只匹配这些新event_id。原归档三类路径均有本任务时间窗的新stamp、非空旧样本0。停车段要求记录索引连续、每帧低速accepted与原50ms仿真步长连续，不以首末两帧差冒充停稳。

**审计修正和缺证据保留**：第一版按sim_time<=上界选“取消前”样本，误包含两个显式取消后、复用同一sim stamp的canceled回调；其原wall_monotonic分别比取消前观测晚约6.45/6.84ms。改为原单调时间上界，未按reason过滤canceled；旧失败报告保存在 `physical-trajectory-audit.before-monotonic-window.json`，修正原因在 `audit-window-correction.json`。

第一case有6份安装UI文本包含本任务新LP4且success；第二case为0份，仍NOT_OBSERVED_NO_PASS。原因是 `scene_panel_probe.cpp` 原固定90秒退出，最后UI时间522071.718988早于第二任务新制动/停车；旧任务LP4文字不得计入本次。第二审计保持 `PARTIAL_PHYSICAL_CHECKS_PASS_UI_NOT_OBSERVED`，物理因果通过不补UI能力。后续需延长/按任务安排测试探针观察窗口并复验消费者，不得改写本轮UI已覆盖。

118份资源采样、2402源内帧连续，已审计CPU/GPU覆盖和无本段热Active/计数增长；不是资源数值门或最终长稳通过。原启动5项负向最终inactive，无需删除。与26合计支持同一名义150米直线/60米前方2米cube配置下三次固定障碍停车物理因果有限通过；不能外推移动障碍、任意地图或空到点三次通过。原空到点仍2成功/1失败，27差异根因/后续业务修复授权、全模块/身份/资源门/最终长稳/现场UI/P01继续开放。原生业务或阈值无修改。最新入口 `checkpoint-28.json`。


## 2026-10-27 停机已知问题边界与真实UI补证（检查点29）

用户明确要求CARLA退出崩溃若不影响仿真运行即不修复，避免引擎源码成本。既有25～28四次顺序停止/连续启动经独立复核，本轮再执行同冻结版本两次正常入口会话 `log/startup-20261027-101412/`、`log/startup-20261027-101737/`。各自公开放置、删除同名测试障碍并恢复初始位姿；原12项停车归档判据通过，真实有效运动49.849/49.261秒，净距7.759291/7.738992米，各149个精确时间配对轨迹投影误差0。这里只补运行、归档、重启与消费者证据，不另宣称已独立重解原PlanningResult因果链。

每次重新启动90秒安装插件探针，分别捕获6份包含本任务新LP/4事件的正常灯文本；11源实际身份/GID匹配。两会话均epoch1但session不同，仅证明实际新会话绑定，不外推旧活发布者DDS重放拒绝。2081/2046源内连续帧、102/101资源样本覆盖检查通过，本段无GPU热标志Active或计数增加；不是最终数值门或长稳通过。offscreen文本仍不替代现场视觉验收。

两次ROS与记录器先退出、再停止CARLA；stop0、launcher130、会话状态释放，随后出现Signal11，宿主复核无遗留仿真进程。停机前CARLA日志因缓冲为0字节，不能用空日志单独证明没有运行故障；肯定证据来自真实任务、完整归档、连续运行观测、顺序退出和下一轮成功运行。P01记为 `KNOWN_SHUTDOWN_ONLY_NONBLOCKING_WITHIN_VERIFIED_SCOPE`、仍未修复，不等待引擎源码权限、不修改CARLA。运行中崩溃、丢档、残留、无法重启不豁免。

首次通用审计沿用旧默认搜索目录，未找到实际observer而给出0项源事件，导致UI子审计失败。旧报告保留，`audit-correction.json`标为输入定位错误；新审计显式输入原observer路径且核验session，重新输出v2，原始数据与判据未改。独立review另发现停机前读日志异常可能跳过stop、物理审计未校验generic会话/任务，均在两轮结束后修正；运行版本副本保存 `verify-restart.before-cleanup-guard.py`、`audit-obstacle.before-binding-check.py`，不能用后来脚本指纹冒充运行版本。

本轮证据根 `runs/extra-task-7/20261027/acceptance-29/`，汇总 `lifecycle-ui-summary.json`，独立审查 `independent-review.json`、`audit-script-independent-review.json`。无生产源码变更时不重复旧718Python/20UI/28包测试。原空到点失败、完整诊断/身份矩阵、最终参数/长稳、现场验收仍未完成。随后检查点30单独开始move_base只读分段耗时补齐，不能把29冻结证据作为30最终版本验收。


## 2026-10-27 move_base真实控制周期分段观测（检查点30）

针对CONTROL_CYCLE与父任务仍为budget0的事实，先补只读分段观测；没有把原PlanningResult 500ms依赖等待直接当整周期预算，也没有修改原MB/9 DEGRADED、原调用/锁/等待/控制/返回语义。新增固定存储13段计时，区分前处理、各次planning锁等待、PlanningResult等待、结果消费、decider锁/输入/调用与输出；提前返回保留已执行段。阶段仍为0预算，父任务UNKNOWN边界保持；本次不是工作阻塞检测完成。

整调用仍由原work_duration_ns计时，完成缓存键保持CONTROL_CYCLE。新增cycle_stage_ns与observed_total保存本次真实分段。为保留该缓存键在结束前恢复phase，通用last_stage_duration_ns现在仅为完成尾段，不能当整周期；此边界在源证据scope与代码明确。分段包含诊断phase调用、日志和部分解锁开销，WAIT_PLANNING_RESULT不是纯wait_for耗时；分段总和不包含前置Work构造和尾部序列化，不能当纯算法性能或零观测开销。

纯C++固定计时边界检查通过，move_base按既有colcon重建成功；新增注册CTest 1/1通过（内部12个检查）。保留5条原有类型的编译告警。首次构建指定ws/build与ws/install但从根目录运行，内部日志落根log；最终从ws正确入口重建，日志为ws/log，独立摘要与两次构建输出均保留。未新增依赖或消息ABI，仅本包需要重建，不无意义重跑未受影响718项Python；最终ET7全工作区与回归门仍需在最终版本执行。

真实会话 `log/startup-20261027-102728/`：100.243秒就绪后观察，49.394秒原有效运动；原12项障碍归档与149项真实轨迹投影核对通过。本次采到117个不同CONTROL_CYCLE，13段和/时间包含关系/同token一致性零错误，174份实际安装插件文本含新数据。采样整调用P95 45.034ms/峰55.155ms，主要为PlanningResult等待段P95 43.554ms/峰52.942ms；同日改动前两轮采样整调用P95 51.464/44.103ms。只作上下文比较，不是严格A/B或无开销证明，不从样本直接定最终门。

2069源内连续帧、101资源样本覆盖检查通过；启动4项原负向最终inactive，原LP4请求失败历史保留，未把受控停车写为模块损坏。正常stop0、launcher130、状态释放，运行源码/安装/探针指纹不变，CARLA退出Signal11按29决定保留。原native到点失败与旧LP0.979s/GPU热标志仍未解决，完整诊断/身份组合、最终参数、最终版本长稳和现场验收继续OPEN。

源码修改前恢复点在 `runs/extra-task-7/20261027/cycle-observation-30/before/`，控制面备份在 `before-docs/`。独立review为 `review-30.json`、`final-review-30.json`；实际源审计 `stage-live/cycle-stage-audit.json`。审计器经review补齐key/value长度、曾出现后缓存消失与无缓存时loss检查，7个故意变异的独立副本夹具通过；这只验证审计器，不冒充生产故障注入。


## 2026-10-27 覆盖核对、预算提交与确认（检查点31/33）

独立核对 `coverage-review-31.json` 逐列11逻辑源/8宿主、真实分支、证据层与待办；未要求133项全部物理危险注入，也未扩大业务算法或接口能力。I01授权及I05重开旧待办已据实际证据校正；28第二case的UI缺失保留，由29新会话补证。

最终预算全文先经独立review提交，用户随后明确回复“按建议采用，继续实施和验收（推荐）”。批准时全文/hash/原文见 `runs/extra-task-7/20261027/budget-approval-33/`，契约已登记。门槛不再待确认，实施与验收仍待完成。资源窗口、源进度、父任务阶段和真实服务等待需按全文接入，不能用心跳刷新工作进度，也不能把1.5秒套给合法10秒服务等待。

旧LP0.979秒与GPU一次热Active保持真实、未归因，不声称修复；最终冻结配置的正式长稳须如实判定，复现或持续影响不能豁免。空到点失败不同：实际原链失败仍FAIL，诊断时序贡献尚未排除，仍须有界证据/处置，不提前归为纯原生问题。

## 2026-10-27 真实几何与身份事务矩阵（检查点32）

正常自有空场会话 `log/startup-20261027-104928/`，公开预览/应用接口将l_48左数量1→2再恢复1，右1/宽1.5/速度1.5不变，三轮往返；A bundle bb4ef84e…与B 9c9619d…的map/world均不同。离线不可变构建亦证明A→B→A返回原bundle。保存仅本轮测试空场景，公开load/reset，各新epoch/launch；同图noop及两次缺失文件load前校验不换身份。无效重发只证明独立操作编号和前校验重试，不冒充失败后的完整恢复。

9个检查点（初始、6次切换、load、reset）各11源身份/GID/进程绑定、实际安装UI当前启动编号/epoch匹配且每源≥2条新样本；不能用历史任意子串补证。晚订阅Marker首动作DELETEALL，B几何变、A相同。单clock/applied发布者仅各稳态检查点快照，未据此证明整个切换期间连续唯一tick；旧原发布者存活回放和B图行驶未测。

原A地图/world、原资产字节恢复；源/安装/运行探针指纹不变，正常stop0、launcher130、状态释放，宿主无仿真进程残留。CARLA退出Signal11按29停机范围处置。证据 `identity-matrix-32/audit.json` 与独立 `final-review-32.json` 均有限通过。audit首次漏local_planner标签别名抛KeyError，保留旧脚本/原因，仅修映射，原始记录不改。

独立审查另指出探针timeout可能绕过恢复、早期PASS不含清理门。本次实际没有timeout，独立终审已另核对全部清理和指纹；随后给未来脚本补合作停止/恢复机会和PASS末端检查。实际运行脚本另存*.actual-run，修改记录 `post-run-guard-correction.json`，新脚本只静态检查，未冒充本次执行版本。

## 2026-10-27 当前租约判定诊断（检查点33，有限核验）

补齐runtime/tracker当前控制周期的原租约判定；接收拒绝仍单独历史。原valid()调用次数、短路、0.5秒门、锁闭、控制输出、消息和任务接口不变。runtime在原锁中捕获scalars，tracker仅已接受上下文后缓存诊断所需期望；不另调用valid/fresh。仅当前请求控制且原门无效记LEASE_CURRENT/UNAVAILABLE DEGRADED，不推断锁闭唯一根因，不把模块判损坏；空闲无需授权不报此故障，缺上下文UNKNOWN，原FAULT不覆盖。

独立审查发现初始-inf哨兵入证据会误报UNKNOWN，修为仅原未接收状态的stamp/wall显式not_received，其他非有限输入仍保留原UNKNOWN路径；同context已知无效后观测缺失不生成伪恢复，确认无需授权或原门有效才关闭活动问题，诊断仍走原恢复窗，不能解后端锁。scope仅控制周期判定，独立motion启动检查原valid调用未改且未声称新观测覆盖。

修改前恢复点 `lease-current-33/before/`；737项完整适配器回归通过，新增19项覆盖原runtime tick短路/实际门输出、tracker上下文与原回调、过期锁闭、新task恢复、未知/idle/未接收/异常隔离。独立49项租约测试复跑通过。均明确fake I/O，不冒充DDS/CARLA负向。首次环境PYTHONPATH命令、测试类名和误放断言的失败log均保留并说明；实际联机结果后续单独登记。


33真实补证：冻结源会话 `log/startup-20261027-110850/` 就绪后100.489秒观察，原静态障碍任务50.248秒有效运动、1178帧、原12项归档通过，149个精确轨迹/odom配对重算误差0、净距7.535132米、连续低速accepted停稳2.950秒。6份安装UI包含本task新LP4事件且非红。物理审计为 `PHYSICAL_TRAJECTORY_CHECKS_PASS_PENDING_PLANNING_CAUSAL_REVIEW`，本次未重新独立解原PlanningResult最早制动因果，不夸大为全T7-01关闭。

runtime/tracker各198个真实DDS快照，身份十字段、GID、严格序号/时间、原判断和上下文均核对；runtime有效117份、空闲81份，tracker有效116份、空闲82份，恢复窗口初段UNKNOWN保留。各175份实际UI文本经当前身份、task、捕获新鲜度交叉核验，各1份初始空task/不请求控制且早于DDS observer的UI单列排除，不计正向。独立审查发现实际UI另采到1份tracker活动UNAVAILABLE，显示DEGRADED文本、lamp unknown、visible=false；这是先请求控制尚未收到首租约的原分支，不是人为过期或可见窗口人工验收。两个原UNAVAILABLE事件在DDS observer首次采到时已inactive，不能把接收历史当活动检测。

审计加强过程保留初版脚本/报告和失败结果：补全source身份/GID/序号/时间及UI任务；UI时间为字符串需明确转int；仅上述2份先于DDS窗口的初始idle排除，运行窗口内未知task仍失败。解释见 `audit-corrections.json`；不得泛化排除规则掩盖真实错配。正常stop0、launcher130、会话释放、宿主无残留，源/安装/探针指纹不变；CARLA退出Signal11继续按29范围保留。资源采样完整性不等于已批准资源门已实施或长稳通过。

33终审 `final-review-33.json` 有限通过；完整ET7仍OPEN。101份资源采样观测完整、38项原源事件最终inactive；没有用最终inactive抹除过程拒绝/缺输入。当前无运行会话，下一入口 `lease-current-33/checkpoint-33.json`：实施已批准工作阶段/资源门，再做剩余诊断与身份负向、空到点失败有界处置、最终冻结构建/回归/长稳和现场验收。


## 2026-10-27 批准资源压力门实施与有限验收（检查点34）

按33明确批准实施CPU最近30秒时间加权平均≥85/95%、RAM与GPU显存连续5秒≥85/95%两档诊断压力。沿采样起点的真实间隔加权并裁剪窗口，不用30/5条样本替代时长；GPU按UUID+driver归属。采样gap>1.5秒、字段缺失、评估时年龄>3秒、时间/序号异常打断窗口，固定512区间容量溢出UNKNOWN；压力问题保留，未重建窗口不能把旧严重压力重新认定为当前FAULT。独立有效的新RAM/显存5秒严重压力可被确定，即使CPU窗口尚在预热；窗口未完整仍明确记录。旧GPU压力来源消失后保持UNKNOWN，直至原身份恢复或按新源重新观测，不让旧driver压力无限伪装当前FAULT。

Source接入resource FAULT，同时仅保留原工作/后端FAULT优先；资源自身FAULT遇历史丢失/快照版本竞争须UNKNOWN，活动问题仍保留。不存在第二资源线程/状态所有者、业务控制改变或硬件施压。新增RESOURCE/CPU_PRESSURE、RAM_PRESSURE、GPU_MEMORY_PRESSURE三个码，85/95各独立scope；原137项累计源码映射不是137项完整验收。UI登记三个新码及上一轮漏列的LEASE_CURRENT/UNAVAILABLE，保留未知码护栏；资源摘要只在源确实提供批准版本与窗口时显示已实施，不靠UI文案替旧源补能力。

恢复点 `resource-budget-34/before/`；完整adapter766通过，独立资源55项通过；受影响UI包构建成功，注册CTest5/5通过，新生产Panel对象渲染夹具内部9项（3压力FAULT/历史、租约共存、未知码、UNKNOWN保留压力）通过。夹具使用合成身份/消息，调用真实Panel渲染，不宣称DDS严重压力或硬件过载。首次新渲染夹具错误使用error枚举，实际既有红灯是fault，故失败；只修2处测试预期，旧cpp/log及修正说明保留。另旧热计数测试“没有活动项”因新增CPU预热不可评估项而失败，改为精确核对coverage项，原delta/单位/完成历史断言保留。没有为通过改变生产灯/原热计数规则。

正常冻结会话 `log/startup-20261027-113312/`：就绪后100.692秒，原任务49.397秒有效活动、1173帧、原12项归档通过，149组精确轨迹/odom重算、净距7.796634米和连续accepted低速停稳2.950秒；7份实际UI包含本task新LP4事件且非红。物理审计仍限定为原归档/轨迹检查，未重新独立审查PlanningResult首制动因果，不据此关闭全T7-01。

200份runtime源快照，101份资源采样连续；59份窗口预热、141份完整。71个在observer原始数据完整覆盖下的CPU窗口重算一致，平均范围14.124899%～18.732363%；窗口不足不插值补证。实际安装UI匹配当前launch/epoch，58份显示窗口未完整，118份完整（114份success，其余保留恢复过程）。本轮正常压力输入没有越界，负向数值边界属于隔离生产评估器/Panel对象夹具。

负向事实保留：除CPU预热coverage，还存在RESOURCE/OBSERVATION_UNAVAILABLE的stream事件7329930171923→7335014438667ns，约5.084秒，在DDS observer开始前已恢复。observer从sample5起，不能从已恢复历史推断唯一根因或宣称启动全程无停更；100秒观察窗口内101采样无缺口。正常stop0、launcher130、状态释放，宿主无残留；CARLA退出Signal11仍按29有限非阻断决定保留。源/安装/探针指纹不变；根早期source-fingerprints保存渲染夹具修正前hash，实际run冻结与final-source-fingerprints为修正后版本，不能混用。

证据为 `resource-live/resource-window-audit.json`、`resource-live/active/physical-trajectory-audit.json`、`review.json`；独立终审另附。资源门实现与本轮有限验证不等于完整D04/H03、硬件压力实测或最终30分钟验收。下一步move_base父/子工作阶段预算、LP/decider输入契约、剩余负向/身份组合、空到点失败有界处置，再冻结最终版本构建/回归/长稳与现场验收。

34独立终审 `final-review-34.json` 有限通过：200源序号19～218、101资源序号5～105连续；RAM9.94～10.21%、显存25.34～25.66%。59份预热全UNKNOWN；完整窗口后先4份UNKNOWN再137份OK，首次完整至OK约2.0075秒。UI58份预热无绿，完整118份中114success与源快照一致。审计器经独立review补有限数/窗口coverage一致及预热不得绿的显式检查，原版保留；原始数据无修改。最新下一入口 `resource-budget-34/checkpoint-34.json`，整体ET7仍未通过。


## 2026-10-27 检查点35：批准工作预算实施；真实联机失败保留

已按用户批准将move_base父任务分阶段接入：TF/服务发现2.5秒、响应10.5秒、合法循环0.5秒、本地/收尾2秒；控制子周期采用从进入开始不可重置的1.5秒整调用预算，13段仅记录耗时。原2秒/10秒/500毫秒业务等待、重试次数、锁顺序与控制/到点逻辑保持。C++旧Source/Work入口符号保留。新增MB/TF_UNAVAILABLE按调用隔离；实际TF成功才声明输入恢复，调用结束只表示该依赖不再需要，不伪称恢复。

3包构建通过；Source测试48.03秒通过，UI5/5通过；move_base实际10秒等待/70轮推进测试通过。真实MoveBase方法+隔离ROS TF/DDS连续三次原2秒缺失、真实静态TF恢复及2秒稳定窗通过；route/free/curve/unstop四方法×缺服务/无响应/空结果共12case通过（原2秒与10秒返回保持，8次实际请求、无额外重试）。这些是方法级隔离证据，不是完整action/CARLA负向覆盖。完整move_base CTest另有copyright/cpplint/uncrustify失败，包含既有与新增文件；未隐藏或声称全包全绿。初次TF fixture缺消息头的编译失败与修正日志均保留。

**正常入口真实回归未通过。** `log/startup-20261027-120732/` task `s8-1-1793074084204-4` 实际有效运动约7.100秒后原租约门闭锁；180秒障碍等待超时，正常取消归档complete、丢记录0、rosbag return0，但原验收algorithm_obstacle_stop失败。runtime连续帧289→290间隔0.557651秒、原tick体0.532768秒，随后runtime/tracker原wall 0.5秒门关闭，后续继续收租约不能自行解锁。这不是CARLA退出崩溃，也不能用正常停住或源码预算测试通过豁免。

同时捕获LP原调用0.636623/1.326460/0.970983秒超预算；末次约0.967736秒位于原输入日志区段；MB一次PlanningResult等待约1.329672秒（整调用约1.330232秒）原500毫秒等待超时。各项根因尚未唯一确定，不能声称由新预算代码造成或与诊断无关。启动资源源记录一次GPU热Active（DDS observer首次看到时已恢复）；后续182份独立资源样本无热Active/CPU热计数增加，不撤销源内历史。

361份真实MB快照及172份源身份/序号/年龄匹配的安装UI显示已核对；357个采样完成周期最大约19.922毫秒仅是采样子集，不能覆盖上述历史1.330秒调用。新增阶段/整调用预算显示与原任务失败分别记录；`work-budget-audit.json`结论FAILED_OR_PARTIAL。源/安装/探针运行中未变化。正常stop0、launcher130、状态释放；CARLA Signal11仍只出现在正常stop之后，未修CARLA。

实现、旧API、独立review、最终差异/指纹、方法级原始测试、失败原始任务与审计见 `runs/extra-task-7/20261027/work-budgets-35/`。下一步优先区分runtime tick体阻塞、LP日志/调度与诊断开销；保持原控制安全门与已批准预算，补足定位后再做真实回归。完整ET7仍OPEN，未启动最终30分钟验收。

检查点35独立终审补记：clock已被scene/tracker用于frame290对应租约，而runtime上一truth仍为frame289，故主要停顿约束在clock发布至truth诊断完成之间；首次闭锁发生在receive还是valid入口尚未逐调用证明。以 `work-budgets-35/final-review-35.json` 为失败终审；不能归因为world.tick本身或纯算法耗时。检查点36只读细分定位已开始，备份见 `tick-stall-36/before/`。


## 2026-10-27 检查点36：真值发布慢帧定位，原联机仍失败

仅新增每调用有界（最多24段）wall/thread CPU计时，细分runtime真值actor读取、odom/location/TF发布、左右轮角读取、chassis发布和原truth诊断；其他tick工作用before/after truth聚合。最后runtime_tick诊断及末尾warning不在这些分段内，原tick总耗时和原warning计时保持。100毫秒仅依据已批准tick门选择慢帧保留详情，不新增健康/控制门。慢帧详情使用原128帧窗口，普通帧仅当前完成样本带计时，不新增状态所有者或后台进程。

独立review去除新增计时节点后，_tick/_publish_truth业务AST与改前相等；相关61项、最终全适配器778项（3.07秒）通过，适配器构建与安装导入通过。覆盖观察器初始化/中途异常、容量/倒退、左右轮原RuntimeError回退和原odom/TF发布异常向上传播。helper10000次×13段普通调用均值约11.62微秒（含fixture循环），不是最坏界或实时保证。

真实会话`startup-20261027-122052`再次未达原障碍停车条件；task `s8-1-1793074887579-4` 180秒后正常取消，原归档complete、dropped0，原验收FAILED。359份runtime快照覆盖3715连续帧，捕获frame14326 tick443.886091毫秒，其中`TRUTH_LEFT_WHEEL_RPC`417.867155毫秒、线程CPU88.764微秒；帧完成间隔490.663151毫秒。随后runtime原租约状态closed，不能说该项已修复，也不能用tracker未同样闭锁推断继续具备控制权。

证据将此次主要等待定位在原左轮角getter调用内部（包含调用封装、阻塞和调度），不是运行线程持续CPU计算；尚不能唯一归因为服务端GC、渲染、网络或客户端调度。检查官方0.9.16源码确认该API是同步请求，未修改CARLA源码/发行包；官方Python入口未采用WITHOUT_GIL包装，不把临时加Python线程假定为已有效解决。get_control是控制回读，不等同实际轮角；LP真实使用chassis.real_angle，不允许以0、控制指令或旧轮角代替真实输入来通过验收。只读上游链接及边界见`upstream-rpc-review.json`。

本轮源快照证据最大56277字节，runtime_tick观测方法最大约0.664毫秒，publish最大约4.452毫秒。182资源样本未见CPU热计数增加或GPU热Active。没有源/安装/探针运行中变化。stop0、launcher130、状态释放，CARLA Signal11仍仅正常停机后出现；退出问题保持未修。完整ET7仍OPEN。

所有恢复点、测试/AST review、版本指纹、真实失败和分段审计在`runs/extra-task-7/20261027/tick-stall-36/`。下一步先以有界只读线程CPU/等待状态采样区分服务端忙与阻塞，再决定最小修复；不改变0.5秒租约安全门、已批准预算或算法输入，不盲目重编CARLA。其余LP/decider输入契约、负向/恢复/身份剩余矩阵、到点失败归因、最终冻结30分钟及现场确认仍待完成。

检查点36独立终审：`final-review-36.json`/`reviewer-live-extract-36.json`确认3715帧与359快照身份/序号/新鲜度无审计错误；runtime首次所见闭锁时原lease wall年龄为591.427毫秒，不能拿490.663毫秒帧间隔代替租约年龄，tracker本轮仍有效。证据字节数56277仅为evidence_values UTF8之和，不是完整DDS/线上大小。18个自有实例清理无残留。保留原物理FAILED结论，允许继续有界只读主机观测。


## 2026-10-27 检查点37：线程等待采样基线；停顿未证明修复

未改生产源码，沿用36版本。首次探针未识别实际python模块命令，后续手动附着发生在会话结束之后，分别保留失败；先修探针匹配及正常停机所有权校验，增加launcher PID/start_ticks/boot/session核验，再运行独立v2。停机归属边界8项主审/7项独立夹具通过，未对外部会话发送停止信号。

v2正常会话`startup-20261027-123958`就绪观察101.087秒；task `s8-1-1793076029875-4`真实有效活动49.849秒，原12项障碍检查通过、净距7.649234米、停稳2.950秒、无碰撞/丢档。CANCELED为障碍等待正常取消归档，不是到点成功；本轮未重做独立PlanningResult首制动因果重构。198份runtime快照覆盖2032连续帧，198个完成细分样本，未见超过100毫秒tick。

/proc探针按本会话boot/PID/start_ticks绑定runtime主线程、CARLA主线程、RHI和render四目标；90.000075秒内每目标9000个原始样本。实际间隔最大10.430毫秒，扫描最大2.762毫秒，写入/flush最大6.441毫秒；探针耗CPU8.576秒，约单核9.529%，不可称零开销。sched_schedstats=0及wchan0保留不可评估边界；线程状态是瞬时样本，非连续阻塞时间。未捕获慢调用，因此仅建立采样基线，不能用正常CARLA主线程高CPU断言历史过载、GC或RPC根因。

独立终审补核原审计器未自动检查的CARLA根归属、目标唯一/元数据、采样范围和计数单调性，当前数据零错误；未来复用不得仅依赖审计器状态宣称这些项已自动覆盖。源码/安装/探针运行指纹不变，stop0、launcher130、状态释放且相同进程实例已退出。Signal11仅正常stop后，按既有决定不修CARLA。35/36失败与左轮角getter417.867毫秒等待仍未解决，不能被本次成功覆盖。

证据及原失败位于`runs/extra-task-7/20261027/rpc-waits-37/`，终审`review-final.json`，控制面恢复点`before-docs/`。继续LP/decider必要输入合同及其余独立验收工作；最终冻结长稳仍需如实评估停顿/安全影响，不再无目的重复短正向仿真。


## 2026-10-27 检查点38：LP实际输入契约有限观测

按已有生产者/消费者约定，PlanningInput与DeciderOutput的空header.frame_id保持既有隐式map；显式map合法，其他声明frame按两路独立条件报告LP/INPUT_FRAME_MISMATCH（DEGRADED），不变换或拒绝输入。ROS nanosec字段≥1e9报告LP/INPUT_STAMP_INVALID；不新增秒数范围、四元数归一化、单位量级或业务速度门。真实frame/单位约定、源stamp、实际callback入口单调时刻、receiver ROS clock及其是否激活、ROS年龄写入原完成证据缓存。相等/未来stamp只测量，不发明请求配对、消息序号或借用原500毫秒调用/等待门。

消息年龄明确标为UNASSESSED_NO_APPROVED_MESSAGE_AGE_BUDGET。年龄只在激活的ROS仿真时钟下计算，inactive/system clock标UNASSESSED；clock值/激活标志分开读取不是原子快照。记录时间和常规单位说明不等于证明完整新鲜度/单位正确；完整H02仍未关闭。目标姿态不新增归一化门。核对本机geometry_msgs/Quaternion.msg默认w=1，四份原始bag的DeciderOutput目标姿态均为(0,0,0,1)，撤回先前分析中的“默认全零”假设。

四次旧真实会话120732/122052/123518/123958的9365份两路输入离线核对：frame全部为空，25次同路相邻相等stamp、零回退。bag仿真接收stamp减源stamp介于约-50.000001至+50.000001毫秒；这是记录器时钟差，不能当LP实际到达延迟或墙钟处理积压。首次解析误包含大量PlanningResult路径，耗时后只对已核验的自有解析PID发SIGINT，保留脚本/工具结果；修正版SQL只选择两路输入，不改原bag。

只改LP只读诊断与UI两码，原业务调用/锁/return/输入输出保持。原固定PLANNING_INPUT与CONTROL_COMPUTE缓存键不变；正常完整规划22对、控制19对、提前返回14对证据，在原32对上限内；超长恶意frame仍受原8192字节/丢失UNKNOWN限制，不承诺任意payload无损。捕获/证据构造均在原Source观察异常隔离内，无新服务、线程、依赖所有者或业务消息。

受影响local_path_planner/carla_sim_rviz_panel两包构建通过，原LP编译告警保留；诊断输入与原轨迹测试2/2通过（12.12秒），UI注册5/5通过，实际Panel渲染16项（含LP行降级、并发故障及恢复历史）通过。首次测试键写成不存在的completed_evidence_losses；编译中修正后因object完成时间晚于源mtime而保留旧产物，两次失败log保留。核对host/sandbox源SHA一致，再触发重编后通过。UI首轮fixture错误排除了既有DEGRADED→unknown灯态，改为检验unknown+详细DEGRADED+准确代码、并发FAULT与历史恢复；未改生产灯态或放宽原判据。

隔离DDS域实际安装LP节点13步：隐式map与默认target、两路frame/stamp同时故障、不同路有效输入不能清除另一故障、逐路恢复、2秒稳定窗、未来/相等stamp、原取消空路径、原NaN/Inf及独立恢复全部通过；v2逐次输入对象字段及两份CDR解码结果保持、原空路径不发布PlanningResult、4类故障历史保留、完成证据丢失0。实际源PID核对，正常退出0且进程已不存在；当前仿真注册目录为空。合成消息/时钟仅为隔离边界测试，不冒充CARLA的真实输入年龄、非空路径处理、完整决策或物理负向。

恢复点before/、before-docs/；最终改动与指纹incremental-final.patch、final-source-fingerprints.json；测试纠正verification-corrections.json；原始两次安装节点health.jsonl/result.json及review-source.json、review-final-correction.json、review-final-v2.json均在input-contract-38。生产LP可执行文件与13步实际测试时hash一致。35/36停顿和失败未修复；下一步decider实际必要输入/依赖观测与剩余边界矩阵，再合并非空路径和冻结版本验收，不能把本轮测试通过写成ET7验收。


38终审纠正与补验：首次probe的13步中，both_input_streams_invalid及original_cancel_empty_path两次序列化byte相等标志为false，但probe漏将其纳入总判据；首份review-final.json亦错误同时保留两条error并给PASS。两份整体PASS/全字节不变断言已由review-final-correction.json撤回，原文件不覆盖，其他可独立核实的诊断/恢复事实保留。未证明v1字节差异的唯一原因，不把它改写成已通过。

在生产hash完全不变下，v2重新执行13步，逐次保存对象前后全字段、完整CDR前后bytes、差异offset及两份反序列化结果；对象和两份解码payload与原对象一致才允许通过，原wire byte相等另列。v2两处差异局限于DeciderOutput header字符串之后、Pose首double之前的对齐padding（odom变化21/24/25/26/27，空frame变化17/18/19）；全字段及解码结果严格一致，不能把不稳定padding字节当业务输入变更。v2原始数据及v2-wire-difference-audit.json完整留存；该结论仅证明v2，不倒推旧v1。正常退出0、源PID223272，LP生产binary与原13步一致；最终有限结论以review-final-v2.json为准。


## 2026-10-27 检查点39：嵌入decider输入与真实非空路径验证

在原move_base→SceneDeciderProcess调用边界增加只读必要输入观测：按原handler优先级区分绕障局部路径、路口/普通全局路径、窄道/月台静态距离分支。检查选中路径候选数据的有限xy/速度/分辨率和原缺路径前置条件；不声称本次实际访问了每个点、不新增索引求解器或物理可行性判断。局部路径声明frame与当前机器人frame对照，空frame沿既有隐式约定；RoutePath.header原same_mode哨兵不冒充坐标系。三个新码DECIDER/NON_FINITE_INPUT、INPUT_UNAVAILABLE、INPUT_FRAME_MISMATCH为DEGRADED观测，不拒绝/改写输入、不更改原输出。合法负距离哨兵和未使用分支数据不套任意数值门。

元数据在原PlanningResult互斥锁下从实际消费对象只读捕获；static_obs_distance_/currentcurve_保持原位置单次原子读取，通过局部值同时传给原setter和诊断，避免二次读取把另一时刻值当实际输入。setter顺序、业务锁/返回/算法和原0.5秒调用预算保持；增加的O(N)路径检查计入原decider工作计时与锁范围，不能承诺零开销或无限路径实时界。正常证据23对低于原32对/8192字节容量，缓存键SCENE_DECIDER不变。

独立审查两项必要纠正已完成并保留initial.hpp/CHANGES_REQUESTED：原静态距离恰0.35时落入route fallback，诊断改为忠实合并原四比较而不修原算法；metadata未捕获不得清旧frame故障或报健康。缺观测时当前decider诊断提前结束UNKNOWN；若metadata复制异常触发外层Work.observe，MB CONTROL_CYCLE也提前UNKNOWN。这些完成时刻仅表示观测中止，不是此后业务调用真实完成/耗时，不能声称外层cycle仍完整覆盖该异常。原业务照常继续，异常路径不作成功证据；正常captured路径计时完整。

两包构建通过，既有MB编译告警保留。实际SceneDeciderProcess 24个安全方法case，每例与未加观测的真实方法输出比较相同；覆盖原缺路/空路/索引哨兵、相关路径非有限数但原应急分支不变、未使用数据、优先级、窄道/月台0.35及相邻值、frame错误/缺观测不得恢复，以及同BYPASS输入修复后的2秒/至少4快照恢复。危险索引越界未送进原算法执行。CTest1/1通过14.19秒；原完整stdout被后续CTest覆盖，保留执行摘要、已捕获末6行与PASS24片段及测试源码/二进制hash，不冒充完整stdout归档。MB原周期/工作预算2/2、UI注册5/5通过；实际Panel25项包含以move_base为宿主、decider为逻辑行的三个码降级/并发FAULT/历史恢复9项。测试层不冒充完整Action/CARLA负向。

正常会话`startup-20261027-132301`就绪后105.004秒，原task `s8-1-1793078614543-4`有效活动49.498秒；原12项障碍归档门通过、净距7.750968米、实际连续停稳3.000秒、无非忽略碰撞/丢档、rosbag return0。CANCELED为正常障碍等待取消归档，不是到点成功；本轮未重做完整PlanningResult首制动独立因果重构。207份LP+207份decider源快照，实际采样完成117规划/116控制/116决策；规划全部原PLANNING_RESULT_PUBLISHED，控制109成功/7原失败，决策106 GENERAL_ROUTE/10 BYPASS均RETURNED。原LP4停车历史32项保留，不能描述为无负向事件。

实际回调/消费ROS年龄0～0.05秒，仅为采样测量，仍标UNASSESSED_NO_APPROVED_MESSAGE_AGE_BUDGET；不据此创设年龄阈值或请求配对。175份LP、174份decider安装UI与本次身份/源序号/年龄及“当前健康”对应。缓存不变性、字段/年龄算术、原证据丢失计数均无错误。采样工作最大LP规划44.449毫秒/控制4.214毫秒/decider1.773毫秒，不代表所有调用最大值。2157连续runtime帧最大原tick37.365毫秒/最大完成gap84.265毫秒，无>100毫秒tick；106份独立资源数据保留。本轮无/proc高频线程采样。

启动/新task首次未收租约和truth-stale等恢复历史保留；runtime/tracker首次租约不可用记录sequence=-1、started/enabled/closed均false，不能归为此前35/36运行停顿闭锁。正常stop0、launcher130、17个最后观测自有进程实例无残留、会话状态目录空；CARLA Signal11仍只在stop后，按用户决定保留未修。源/安装/探针运行中hash不变。35/36真实失败继续未解决，不能由本次短成功覆盖。

恢复点before/、before-docs/；最终diff/指纹、review-source/v2/final、review-live-final、reviewer-live-raw-check、cleanup-host-check及input-live两审计均在decider-input-39。完整ET7未关闭；下一步统一剩余门并补必要真实负向/恢复/身份、输入年龄策略、空到点有界归因和最终冻结全回归/30分钟≥600秒活动/现场确认。


## 2026-10-27 检查点41：完整状态复核与记录器两项完整性修复

ET7整体仍OPEN、未可完整验收。以当前工作树和独立审查重核检查点40：输入年龄/真值比较补充预算已批准，LP/decider年龄诊断尚未落地；recorder-negative-40的48项通过之后还有两条独立反例失败，不能沿用前者声明记录器完成。本轮在未修改原反例的当前源码上重现两条失败，原日志及原产物保留。

修复一：TaskArchive writer从queue.get得到Empty后，必须在与enqueue/finalize相同的admission lock下重新核验closed且队列为空，才可退出。之前Empty与closed检查之间可入队，导致已接受的记录遗漏而完整性仍为true。当前仍由一个writer排空，关闭后禁止新入队；不改变任务、控制或安全逻辑。修复二：统一rosbag_complete供Node诊断、metrics和manifest使用；启用但未启动、未结束、非零退出或强制终止均不完整。强制终止即使return0也沿原Node规则判失败。正常证据完整与驾驶验收失败分别保留，不以归档完整制造驾驶成功。

验证：baseline-host.xml原2/2失败；repaired.xml为原失败链及新增6种bag结果边界共19/19通过；regression.xml适配器完整790/790通过。carla_sim_adapter按既有colcon入口重建通过；不加源码PYTHONPATH覆盖的安装态原两反例2/2通过，实际加载文件解析回当前源码、SHA256一致。独立review核对增量锁顺序、原反例未改和原始档案：真实rosbag拒绝输出目录时manifest=false；Empty竞态3条事件完整；死writer旧档不完整且新档可用；10秒阻塞后仍不完整。强制终止状态边界为方法夹具，未冒充实际强制终止rosbag实测；本轮没有CARLA运行验收。

本轮证据/修改前副本位于`runs/extra-task-7/20261027/recorder-repair-41/`：`before/`、`before-docs/`、`incremental.patch`、`review-and-results.json`、四份测试XML、build.log及`installed-and-process-state.json`。宿主精确可执行名进程检查无仿真进程；当前无测试等待句柄。初次沙箱ROS读取被拒绝的日志保留，随后通过正常权限执行，不归因于ROS损坏。

完整待办与下一入口见`checkpoint-41.json`，延续原30项要求与12项交付门，不缩减成功范围：先落实40年龄预算及实际输入/Panel边界；补真实控制/truth诊断接线、8宿主11行身份负向/恢复、原保留GID与人工失败重试、转换期间连续控制归属；补道路/动态全场故障与显式恢复、自车到点后运动继续、反向车道只交换一次及动态停车完整因果。27到点失败和35/36停顿仍未解决，须有界归因/明确处置。最终冻结全构建/回归、30分钟且至少600秒活动、完整资源门和现场确认尚未完成；旧短正向不替代。


## 2026-10-27 检查点42：批准输入年龄门、跨流UNKNOWN及真值容差

已按检查点40批准实施：LP实际PlanningInput/DeciderOutput回调与decider实际消费PlanningResult，使用同次捕获的receiver ROS时间及header整数比较。年龄严格>250000000ns报INPUT_STALE；严格<-100000000ns报INPUT_FUTURE_STAMP，等于阈值不触发，均severity1、仅观测。header秒为int32，比较receiver与stamp±预算避免差值溢出；显示秒数不是判定依据。无活动模拟clock、clock≤0、非法nanosec或缺metadata时不可评估。

LP两路与decider的不可评估分别由既有Source持久条件HEALTH/INPUT_OBSERVATION_UNAVAILABLE持有；其他流成功完成不能清除。Source只对该命名空间与码置UNKNOWN，已有severity2故障仍优先FAULT。未知输入不清已知输入异常，可记录新无效项；实际同流有效输入才清条件，原2秒/至少4快照恢复不变。原Work.complete业务结果及输出检查保持，因此输出实际恢复不被年龄UNKNOWN阻挡。decider缺metadata不再提前结束Work，而是保留真实完成时刻和输出计数。

共享header辅助逻辑无业务状态；没有新增线程、服务、业务接口或状态所有者。新增内部Work::observation_failed方法转既有Source broken锁存，不分配异常消息、不提前完成工作；观察构造失败无法被另一流刷绿，须重启恢复。旧类字段/入口符号保持，新LP/MB需要更新后的诊断库。正常完成证据LP规划24/控制21/提前返回16、decider正常25/缺metadata7对，低于既有32对；任意超长frame仍可能触发8192字节丢失UNKNOWN，不宣称任意载荷无损。

真值四元数模平方abs1e-6/rel1e-9与底盘速度换算abs/rel1e-6已按40固定；仅显式写出原Python默认rel1e-9并更新候选文案，原数值行为不变。实际packet容差相邻可表示浮点数、异常/恢复与原对象不变已核验，不扩称物理姿态合理性或真实底盘完整能力。

验证：5包构建通过，原LP/MB编译告警保留；Source注册1项含26内部case，LP注册2项含4case，MB注册3项（实际decider36安全方法case均与未观测原输出相同，另周期/工作预算），UI注册5项含实际Panel45渲染case通过。真值/计时原47项通过后补数值边界为48项通过。注册原始stdout/XML复制到test-raw，避免后续CTest覆盖。未将既有全包lint失败改写为全绿。

安装态真实LP节点、隔离DDS/合成clock的25步预声明全部通过。独立重算58份连续源快照、实际输入stream/header、input序号1～25、完成序号2～26、输出0；±1ns判断零错。两次跨流UNKNOWN各有5快照约2.002秒，下一对应流输入约2.224秒后到；5次恢复均4UNKNOWN后1OK、约2.002秒且中间无新消费。历史与完成缓存丢失0。25步发布对象字段及CDR解码payload不变，3步wire字节在17～19对齐padding不同；不声称wire bytes全相等，也不把发布对象比较充作完整接收内存审计。业务保持由只读diff、原空路径返回和真实decider输出比较分别支持。

首轮在23步后因本机无rclpy.parameter_client而FAILED，原脚本/产物保留；v2仅改用实际SetParameters服务，生产二进制/阈值/25步判据不变，正常退出0。源码和安装指纹、定向diff、原始测试、v1/v2、预声明计划、逐步审计及独立终审均在`runs/extra-task-7/20261027/input-age-42/`；`before/`与`before-docs/`保留修改前文件。契约副本单独放在已忽略的`runs/restore/20261027-et7-input-age-42-before-contract/`。

限定结论：已批准输入年龄诊断的实现与所述测试通过，不等于ET7完整验收。隔离安装LP测试为原空路径，decider为方法级，Panel为真实对象合成渲染；正常非空路径/真实输送年龄须并入最终冻结集成，不重复启动短正向CARLA。模拟clock暂停时ROS年龄不证明墙钟新鲜，header时间不证明内部每个测量年龄；clock值与激活标志分开读取，不虚称原子快照。下一步真实runtime控制接收/truth发布→DiagnosticSource负向与恢复接线，再推进身份/道路/动态组合、27及35/36失败有界处置、最终全构建/回归/30分钟长稳与现场确认；完整剩余矩阵见checkpoint-42.json。


## 2026-10-27 检查点43：实际runtime诊断接线验证，按用户要求暂停

本轮只新增test_runtime_diagnostic_wiring.py，三个相关生产文件SHA256与42后基线一致。14项源环境与14项安装环境检查均通过，独立审查有限通过。六类控制拒绝实际执行CarlaRuntime._on_control→原ControlGate.receive→DiagnosticSource.control_received，验证原拒绝原因/身份、旧合法输出保留、原0.5秒超时、新输入恢复及输入/输出与无诊断基线一致。新鲜有效命令仍不能越过显式control_allowed/fault门，原安全字段保持。

五类真值异常从合成CARLA读取/原Time输入进入实际_publish_truth，原四种消息构造与真实truth_sample接线被执行；NaN/Inf保留，观察前后和禁用诊断基线的消息字段一致。原publisher异常继续传播，未伪造完成；诊断编码失败不阻断原发布。恢复按受控时钟下真实Source状态机经历4份UNKNOWN再OK，原异常进入历史。

范围严格为方法夹具：runtime健康OK为明示的测试基准，不证明真实tick健康；安全门为原字段与ControlGate输出，不是物理制动；没有CARLA或DDS故障实测。逐例JSON、测试XML、生产指纹、预声明及独立审查见`runs/extra-task-7/20261027/runtime-wiring-43/`，下一入口checkpoint-43.json。此前27到点失败、35/36停顿和其余完整ET7缺口不因本轮通过而关闭。

用户随后明确要求“推进到下一步就先停止”。本轮下一步43已完成，工作暂停在44真实进程退出测试启动前。44仅保存预声明方案`runs/extra-task-7/20261027/process-exit-44/plan.json`，尚未编写/运行测试脚本；恢复后先实施并审查该方案。联合8宿主退出与整套正常重启只证明其声明测试层，不替代各模块独立失效系统反应或动态停车因果。当前会话注册目录为空，本轮未启动仿真；完整ET7仍OPEN、未验收。


## 2026-10-29 检查点45：A工作区续推（进行中）

用户授权继续推进到可验收。最新历史入口为43，44仅预声明；本轮核验、运行阻塞、具体候选及保留边界见[续推记录](../../runs/extra-task-7/20261029/readiness-45/README.md)。本轮资料库位置已确认，宿主GPU可用；活动地图跨worktree引用需要先解决。未把环境目录存在或历史通过当本次验收。

45阶段进展：已落实获批地图相对引用（含保存/加载/校验/道路编辑/显示/场景记录与四个launch默认入口），旧绝对引用按原义兼容，未转换历史包。恢复点、11文件明文差异和本次源码指纹见readiness-45；六地图资产原字节保持。28包、810适配器、14个CTest目标通过，当前安装态/tmp加载及真实runtime启动通过。旧GID隔离限定验证及独立复核通过；44联合8宿主退出与全新session同epoch1重启主审通过，独立终审有限通过（review-process-exit-44.json）。852源文件运行中指纹不变，两次正常stop0/launcher130且状态释放；Signal11均只在正常stop之后。observer01收尾closed-file错误保持失败，采信observer02/03无错误数据。完整ET7仍OPEN，后续继续真实消费者身份负向/恢复、动态/道路与非空年龄组合、原失败处置及最终冻结长稳。


## 2026-10-29 检查点46：实际Panel身份负向与恢复（准备中）

45与44限定结论已独立复核通过；继续完整目标，未请求暂停。下一批范围、注入保护、分层限制及保留条件见[46](../../runs/extra-task-7/20261029/panel-identity-46/README.md)。当前仅预声明，未运行或计入通过。

2026-10-29检查点46完成代表性真实Panel采集和主审，完整结果及独立审查入口：[46报告](../../runs/extra-task-7/20261029/panel-identity-46/README.md)。部分失败live-01保留，采信live-02；无仿真运行，完整ET7继续OPEN。

2026-10-29检查点47准备真实失败回滚→旧apply请求拒绝→明确重试→原图恢复，连续观测所有权；[预声明及证据入口](../../runs/extra-task-7/20261029/rollback-retry-47/README.md)。当前未运行。

47联机已执行四项事务、原图恢复及连续所有权组合核验，主审有限PASS；退出43实例与源码冻结已核。报告和原始证据见上述47入口，非完整ET7验收。

2026-10-29检查点48准备2车2人全场安全故障、锁存和明确重启恢复，[预声明及证据入口](../../runs/extra-task-7/20261029/dynamic-safety-48/README.md)。未运行；不将普通reset当作原故障锁恢复。

48首轮真实2车2人故障停稳后遇0.553秒runtime停顿，持续证明失败，已正常退出；错误归档root另确认。49修复记录器当前工作区绑定，[范围/证据](../../runs/extra-task-7/20261029/recorder-binding-49/README.md)。不放宽48判据，完整ET7仍未可验收。

49安装配置/真实记录器manifest三层场景有限通过，真实motion验证待下一批。50准备在原BEFORE_TRUTH聚合中附有界调用明细定位48当前真实停顿，[范围与证据](../../runs/extra-task-7/20261029/before-truth-detail-50/README.md)，不改变原业务调用或门限。

2026-10-29：[51 motion after_tick四段定位](../../runs/extra-task-7/20261029/motion-after-detail-51/README.md)。50重现持续停稳失败，0.544秒耗于MOTION_AFTER_TICK；49四份真实motion源码/spec绑定已核通过。ET7仍未验收，51仅进一步定位。

2026-10-29：[52 actor读取定位](../../runs/extra-task-7/20261029/actor-read-detail-52/README.md)。51定位有效但物理失败；耗时在状态构建，非该帧publish/诊断。ET7持续OPEN。

2026-10-29：[53 bounding_box读取定位](../../runs/extra-task-7/20261029/bounding-box-detail-53/README.md)。52第二轮物理探针收集成功但仍有0.412秒停顿，不能消除先前失败。下一步验证上游同步bounding_box候选，不改业务。

2026-10-29：[54显式恢复](../../runs/extra-task-7/20261029/explicit-recovery-54/README.md)。53两轮无慢帧、故障探针收集通过待raw审核；时序旧失败仍OPEN，本批独立验证正常重启和公共LoadScene后新motion，不改变生产源码。

2026-10-29：[55 scene退出异常只读现场](../../runs/extra-task-7/20261029/scene-exit-observation-55/README.md)。54恢复业务链有限通过；受控退出转换异常尚未处置，增加现场摘要并保留原异常和清理。

2026-10-29：[56原生到点后独立运动](../../runs/extra-task-7/20261029/arrival-motion-56/README.md)。保留原任务终态和metrics，10m只验证独立生命周期，不替代150m代表任务，旧时序与受控退出异常仍OPEN。

2026-10-29检查点56收尾并按用户要求停止：原生10m到点SUCCEEDED后，自车停稳禁控、两车两人连续5秒保持原身份运动；任务451帧和四motion档案经独立原始审计有限通过。原S8混合场景aggregate=false完整保留，不能称通用自动验收通过。847源码冻结不变；858观测帧未出现>100ms，不关闭48–52时序失败。正常stop/状态释放/进程退出已核，但tracker在SIGINT后转换异常exit1仍OPEN。54显式恢复已有限通过，55/56受控退出问题继续保留。完整ET7仍OPEN_NOT_ACCEPTED，下一次从[56阶段记录](../../runs/extra-task-7/20261029/arrival-motion-56/checkpoint-56.json)续接；尚需平台未决问题、道路综合/非空输入、完整矩阵、最终冻结30分钟且≥600秒活动及现场验收。本轮未进入下一综合/长稳阶段。

2026-10-29：用户恢复推进，[57受控退出异常归因](../../runs/extra-task-7/20261029/shutdown-cause-57/README.md)进行中；56有限通过与开放失败保持，未开始最终长稳。

2026-10-29检查点57：获批scene/tracker延后信号清理修复完成；891原全回归、34终轮定向、6安装态转换及真实恢复/18子进程退出经独立审计有限通过。当前552帧有一帧300.903ms，其中左轮RPC279.019ms，原100ms门FAIL；不称全场或ET7通过。原失败保留，下一步58有界RPC归因，当前无仿真。 [最新状态与续接](../../runs/extra-task-7/20261029/shutdown-cause-57/checkpoint-57.json)；原始数据按本批报告保留，Git不携带全部流。

2026-10-29：[58同步RPC只读采样](../../runs/extra-task-7/20261029/rpc-capture-58/README.md)预声明；不改生产或放宽57时序FAIL，尚未运行。

2026-10-29：[59非空输入年龄原始证据审计](../../runs/extra-task-7/20261029/nonempty-age-audit-59/README.md)启动；只读56已留存真实任务，不改写原S8失败或57时序失败。

2026-10-29检查点58：有限恢复与线程基线审计完成；608诊断帧中546帧联合覆盖，未重现慢帧。采样单核11.58%、syscall权限不足，57时序FAIL继续OPEN，不重复刷同短跑。[结果/续接](../../runs/extra-task-7/20261029/rpc-capture-58/checkpoint-58.json)。

2026-10-29检查点59：原56真实非空输入135条已观测完成的年龄门复算通过，但9个早期payload在bag缺失；首包晚1.550000023秒，原complete/exit0不等于启动覆盖完整。保留FAIL_OR_GAP，未改原证据。[结果/下一步60](../../runs/extra-task-7/20261029/nonempty-age-audit-59/checkpoint-59.json)。

2026-10-29：[60录包准备协议提案](../../runs/extra-task-7/20261029/recorder-readiness-60/README.md)已形成；新增内部握手/任务启动顺序/10秒预算待确认，未改生产。59缺口及57时序FAIL保持。

2026-10-29用户最新要求“这一阶段做完就先暂停”：58只读线程基线与59原始输入/录包覆盖审计完成并已独立复核，收尾后暂停。849生产源及原56输入校验保持；57时序FAIL、59录包起始1.55秒/9已观测消息缺口仍OPEN。60只有具体提案，未获实施确认、未改生产；未启动新道路用例或最终长稳。恢复后先读59 checkpoint与60提案，不重复同恢复短跑，也不将本阶段结束写成ET7验收通过。

## 2026-10-30 检查点61：按实际影响续推验收

用户恢复目标“确认ET7状态，继续推进ET7直到验收”，前述暂停已结束。按新AGENTS规则停止重复RPC短跑，已向用户提交原100ms硬门的具体取舍及60录包准备协议确认；尚未擅自改门或实现未批准接口。当前分层复验246项Python/13个CTest目标通过，包含实际控制拒绝/租约门、记录器错误、TF及服务依赖负向恢复和实际Panel对象渲染。当前源码/安装加载核对、结果与边界见[61报告](../../runs/extra-task-7/20261030/acceptance-61/README.md)。本次未修改生产源码，未启动CARLA，完整ET7仍OPEN；下一步优先修复录包启动完整性，再推进道路组合与最终冻结验收。


2026-10-31：用户继续推进到验收，记录器受控退出顺序修复与最终证据合并见[62批次](../../runs/extra-task-7/20261031/acceptance-62/README.md)。历史失败保留，完整ET7未关闭。

2026-10-31用户最新边界：当前正在运行soak-01完成后结束本轮，仅审核证据、正常停机和记录收尾；已准备道路/动态停车组合不运行，完整ET7仍未验收。见[62批次](../../runs/extra-task-7/20261031/acceptance-62/README.md)。

2026-10-31检查点62：按用户“当前测试完成就结束”收尾，ET7仍未验收。28包构建、928适配器、17功能CTest通过；当前1800秒长稳/601秒有效活动与档案核验完成，但帧完成间隔P95=80.426ms超过原75ms门，保留FAIL，不重测/改门。全部自有ROS进程已退出；未运行新道路/动态停车组合。 [结果与证据](../../runs/extra-task-7/20261031/acceptance-62/README.md)。


## 2026-11-02 检查点63：按实际影响续推完整验收

用户批准复核验收线并继续ET7直到验收。75ms完成间隔P95改性能观察项，原62测量与FAIL保留；原安全门/算法不改。AGENTS补充数值门的需求依据、实际后果及硬门/目标/观察分级。当前证据、独立审查、联机组合与剩余工作统一从[63报告](../../runs/extra-task-7/20261102/acceptance-63/README.md)进入，不以文档修订宣称阶段通过。
