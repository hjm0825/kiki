# 第三层证据独立抽核

复核对象是固定 GP `6e37572` 的服务、库、交付和两份基线所用的关键判断。抽核时按冻结的入口、触发条件和业务效果查看真实源码、原始响应或 SDK 出参；遇到不同接口、不同进程和不同诊断通道的证据，逐一辨明能支持的范围。此次检查没有操作现场设备。表中“支持”仅指所列条件。各岗位完整结果及未测项仍以各自逐项清单为准。

| 原判断 | 独立查看的条件与输出 | 复核判断 | 依据 |
|---|---|---|---|
| 服务 SVC-012/021/025，ON 快照初始化异常 | `scene_epoch` 给字符串使参数声明报错，独立节点上缺扩展故障快照端点；健康源仍有发布者。存在错误的同时仍可请求 Route，失败通过旧日志返回。 | 支持这些输入下的结果。一般 DDS 发布异常保持仅源码。 | [启动异常](service/on-01/epoch-type-error/gp.log#L1) · [实际端点及服务](service/on-01/epoch-type-error/trace.jsonl) |
| 服务 SVC-049/051，清理此前的相邻和终点规则 | 在不同新进程使用有/无文件和多条规则，正常结果、顺序及首条命中有证。每个新进程开始时对象为空。 | 已反馈，服务岗同意将清除既有非空集合的判断列为部分实测。 | [相邻规则索引](service/independent.tsv) · [文件规则加载](service/on-01/grammar/gp.log) |
| 服务 SVC-056，初始化健康 | 固定源码完成初始化时给内部 complete 传入 OK、INITIALIZED。实际模块健康首批消息为 INITIALIZED/UNKNOWN。 | 已反馈，服务岗同意在判断中区分内部参数与对外发布值。 | [完成调用](../../../../ws/src/global_path_planner/route_planner/src/route_planner.cpp#L612) · [首次健康消息](../full-02/audit/on-01/requests/observation.jsonl#L6) |
| 服务 SVC-018，旧故障正文和元数据 | 独立订阅的 OFF/ON 完整消息均含 stamp、level=2、from=route_planner 及 GP2008 原因。 | 已提示补入现成的两条具体消息，元数据可从实际回执查到。 | [OFF 消息](../full-02/audit/off-01/requests/observation.jsonl#L20) · [ON 消息](../full-02/audit/on-01/requests/observation.jsonl#L32) |
| 服务 SVC-071，接驳与已有节点的距离边界 | 在相同结构上分别设0.39和0.4，前者整图不变，后者添加新边。源码检查的是绝对 X、Y 差之和严格小于0.4。 | 支持。仅这组条件即可区分小于和小于等于。 | [数值断言](../full-01/library/characterization_test.cpp#L367) · [实际库运行](../full-01/library/replay-acceptance-01-off-nodes/PlannerMethods.xml#L13) |
| 服务 SVC-097、135、139，规则顺序与历史写入 | 两族规则按先后分别改写点序。全新进程先无历史，普通搜索完成、组装 GP8004，随后同点调用未更新历史；同进程11在新输入图继续成功。 | 支持应用侧可见的规则结果和历史存在性。历史内容由写入点确定；这次取证未直接导出内部旧图。 | [两规则回包](../full-01/service/baseline-off-02/both-rules/trace.jsonl#L10) · [完整连续请求](../full-02/history/off-02/history/trace.jsonl) · [SDK 标记](service/sdk-off-01/step-2.log#L89) |
| 服务 SVC-118/124/129，兜底保护 | 动态接驳活跃返回路径给 true；TF 失效已有 GP1002；未找到 unStopPlan 成功且返回空索引的可运行输入。 | 现有源码和对应失败表现不能证明三条兜底均发过故障；保留仅源码或部分实测。 | [服务逐项边界](service/matches.tsv) · [缺TF原始请求](../full-02/guards/guards-on-01/unavailable-tf/trace.jsonl) |
| 库的带长度搜索重载和结果结构 | 未初始化、空图、坏源、坏终点时保留给定 length=73；不连通的合法图中写 INT_MAX。单节点 Ackermann 结果附有方向有效的 segment 仍返回 ok；该结果结构只在路径长于1时要求段数与路径相符。 | 核对两模式及两份插桩记录，支持。不要将该 SDK 重载的出参当作所有公开搜索方法共有的语义。 | [SDK 原始输出](library/deb-off-01/trace.jsonl#L5) · [长度重载](../../../../ws/src/global_path_planner/route_planner/src/dji.cpp#L859) · [结果结构](../../../../ws/src/global_path_planner/route_planner/include/route_planner/dji.h#L92) |
| 库的 TSP 对象复用，L-T68/127 | 同一实例先双点成功，随后三点固定首尾、无效模式、单点和高代价提前返回。新返回值和旧 allpath_ 数据可以同时存在，两点分支也可保留旧矩阵。 | 支持直接复用一个 `tsp` 对象时的状态。服务回调每次新建求解器，不能直接把这个旧状态现象移植到两笔服务上。 | [OFF 原始对象状态](library/deb-off-01/trace.jsonl#L30) · [ON 原始对象状态](library/deb-on-01/trace.jsonl#L30) |
| 库 L-R1695，引用图可能已有部分修改 | 首个有序点造成拆边，后续点离路，观察到 false、GP4003，图里多一个节点而输出索引为空。差分、阿克曼均记录该现象。 | 支持公开 SDK 接收的可变图；地图服务持有的源图仍是另一对象。 | [差分](library/deb-off-01/trace.jsonl#L63) · [阿克曼](library/deb-off-01/trace.jsonl#L88) |
| 交付 D-03/04/10/27 | 非法版本、包名和符号链接路径受拒，对应文件检查保留原输入。OFF、ON 控制文件有 Provides、Conflicts、Replaces，未列 Depends。 | 原始记录支持。 | [检查与拒绝结果](delivery/observed-02.jsonl#L5) · [OFF control](../full-01/deployment/inspect-off-02/control.txt) · [ON control](../full-01/deployment/inspect-on-02/control.txt) |
| 交付 D-16/24/29/34/35 | 非 Humble 被拒、amd64 成功；正常 payload 不能替代文件冲突或中途替换失败的专测；SDK 使用已安装库，实际故障库 TU 使用 gnu++14；launch 对象可解析。 | 已建议补 D-32/D-34 构建指令锚点。其余保持实际主机和输入范围，未将 launch 描述生成作进程级参数回读。 | [平台及重复发布](delivery/matches.tsv) · [实际编译器与标准](../full-02/coverage-service/build-off-01/planning_fault-compile_commands.json#L4) |

## 用户原先问过的五项收获

已分别打开两份基线的下列行，并与独立运行中实际收到的字段或状态对应。[双环五项原文位置](baselines/五项收获.md)

| 收获 | 两份基线所在行（内环／外环） | 原始实证与边界 |
|---|---|---|
| ① 普通搜索写历史，同节点保留，组装 GP8004 后也可留下历史 | 内 403、417；外 44、83 | 第一次普通跨节点写历史，同节点后11用本次地图。另一全新进程先证实无历史，首次普通搜索组装失败后得到同节点标志，下一笔11返回 SA、AB。一次能通过历史检查不保证重走第一次路线。[GP8004及后续完整序列](../full-02/history/off-02/history/trace.jsonl) · [同点后绕障](../full-01/service/baseline-on-02/diff/trace.jsonl) |
| ② 终点规则命中可丢类型40的原有 A/B | 内 404；外 40 | 匹配依据是初算路的末 ID 和先前检查点。真实任务端给有序 points 而 goal 在原点，最后返回 SC、SC、SO，普通请求仍可触发同一规则。此输入不保留原有必经点。[真实40请求](../full-01/caller/observed-05/rules/18-forward_request.yaml) · [该回包](../full-01/caller/observed-05/rules/19-forward_response.yaml) |
| ③ TSP 过滤后位置与编号错配；不通也能返回目标 | 内 406；外 49、64 | 在过滤用例里，B 的位置配原 A 的 task-1。另一个不连通输入仍有排序目标，按该顺序直接发40时日志报 GP5003、响应为空路。两组输入分开留存。[过滤及ID](../full-01/service/baseline-off-02/diff/trace.jsonl#L215) · [断路的TSP及40](../full-01/service/semantics-off-01/tsp-to-route/trace.jsonl#L57) |
| ④ 两种底盘都可先倒再前，平行边可有不同结果 | 内 405；外 62 | 四种组合（10/40请求、差分/阿克曼）在混合方向图均有2→3。共端点的两平行边，差分返回 expensive，阿克曼返回 cheap。抽查固定回包及倒车速度开关。[差分混合方向及速度](../full-01/service/baseline-off-02/mixed-10-1/trace.jsonl#L10) · [阿克曼混合方向及速度](../full-01/service/baseline-off-02/mixed-20-1/trace.jsonl#L10) · [差分平行边](../full-01/service/extended-off-02/parallel-10/trace.jsonl#L10) · [阿克曼平行边](../full-01/service/extended-off-02/parallel-20/trace.jsonl#L10) |
| ⑤ TSP业务故障快照与模块健康可以不同 | 内 417、433；外 50、85 | 无活动问题时空TSP有 GP2008、REQUEST_FAILED/OK；Route先报 GP3002 后再发同一空TSP，本次快照 GP2008，但实际模块健康 DEGRADED、活动问题仍为3002。已分别核对故障快照及 ModuleHealth 实际载荷。[逐例表3与6](../full-02/audit/诊断逐例报告.md) · [同一节点消息序列](../full-02/audit/on-01/requests/observation.jsonl#L71) |

## 结构检查

独立检查服务 139 条、库 177 条、交付 38 条的冻结 ID 与匹配 ID 集合一一对应，三个清单的 SHA-256 与各自冻结记录一致。逐项检查上述三岗证据文件和带行号引用的可达性。库层第一轮四个输出各有 86 条给定期望的断言，另有 2 条附注数据。链接失败样例表示实际消费曾在链接处失效，不能描述成规划函数获得了返回值。独立评议未逐一重跑或评价所有 354 个条目。

## 对应入口的追补

- 库 L-R1669 与 L-R1685 首稿分别引用外层服务拒绝非有限点、普通 Route 10 的起点离图。两条旧用例未证明 `unStopPlan` 的内部路径。反馈后，库岗以两个底盘直接调用公开方法。差分与阿克曼各自实见 GP2003、stage=unstop_prepare 及故障点序；有序首点离图则实见 GP4001、stage=road_attachment；索引和选段状态同时取样。原始输出提供了这两个入口自身所需的证据。[直接NaN与首点离图](library/deb-off-02/trace.jsonl#L6) · [阿克曼对照](library/deb-off-02/trace.jsonl#L11)
- 对于 L-R1777“成功但拼接索引为空”的保护，返回路径、源码和可观察结果无法产生该组合，未将同样返回空结果的失败请求替代。L-G47 指历史公开类 Graph_DG::add_edge，在真实消费者链接时出现 undefined reference；这足以证实固定包的交付行为，并不提供该函数的运行输出。[算法分支证据](library/matches.tsv) · [实际链接失败](../full-01/deployment/sdk-off-02/missing-link.log)
