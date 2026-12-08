# GP 服务前半段源码核验

固定 GP 提交为 `6e37572a92f76434b6ef6e21b580dba85d26f883`。工作范围为 `route_planner.cpp` 第 1–1662 行，含 20 个具名方法、构造/析构重载或文件内函数，以及进程级共享历史。嵌入初始化中的心跳回调、ON 诊断回调、规划点云状态也计入。先按源码及公开头冻结 139 条判断，SHA-256 为 `db429245dd812deede66b8168119b447124ec26bb71c0638c6a54c49861411d8`，再逐条匹配旧证据、重跑或新增实例。清单按业务判断拆分，一条可同时含写状态及外部结果。[独立清单](independent.tsv) · [冻结指纹](freeze.json) · [逐项证据及未验的具体条件](matches.tsv)

核对后 **74 条实测、43 条部分实测、22 条仅源码**。部分实测包括实际回包可见、局部状态或特定边界未经独立读取的条目。仅源码包括发布器和存储器特定异常，以及下层固定实现不能通过正常业务返回的兜底。插桩计数单独保留。遇到观察与源码表述不同，保持清单冻结，在匹配表澄清。例如 SVC-056 在内部调用传入 `OK,INITIALIZED`，独立订阅在初始化窗口实收 `INITIALIZED/UNKNOWN`。[诊断初始快照](../../full-02/audit/on-01/requests/observation.jsonl#L6)

## 可补入基线的实际行为

| 情形 | 实际行为和边界 | 原始依据 |
| --- | --- | --- |
| 起终点在不同动态接驳区，起点已在原节点 | 仅开终点区时，末段由终区的 `p_2` 连到新终点。加上起点区，起终坐标完全相同，末段改从起区的 `p_0` 连到新终点，整条回包为 `p_1→p_0→新终点`。把起点移到两个区外重新从 `p_2` 接入。两区交换的控制例也跟随起区出口。目标区扫描先找 d_out，起区扫描随后可以覆盖该索引；起点靠近原节点的取消判断在两轮扫描之后。 | [四笔真实路线](off-01/dynamic/trace.jsonl) · [原图与目标区域](off-01/dynamic/input.json) · [GP 节点记录](off-01/dynamic/gp.log) |
| 类型 11 的公开状态标记 | 10 成功后，11 同节点返回成功、两个相同索引，公开成员 `replan_flag_` 保持 true。再做 10 同节点仍是 true，随后 10 非同节点规划成功恢复 false。11 起点脱图失败也留 true，随后的普通非同点成功才复位。该标记在固定实现只有赋值引用；现有代码没有以它选历史。 | [OFF SDK 逐步观测](sdk-off-01/step-2.log) · [ON SDK 逐步观测](sdk-on-01/step-2.log) · [原始历史先写及同点对照](../../full-02/history/off-02/history/trace.jsonl) |
| 终点规则文件允许不完整文本 | `2-1+3anything-+5` 实际解析为 `p_2,p_1,p_3`，首条规则改走 SC、CB。`2-1+wrong` 初始解析能通过，插点名为 `p_`，命中后才报 GP7002。`2+3-1` 也通过启动，打印 `p_2+3,p_,p_3`，本例路线照常走。缺少分隔符和无法打开文件则在初始化报错。 | [原规则文件](on-01/grammar/rules.txt) · [解析和命中](on-01/grammar/gp.log) · [空数字后缀](on-01/blank-add/gp.log) · [反序符号](on-01/forgiving/gp.log) · [打开失败](on-01/file-open/gp.log) |
| 相邻边规则无法取到第二条边 | 类型 40 的有序点 `S,A,A` 到相邻边扫描时首段可取，第二段 A→A 无自环，返回 GP7001 且 `path_position=1`。规则边匹配但配置节点 `p_99` 缺失则为 GP7002，stage 是 `replan_rule_check`。 | [第二段缺边](off-extra01/second-edge/gp.log) · [相邻边族缺插点](off-extra01/adjacent-missing/gp.log) |
| ON 的诊断 epoch 参数 | 17 实收 17，-3 实收 0。给字符串时该次诊断初始化捕获参数类型异常，GlobalPlannerFault 发布者为 0，模块健康发布者仍为 1，普通 Route 仍返回 SA、AB，类型 201 的旧业务日志仍报 GP2004。OFF 在同一输入下也保留普通服务及旧日志。 | [正 epoch](on-01/epoch-positive/trace.jsonl) · [负 epoch](on-01/epoch-negative/trace.jsonl) · [原始异常](on-01/epoch-type-error/gp.log) · [ON 端点与两笔请求](on-01/epoch-type-error/trace.jsonl) |
| 直接调用公开 SDK | 默认构造、从未 initialize、原始故障为 OK 时，首次直接调用 Route 实现返回 false、GP2011，stage 为 planner_not_initialized。对已初始化的 SDK 直接调用 getRoutePlan 传非有限起点/终点得到 GP2001/2002、stage 为 get_route_plan；空图为 GP3001、stage 为 get_route_plan_input。服务入口前置检查在此前可先报别的 stage。 | [原始 SDK 回执](sdk-off-01/step-2.log) · [SDK 程序](sdk.cpp) |

## 运行与核验范围

同样的 16 个服务场景分别使用固定 OFF/ON 原包和同提交 OFF/ON 插桩节点，共 64 笔。公共 SDK 在四个组合分别记录 12 项，包括构造与重复初始化、直接入参失败及有顺序的重规划状态；其中含 9 笔 getRoutePlan 调用和 1 笔直接 Route 实现调用。SDK 经正式安装目标链接并在独立网络、IPC、PID 命名空间运行。ROS 单独使用仅 loopback 网络、合成地图、私有共享内存及进程，不启动整车、地图写入或自由规划服务。[输入与业务预期](cases.py) · [两笔相邻规则负例](extra_cases.py) · [原始 SDK 编译运行命令](sdk-off-01/execution.json) · [服务隔离回执](on-01/isolation.json)

每次服务请求、地图回复及 GP 业务回复保留 ROS 原生 CDR；用已解包固定消息的正式反序列化库离线展开。对照 4 个组合，归一化响应头的非零生成时间戳后，16 个输入各自的请求、地图内容、全部服务响应字段及请求期间旧错误消息均一致。ON 诊断快照及发布者数作为独立观测保留。SDK 的原包与插桩版 12 项 OBS 文本也逐模式相同。[逐例外部观测](observations.json) · [CDR 全字段对照](wire-01/summary.json) · [原始服务回执之一](off-01/dynamic/trace.jsonl)

每种模式的增量由同一构建的两组真实服务计数（各 8 个生产翻译单元）和 SDK 计数（7 个库翻译单元）合并，节点程序 main 的计数来自本次服务启动。原始 gcda、gcno 结构、逐 TU 的 gcov JSON 及固定源文件的 canonical 均保留。[OFF 合并输入与命令](merged-off-01/return.json) · [ON 合并输入与命令](merged-on-01/return.json) · [OFF 新增计数](export-off-01/canonical.json.gz) · [ON 新增计数](export-on-01/canonical.json.gz)

在 A 工程根运行以下入口，参数使用新的输出目录。默认根据当期仓内记录重建依赖、测试端与固定制品；也可明确传入原包运行时回执、相同模式的测试端和插桩构建回执。需要本机 Humble、GCC 11、私有命名空间及系统序列化库读权限。原运行使用分步入口，所有实际命令与原始回执保留在相应子目录。[重跑入口](replay.py)

```bash
python3 -B runs/g0/20261124/source-03/service/replay.py /tmp/g0-source03-service-repeat
```
