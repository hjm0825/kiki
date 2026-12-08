# ET7验收续推63（2026-11-02）

所属planning_sim，分支fearture，基线96f17bb加既有未提交差异。用户授权：按实际影响原则确定验收线，补足AGENTS规则并继续ET7直到验收。此前62停止边界已解除；本机资料库同次接手已确认不变。

## 当前收尾导航（最终固定窗审核后）

当前完整180.002919秒安装态动态停车、phase、原aggregate、motion/ACK/租约均有限通过；全28包构建和1004项适配器回归通过。旧dynamic02真实运动中断仍保留，writer机制仅增加计时，原因未解决。`soak-final-01/`（会话`log/startup-20261102-113643/`，相对工程根）已完成1800.001230秒固定窗、36000连续帧、601.451885秒有效活动；资源/档案/健康/租约/拥有者退出各独立审计通过。30项要求/12交付门在声明有限范围VERIFIED；阶段为`ACCEPTED_WITH_KNOWN_LIMITATION`：用户已明确接受旧writer中断的已知可用性限制，ET7验收完成；原因及复发概率未知，不称根因修复。此处覆盖后文阶段记录当时的“待验/下一次”状态，旧记录与冻结预声明原文不改。

| 内容 | 权威入口与边界 |
| --- | --- |
| 当前需求、版本与真正未决项 | [最终矩阵](final-acceptance-matrix.json)、[本次导航与交付前审查](final-delivery-preclose-review.json)；ET7带已知限制验收通过 |
| 12模块声明、18项新增接线与身份/控制边界 | [诊断review](diagnostic-final-review.json)、[综合证据join](integration-evidence-review.json)、[矩阵review历史快照](final-matrix-review.json)；GP/LP静态与有限执行边界不扩大 |
| 当前动态180秒与旧失败处置 | [180秒处置](writer180-disposition.json)、[录制/ACK/租约独立终审](writer180-analysis/independent-final-review.json)、[物理与phase审查](analysis/writer180-physical-review.json)、[旧中断原始归因](motion-recording-analysis/independent-heartbeat-review.json) |
| 道路、到点与反向字段 | [road02](analysis/road02-independent-review.json)、[10m/150m endpoint](endpoint-analysis/independent-final-review.json)、[reverse字段](analysis/reverse01-independent-review.json)；各自有限适用，不等于任意道路/反向物理任务全通过 |
| 新版本恢复与构建身份 | [修复检查点](repair-checkpoint.json)保留修前状态/精确before、[全构建日志](final-build.log)、[全构建后860源码/254安装核对](final-host-preflight.json)；未提交改动不能假定由Git clone携带 |
| 已完成的最终固定窗 | [冻结预声明](soak-final-plan/README.md)、[固定窗](soak-final-01/fixed-window-audit.json)、[档案](soak-final-01/archive-activity-audit.json)、[原始资产审查](analysis/soak-final-raw-review.json)、[健康/租约/退出终审](soak-final-analysis/independent-final-review.json)；独立片段报告的PENDING占位由本次最终join闭合，原报告不改 |

本批轻量报告/脚本/必要小样本随工程保留；原任务bag、motion帧及大观测流仍在各自会话`log/`和批次输出，Git可见索引不是原始数据副本。`log/`及`runs/**/*.jsonl`受忽略；本轮未提交、未迁移、未删除。`before/`与`repair-before/`只按精确差异恢复；保留至验收/回退/争议结束，2026-11-30复查，日期不自动触发删除。旧writer未决失败的原件继续保留。

## 已确认口径

75ms缺少对应核心功能/安全影响的充分依据，按本次用户确认改为性能观察项，不单独否决ET7；不替换为另一个任意数字。62原始FAIL报告及数值保持，另作当前口径评估。任务失败、控制安全、数据完整性、恢复异常和持续实质使用影响仍阻断对应要求；原控制门/算法/接口不因此改变，其余批准门保留。

## 计划与证据边界

先复用62冻结版本、长稳原始审计及已有诊断分层测试，汇合30项要求/12交付门；只补真实缺口。道路/动态公开服务组合在运行前审查并冻结，运行只控制本工程独占A会话，恢复原图/清理本次对象/正常停机。不得用探针补原生算法或改写失败。正式阶段按AGENTS第6节独立review；现场视觉需用户实际确认。

本目录路径相对本目录，源码/外部会话定位相对工程根。治理及状态文件修改前副本见before/与before-manifest.json，保留既有用户改动；恢复须审查后定点应用。轻量报告/脚本/摘要随工程保留；新大型原始流沿log/和本批目录留本机。关键证据保留至ET7验收、回退及争议结束，2026-11-30复查，不自动归档/删除/提交。离线单批上限10分钟/100MiB；联机组合预声明上限1200秒/12GiB，正常停机另150秒；不为满足容量删证据。

当前：进行中，完整ET7未验收。规则与预算修订不等于功能验收通过。接手已核根/分支、暂存结构、既有修改、约741GiB可用空间。沙箱GPU查询失败是访问环境结果，宿主运行条件另核，不据此断言驱动损坏。

## 联机组合预声明 combined-01

沿62已准备的公开API探针，在当前同版安装态执行一轮道路+动态组合：l_53非对称道路候选→方块尺寸/位置编辑→SaveScene/LoadScene实际恢复→150米原生任务观察障碍停车→取消归档→删除自有方块→恢复原图；之后0.2m/s前车场景验证原生动态避停因果并删除本次动态车。原始aggregate及所有失败保留，采集成功不等于因果通过；实际路由是否消费编辑边及动态感知/轨迹/物理因果均须独立原始审计。若原算法未通过，停止相应用例并按平台/算法实际证据归因，不加补偿控制。

总1200秒/12GiB，正常stop另150秒；公开事务的map/scene持久副作用在finally恢复，失败明确记录。修改脚本只修自有测试客户端收尾：owner stop后逐个有界wait，必要时只终止Popen持有的本次probe，不对外部进程操作；强制收尾记失败。副本来源指纹见probe-provenance.json，原62脚本不改。宿主GPU可用、2000端口空、注册空；baseline-reuse-check.json核857源码/254安装文件与62一致。全部生产源/安装/脚本运行期间冻结；本批独立新增离线测试放本批目录，不能改生产。

现场验收：用户2026-11-02明确回复“已观察，上述显示正常”，见user-visual-acceptance.json，范围为实际观察的灯色/详情、当前历史、车辆及三类轨迹。当前10m/150m原生到点均SUCCEEDED且原aggregate通过，原包因果独立审计中。combined-01原拒绝/超时及原图恢复已保留，combined02-plan独立预声明原生obstype0停车模式和停稳等待，非改写首轮mode1结果。

完整30项要求及12交付门正在[final-acceptance-matrix.json](final-acceptance-matrix.json)合并，未完成项保持PENDING，不以旧中间状态或目录数量冒报通过。诊断分层review见diagnostic-final-review.json；旧长稳按新口径的单独复评见soak62-policy-reassessment.json，原62文件未改。

Independent dynamic02 heartbeat attribution: [motion-recording-analysis/README.md](motion-recording-analysis/README.md), [bounded unresolved cause report](motion-recording-analysis/independent-heartbeat-review.json). ACK commit progress stall and actual motion interruption confirmed; safety gates unchanged.

## 动态组合新缺陷与当前修复边界

combined-02道路有限组合与reverse-01原生反向字段审计通过；dynamic-02首次原生停车因果成立，但原阶段只看静态集合导致动态漏判，且约121秒后出现motion ACK提交stamp停滞0.75秒，原0.5秒记录守门将motion锁存FAULT。不得将整轮归为标签/孤立无影响性能问题。原probe FAILED、原aggregate及全部原始报告保持。证据：analysis/dynamic02-independent-review.json、motion-recording-analysis/independent-heartbeat-review.json。

所有旧测试会话已正常停机，源码解冻。scene_manager_node.py已按独立设计review最小修复：两处共用当前epoch/新鲜/实际actor的障碍存在证据，保留控制/终态/枚举，detail明确存在障碍不能独立证明唯一因果；60新增原callback测试，125定向与1002全适配器通过（dynamic-stop-phase-repair.json），尚待安装态/物理验证。修前备份repair-before/，不归为旧版本能力。

MotionArchive新增有界只读write/flush/decode、线程CPU、inter-commit、源stamp和队列深度计时，最终manifest可选diagnostic_writer_timing字段；最多16条最大慢样本，原committed仍在原write/flush/decode之后，不改ACK/0.5秒门。此为诊断补齐，不称修复提交停滞。事件写入未逐项计时，inter-commit可能包含事件写入/等待，不能仅靠CPU/wall宣称磁盘或调度根因。受影响记录测试和最终适配器回归另存writer-timing-tests、repair-full-tests。

下一次必要并发复核预声明：公开原obstype0移动前车+自车任务，StartTask后完整180秒；首停仅记录，不提前结束掩盖121秒缺陷。若出现真实fault/终态/数据失败，立即按原样收尾并保留；不reset/挑窗口。一次采样后必须总结是否定位，未复现不能证明历史根因修复。其他原预算/安全门保持，最终改变版本的30分钟长稳不能借62旧窗口冒充。

完整180秒执行入口：[writer180-plan/README.md](writer180-plan/README.md)，结果writer180-01/；运行前独立审查，1004项适配器测试及受影响包构建已通过。

最终长稳预声明与独立审查：[soak-final-plan/README.md](soak-final-plan/README.md)；先完成writer180结果及实际故障处置，不以准备完成表示执行或通过。修复版本哈希/测试/构建见repair-checkpoint.json，30项/12门/12模块独立归并见final-matrix-review.json。

writer180 independent full-duration recording/ACK/lease audit: [writer180-analysis/README.md](writer180-analysis/README.md). Finite current run passed; old actual motion interruption remains unresolved.

writer180-01完整180.002919秒与新phase物理因果通过，见analysis/writer180-physical-review.json和writer180-analysis/；全28包构建及860源码/254安装同版核对通过。旧writer中断未复现但根因仍未决，见writer180-disposition.json，不将新成功改写旧FAIL。接续独立最终长稳只为完成其自身要求，不自动关闭旧未决项。

Completed final soak independent lease/health/owned-exit audit: [soak-final-analysis/README.md](soak-final-analysis/README.md). Executed once after shutdown; finite scope PASS, historical dynamic02 interruption remains unresolved.

收尾清单生成入口[finalize-evidence.py](finalize-evidence.py)：仅在自有会话停止后登记本批文件分类、轻量SHA256和原始会话位置/体量；不搬移、不删除，不把索引冒充大数据副本或完整性通过。最终清单将为evidence-manifest.json。

最终soak-final-01已完成1800.001230秒并正常停机，采集源码/安装/脚本冻结通过。fixed-window-audit.json及archive-activity-audit.json各自全部checks满足；诊断/租约/退出及原始资产独立终审均已完成，最终join见final-acceptance-matrix.json；阶段只待已知中断限制的接受。首次离线档案审计遇ROS沙箱读取PermissionError，宿主只读执行成功，见soak-final-analysis/audit-execution-note.json，非产品失败或仿真重跑。

具体阶段交付提案：[closeout-proposal.json](closeout-proposal.json)。全部已执行检查按自身范围归并，最终独立报告及用户已知限制接受决定已完成；不新增“所有历史失败必须根因修复”的门，不把原FAILED改PASS。依据[实际影响复核](acceptance-impact-review.json)。

本批最终文件分类/轻量校验与原始会话位置：[evidence-manifest.json](evidence-manifest.json)。当前30项要求和12项交付门在声明范围内均VERIFIED，用户已接受closeout-proposal所列已知可用性限制，阶段ACCEPTED_WITH_KNOWN_LIMITATION。所有自有会话已停止，无进一步测试计划。

## 用户最终接受（2026-11-02）

用户明确回复“接受已知限制，完成 ET7 验收（建议）”，见[接受记录](user-final-acceptance.json)。[最终矩阵](final-acceptance-matrix.json)无剩余验收阻塞，[交付记录](closeout-proposal.json)已转为接受状态；原始失败/未知复发概率/人工恢复边界继续保留。当前已停止所有自有会话；不再追加测试。控制面修改前副本见before/accepted-limit-20261102/manifest.json。

最终完成核对：[completion-audit.json](completion-audit.json)，本次仅接受决定与状态变更的[审阅差异](acceptance-decision.diff)。最终[evidence-manifest.json](evidence-manifest.json)登记小型校验与本机原始资料位置，未自动归档、删除或提交。
