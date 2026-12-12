# Design

2026-12-12 的动态验证结果、覆盖范围、异常样本与重启续做步骤见 [实测基线](verification.md)。下文为源码调查记录。

## Context

本页描述 `81c17086` 的 [P1 源码](../../../算法/P1/)、[启动文件](../../../算法/P1/src/p1_planning/launch/planning.launch.py)及默认城区仿真。阅读入口为 [范围](proposal.md)、[可观察行为](specs/p1-planning-baseline/spec.md) 和 [验证清单](tasks.md)。未标前缀的模块路径从 `算法/P1/src` 起算，行号固定到该提交。MB 指 move_base，GP 指全局规划，LD 指 local_decision，LP 指 local_path_planner。文中的「条件」表示源码有该分支，是否走到取决于输入。「待测」表示尚无本次运行证据。

**先看这三处。** 追一次发车看第 1、3、8 节。追一次停车看第 4、6、7 节，区分基础目标、动态决策有效位、轨迹点速和控制反馈。定位地图能规划却没有道路边界的情况，看第 2、5 节。末尾按包、源码文件、接口和测试给出索引。

## Goals / Non-Goals

- 每条关键输出都能追到产生它的输入、计算函数、跨周期状态、配置来源和下游判断。记录五个进程之外的库、消息包和旁路工具。
- 以实际启动组合为主，注明哪些场景需要专门构造。保留代码和注释间的差异，风险不自动转化为期望行为。
- 本页不选定重构后的类、进程或调度模型。没有在本机运行 Humble、TAD Sim、实车或性能测试。行号和代码量只能用于定位，不能证明运行覆盖率。

## Decisions

**按消息的生产者和消费者组织。** 单按目录阅读会把进程内 decider 漏掉，也无法解释为何 LD 的停车帧有时不会让轨迹变成零速。用启动入口确定默认范围，用消息、回调和最终消费点交叉核对。源码文件索引补充未被主流程直接调用的部分。

**先保留现状证据。** 能从代码直接确认的行为进入场景规格。时序、参数实际加载、算法效果和看似异常的映射进入待测项。避免把偶然的实现缺陷永久写入行为要求。

### 1. 进程、构建与一次发车

```text
S --> /clock + TF + odom + grid + objects + cloud
S --> /move_base_action --> MB --> /callroutepath --> GP
                            ^                          |
                            |                          v
                        /json_route_map <-- Map <-- /callroutemap

MB --> PlanningInput --------------------------> LP + LD + C1
MB <-- PlanningResult (planning / control) <---- LP
MB --> decider (in MB) --> DeciderOutput ------> LP
MB --> 8 context topics --> LD <---- preview --- LP
MB <-- decision frame ----- LD ----------------> LP
                                                 |
S <-- /sim/control_cmd <-- C1 <-- trajectory ----+
                           +---- feedback -----> LP
```

**发布包对照。** 本次核对的 P1_Planning.tadmod 的 SHA-256 为 `1e5da5f46cc5fb43aa2189bdf029095f5b6d880f7521f8b4a29ff93f5b5199b8`，与 [发行清单](../../../S/distribution.json) 一致。包内 planning.launch.py 和本次启动读取的 8 个 YAML 与仓库对应文件在统一换行后完全相同。此检查不证明编译后的二进制与源码等价。

图中 GP 从地图服务取图，MB 还直接订阅路网。MB、LP、LD 的回路在不同回调和线程运行，箭头不保证在同一仿真帧完成。精确顺序如下。

1. [build.sh](../../../算法/P1/build.sh) 要求外部输出目录，清理 ROS 前缀环境，加载 Humble，用 colcon 合并安装，Release，默认并发 3 包、每包 2 个编译任务，启用诊断并关闭 BUILD_TESTING。[release.json](../../../算法/P1/release.json) 标识 P1_Planning、t100-ros-v1。S 默认导入 [预建包](../../../S/packages/module-bundles/P1_Planning.tadmod)，编辑源码不会更新这个包。
2. `planning.launch.py:19–133` 从 vehicle_spec 读轴距、长宽和后轴前后包络。MB 前悬取前包络减轴距，LP 转角上限从度转弧度。地图参数直接传入，GP、MB、LD 先读各自 YAML，再读 [planning.yaml](../../../算法/P1/src/p1_planning/config/planning.yaml)。LP 先读 vehicle、gridmap_generator、lidar、control，再读覆盖文件。MB 和 LP 的车辆字典最后注入。LD 的尺寸主要来自车辆消息，不能单看其 YAML 注释。scene_epoch 作为显式诊断参数传给 GP。五节点使用仿真时间，健康话题重映射到 `/sim/module_health`。
3. [S 适配器](../../../S/adapter/tad_ros_runtime.py#L202) 202–233、497–569、598 提供 map 到 odom 的静态变换、odom 到 base_link 的动态变换、里程计、底盘、定位、点云、车体系栅格、地图系预测对象及 /clock。343–360、413–445 等待地图、Action、控制注册、几何、里程计和稳定 0.5 秒的阶段通信端点，以仿真时间计算 45 秒就绪预算。发送 actiontype=10。S 的导航段与 MB 分割出的曲线段是两层进度。
4. MB 按当前 TF 位姿请求 GP。GP 通过地图服务获取当次路网，回传 RoutePath。MB 重新采样并分段，以 PlanningInput 向 LP 下发当前段。C1 同时观察该消息建段，LD 观察场景标志。若首段丢失，S 还有取消与有限重试逻辑（362–411），并非 MB 每周期重发曲线。
5. LP 回规划阶段结果。MB 在未到达分支发布 LD 上下文、调用进程内 decider、发布 DeciderOutput。LD 用独立定时器消费缓存，LP 另发动态预览轨迹。两者之间没有「等待本轮 LD 完成」的屏障。
6. LP 收到 DeciderOutput 后叠加可执行动态结果和窄道约束，生成 /trajectory_infos，再回控制阶段结果。C1 跟踪并回 /control_feedback。S 消费 /sim/control_cmd、推进车辆、发布新输入。MB 完成 Action 后 S 还核对最终停车、位置等条件。

| 节点或线程 | 实际执行方式 | 时间与边界 |
|---|---|---|
| route_map_server | src/main.cpp:75–87，多线程执行器 | map_server.cpp:50 每 1 秒墙钟检查文件并发布。图戳来自解析，不能当每次发布时间 |
| route_planner_node | src/route_planner_node.cpp:130–139，多线程执行器，TF 独立监听 | route_planner.cpp:344–378 路线、TSP、点云同一互斥组，地图客户端另组。请求期间点云更新可能排队 |
| move_base | move_base_node.cpp:108 单线程 spin，move_base.cpp:562、564、4692 分别起状态、心跳、执行线程 | 执行和状态名义 10 Hz，心跳 1 Hz。Rate、条件变量、服务等待和节点 now() 不能当作同一个时钟 |
| local_decision_node | local_decision_node.cpp:648–671、1445，三线程执行器、墙钟定时、尝试获取处理锁 | 10 Hz，忙时可跳过。接收年龄按节点时钟算，仿真暂停时年龄可能不变 |
| local_path_planner | src/main.cpp:71–91 多线程，LP:1359–1415 单独的决策互斥回调组，预览定时器取接口锁 | 预览 20 Hz 墙钟，主规划由 PlanningInput 与 DeciderOutput 回调触发。预览和控制轨迹是两个话题 |
| 模块健康 | module_diagnostics/diagnostic_source.cpp:219–269 后台线程 | 500 ms 唤醒，单调时钟评估耗时。心跳、健康快照、业务输出有不同含义 |

### 2. route_map_server、geo_lib 和 route_planner

#### 2.1 从路网文件到内存图

- [城区生成器](../../../S/maps/city_map.py#L145) 20–23、145–166 先简化车道，逐对生成两点 LineString，限制节点数小于 65534。默认 direct=108、obstype=0、plantype=0、controltype=0，左右附加车道数均为 0。速度和宽度写在边上。S 完成道路转换，P1 读取业务 JSON。
- [地图服务](../../../算法/P1/src/route_map_server/src/map_server.cpp#L6) 优先使用 map_file，未指定时从 last_map_path 找图。默认名称 business。服务 /callroutemap 的请求字段没有决定本次读取哪张图。/json_route_map 由 MB 和 S 使用。mapChangeCallback 有单独实现，不能据此推断启动入口已注册在线换图。
- [解析器](../../../算法/P1/src/route_map_server/src/map_parser.cpp#L12) 拒绝打不开、空文件、解析失败、根为空、features 非数组。先读 Point，再按 LineString、MultiPoint、Polygon 建边和区域。ID 转数组索引，缺端点返回 65535，交由后续图校验。直线按折线段长度求和，曲线用 GeoBezier 采样并补朝向。权重倍率默认 1，名称 weightN 取 N/10，selfDefine.weight 可覆盖，限制在 0 到 10000。异常字符串转换另测。normal 边读方向、限速、控制、车道、容差及自定义属性。区域兼容 platform 等业务字段。
- [文件更新](../../../算法/P1/src/route_map_server/src/route_map.cpp#L62) 区分删除、新建和修改。删除清数据，修改解析失败会标记未加载但此前图可能仍在。服务回调 74–82 即使返回 false 仍复制缓存，周期发布 105–111 也没有检查 loaded，GetRouteMap 的响应只有 routemap，没有业务成功位。MB 的 routemap_cb 只处理首帧，GP 每次重新取图。一次进程内换图可能出现两种版本。
- geo_lib 的实际共享库源由 CMakeLists.txt:24–28 指向 geo_ulti.cpp，提供点线弧距离、相交、垂线和多边形判定等。头文件 Arc、Line、Curve、Cubic_spline 提供几何类型和曲线计算。spiral.cpp、示例程序和 RViz 资源不能按目录存在推定进入库。GP 的道路范围投影另在 core/src/road_geometry.cpp。

#### 2.2 全局规划调用与约束

| 位置 | 输入与计算 | 输出或失败 |
|---|---|---|
| [ROS 外层](../../../算法/P1/src/route_planner/src/route_planner.cpp#L741) 324–605、741–911 | 初始化参数与规则。重映射 /callroutepath、/calltsppath、/callroutemap、/callfreepath、/segmented_cloud_pure、/planner_cloud。先查初始化和请求，再等地图服务 1 秒、响应 5 秒 | core_conversion.hpp 转消息，只在成功时写回普通结果。失败另报诊断。回调内部 bool 不能当服务响应字段 |
| [核心入口](../../../算法/P1/src/route_planner/core/src/planner.cpp#L412) 412–472、673–734 | 校验起终点，40 还校验中间点。剔除 boundary，校验索引、方向、权重、几何、采样和宽度。检查类型、底盘和角阈值，动态改图后再验 | 类型 10 新路线、11 重规划、12 随机 park、40 连续点。底盘 10 普通最短路，20 带航向搜索 |
| [挂接](../../../算法/P1/src/route_planner/core/src/road_geometry.cpp#L23) 23–124，planner.cpp:1635–1705 | 采样线、线段、弧分别投影，左右范围各为 (对应车道数 + 0.5) × 车道宽。阿克曼起点评分为投影距离 / 0.5 + 最小航向差 / 0.05，终点按距离 | 距端点不超过吸附阈值则复用，默认阈值 0.1 m，否则插节点、分边、按比例拆权并保留封闭属性。图外、方向封闭需分别定位 |
| [方向解码](../../../算法/P1/src/route_planner/core/include/route_planner_core/direct_decoder.hpp#L25) 和 core/src/dji.cpp:42–99 | 旧 1、2 建双向，3 正、4 逆。100–115 减 100，高两位控制 A 到 B，低两位控制 B 到 A。每组 0 禁止、1 倒车、2 前进、3 均可 | 108 只允许 A 到 B 前进。搜索内部编码与轨迹方向枚举分层转换 |
| [搜索](../../../算法/P1/src/route_planner/core/src/dji.cpp#L508) 373–486、508–719 | 阿克曼状态包含节点、入边、行驶方向。按累计权重出队，首段从车头算夹角，后续从入边末端算。超过 1.0 / 1.57 rad 分别拒绝。相同节点的不同入边不能随意合并 | 回溯原始边与方向，区分不可达、全部阻塞、首航向和后续转角失败。不能用节点最短路等价替换 |
| planner.cpp:474–671、1103–1352 | 规则可按连续边或目标与检查点插入必经点重算。按选中的边装配 Curve，前进 3、倒车 2，复制限制和采样。两相同节点用 same_mode | 无有效边、路径代价过高或装配失败不能提交普通路径。same_mode 是响应哨兵，不能作 TF 坐标系解释 |

**条件路径。** planner.cpp:118–410 根据 d_plan 区域及 d_out/d_back 建临时连接。11 要求有历史，ROS 侧历史见 route_planner.cpp:85–87、1075–1082，核心独立实现只记录规模。记忆点早于最终装配。点云使用最新 map 与 base_link 变换，去 NaN 后投影到本次图，命中边权置为 1e13，封闭阈值 1e7（607–731，planner.cpp:834、1503–1533）。需测新任务继承历史、旧点云与当前位姿的时间差。

**连续点和排序。** 40 的 unStopPlan 至少两点，按输入顺序拼接，阿克曼底盘第一段使用航向搜索，后续段使用普通最短路（887–1009）。TSP 是独立服务，过滤禁区点，固定首点做开放排序，先算两两最短路再随机改良。检查过滤后索引与原 ID 数组是否仍对齐，allpath 不能直接解读为每个路网采样点（1012–1101、core/src/tsp.cpp）。ROS 适配层同名 dji、tsp、road_geometry、plan_validation 与 core 分层，实际 CMake 在 101、158 引入并链接 core。

**错误定位。** [planning_fault](../../../算法/P1/src/planning_fault/src/plan_fault.cpp) 保存首错、阶段和证据。GP1xxx 依赖，2xxx 请求与参数，3xxx 地图，4xxx 挂接，5xxx 图搜索，6xxx 阿克曼，7xxx 规则与点云，8xxx 装配及未分类。例 GP2010 缺重规划历史，GP5006 封路，GP6003 转角，GP6004 初航向。diagnostic_classification.h 将业务无解与模块异常分开。/diagnostics/global_planner、/system/logger 和 /sim/module_health 分别保留故障、日志和模块健康。

### 3. move_base 的任务生命周期和路径数据

核心位置为 [move_base.cpp](../../../算法/P1/src/move_base/src/move_base.cpp#L3364) 与 [move_base.h](../../../算法/P1/src/move_base/include/move_base/move_base.h#L115)。下图按执行逻辑概括。各条件通过 ExecuteContext、原子变量和成员缓存共同表达。

```text
accept --> reset + join previous --> execute_cb
  +---------------------------------------+
  v                                       |
TF + interrupts --> delay --> global plan |
  |                              |        |
  |                 setup segment + waits |
  |                              v        |
  |  next segment <-- goal? <-- LP result |
  |                     | no              |
  |                     v                 |
  |              LD bridge + decider      |
  |                     v                 |
  |              error / retry / sleep ---+
  +--> cancel / reset / abort / success
```

#### 3.1 任务分派与中断

- 227–559 创建 `/move_base_action`、TF、控制与 UI 订阅、服务客户和桥。4653–4700 接受请求后，若旧执行线程仍可 join，先置 reset、记录 preempt 零速状态，再 join，清 reset 并起新线程。spin 线程在 join 期间可能不能处理前一任务所等的响应。需要构造连续目标和慢服务组合。
- 3364–3506 的循环先查中断和延时，再更新全局或局部路径、设置段、计算、处理结果。1161–1187 对当前节点时间的 base_link 原点查到 map，最多等待 2 秒。2552–2601 无位姿跳过，人工到达可成功，重置或取消走终止，上层障碍和导航暂停跳过。另有循环条件和服务等待点检查取消。UI 暂停会继续走输入 PAUSE 分支，不能把桌面冻结仿真钟等同于该消息。
- 2602–2724 按当前车位和目标距离检查近目标，默认小于 0.1 m 且无小于 0.5 的曼哈顿距离内固定朝向节点时可直接成功。固定朝向进入 just_rotate 的合成短路径。GP 响应 same_mode 也会直接成功。just_for_plan 默认关闭。结果字段原名为 `finsh`，额外的 /action_result 用 frame_id 字符串 true 或 false。
- 2517–2550 取消时先重置状态，再按 goal_handle 状态 canceled 或 abort，随后取位姿、先发默认 DeciderOutput 再发 CANCEL PlanningInput。两话题无跨话题交付顺序保证。3795–3841 清等待和导航标志，重置缓存并发空显示路径。1994–2031 的 publish_zero_velocity 更新内存 publish_control_，直接速度和车辆发布行被注释。因此任务结束、零速轨迹、车辆停稳必须分别取证。

| Action 值 | 真实处理 | 特殊条件 |
|---|---|---|
| 10、11 | 2269–2392 路网规划、重规划。请求起点来自当前 TF，非直接照搬 Goal.start | 等服务 2 秒、响应 10 秒。普通超时默认重试参数 0。11 超时改请求为 10，等待 20 个循环后继续，原目标类型仍参与后续判断。11 返回失败保留原执行路径和段。10 最终失败报 21 并 abort |
| 12 | 2432–2452 用 /respawn_path，至少两段，首段单存，剩余重整 | 不会直接请求 GP 的 12 随机停车点模式 |
| 20、21 | 自由路径与重规划，/callfreepath 实际客户端类型 GetRoutePath | 当前五节点无对应服务提供者。2726–2754 存在局部更新方法，默认链中未见主动置 updatelocalplan=true |
| 30 | 2461–2513 把外部 ControlPath 转为单段，检查曲率速度长度 | 2685–2689 未检查转换返回值。异常输入另测 |
| 40 | 3508–3574 按外部点序列组连续点请求并重整 | 与 TSP 自动排序不同。未知 Action 反馈 3 并终止 |

#### 3.2 四种路径的所有权

| 数据 | 写入与读出 | 拆分时需要保持的关系 |
|---|---|---|
| ori_route_ | 1464 保存离散化原始边段，1481–1511 登记拼接段编号 | 3843–3856 的 get_limit 实际按 current_index_ 和累计点数索引，参数 x/y 没有直接用于投影 |
| global_path_ | 1523–1524、3698–3736 在业务切段前把拼接路线铺成点列并发布可视路径 | 状态线程 2193–2219 从当前索引向前找近点，循环上界依赖更新中的 current_index_，不能假定固定检查 100 个点。结果影响限速和场景 |
| global_route_ | 1624 写入业务切段后的路径，2094 起周期发布剩余路径，并供 decider、LD 桥读取 | 地图元素和路宽从这里派生。重规划后须对比原边、显示点列、执行段和桥接路径 |
| ctx.global_path | Action 线程本次执行的路径，2353–2355 重整成功后赋值 | 2714–2723 接受新路重置 currentcurve_=0、lastcurve_=-1。局部替换、外部路径与重规划失败要分别核对其余缓存 |

**路径加工。** 1188–1396 的 create_curve_path 按 plan_type 分流。0/2 走路网，预录点至少 5 个且朝向等长，倒车改朝向，用跨点垂线交会估曲率，退化处填零。直线、圆弧由 addPoints 采样。1 请求自由路径，3 从受限目录读文件并检查规模、有限数和最少 10 点。1398–1464 统一转预录点，分辨率标为 0.05 m，逐点写速度和左右车道数、宽度。1496 合并条件为航向连续（容差 0.3 rad，含跨 2π）且方向相同，日志中的控制类型和车道数不在该条件中。保留分段时 points、orientations、curs、vels、llanenum、rlanenum、lanewidth 的对应关系。

**首次地图与等待。** 1017–1160 首次收到路网即锁定，提取 traffic 内 stop、wait、check/nocheck、定位区、platform 与 junction。重整顺序为交通停止点 1629、定时等待点 1896、可选定位切换 1815、交叉检查 1714，再去空段。2756–2846 查交通、定位和交叉放行，进入等待点默认等 3 秒。3576–3682 结合距离和放行位，默认距离参数 1 m。最终控制类型来自执行曲线的 limit.control_type，只有 0 走当前接口，1/3/4 虽有常量但会中止。节点 YAML 的默认边值不能替代实际地图边值。

#### 3.3 执行周期与错误处理

1. 2887–2971 重置周期标记，取路段限制并发 /nav/current_limit。当前段号变化才带 curve。地图 scene=narrow 或已缓存 LD 主场景 2 可置 is_narrow_channel。更新 lastcurve_ 在发布前完成。清 ready，发送输入。
2. 681–687 任何 PlanningResult 都写同一个 latest_planning_result_ 并唤醒。2975–2998 等待 500 ms，超时记 9、跳过本轮正常输出。3003–3008 读取到达，3069–3094 另一次加锁读取路径和快照。没有用阶段、输入戳或序号配对，锁只能保护各次访问。若延迟控制结果落入新周期，两次读到的样本可能不同，尚需回放证明。
3. 3010–3057 除正常到达反馈外，少于 5 点的段也判到达，手动模式靠近非末段终点可推进。下一段增加索引、清放行位并重新设置。最后一段发送成功、清状态、finsh=true 并结束。非到达分支才执行 3098 的桥、3146 的内部决策和 3202 的输出。
4. 3212–3358 在处理结果时发 /nav_error_code。compute_result_valid 才采用 compute_success。成功且 setlimitok 时走暂停、交通等处理。失败时按下表分流，不能把所有非零值都等价为重规划。

| 码 | 当前处理 |
|---|---|
| 3 | 手动模式记等待。自动模式先比较计数是否大于 2 再递增，连续第 4 次进入反馈 22 和重置，其他码清计数 |
| 4 | 障碍停车，反馈 7。按次数整除 10 比较 wait_obs_time_，达到时置全局更新，10 转 11。obs_time 基线 5000.0，可被 /set_replan_time 改写，不能按边的 replantime=3.0 推断实际等待 |
| 12、14 | 定位回跳走等待，栅格超时触发全局更新，10 转 11 |
| 18、9 | 分别记录紧停和规划超时。5、6、7、8、100 等未单独处理的失败走兜底 |
| -1 | MB 内部任务结束哨兵，不属于 LP 对外消息约定 |

状态线程 2052–2267 发布 /vehicle_state、/task/realtime/info、/global_route_path。run_state 的优先顺序包括暂停或定位等待、障碍、复位、交通、定位、导航暂停、绕障、交叉等待，空闲态可被上层值覆盖。这里的 /vehicle_state 与 LD 用的 /vehicle/state 是两种接口。

### 4. decider 与 local_decision 如何共同影响输出

[进程内 decider](../../../算法/P1/src/decider/include/decision_manager.h#L13) 是 MB 链接的共享库。MB:381–439 从 move_base 参数读取规则，3104–3131 写入当前位姿、执行路线和段号、局部路径与障碍、静态距离和场景标志。SceneDeciderProcess 进入 DecisionManager::MakeDecision，按注册顺序首次匹配即返回。未命中时目标为当前位置、零速且紧急制动。

| 顺序与实现 | 判定及输出 | 特别核对 |
|---|---|---|
| 1 obstacle_scene_handler.cpp | is_bypass_obstacle。局部路空、状态 -1 或车点索引 -1 走制动，否则按 plan_status=1 给零速，其余采用 bypass_speed 0.5 | GeneratePlanningTarget 按障碍和前视距离取局部目标。零目标速度与 emergency_brake 是不同字段 |
| 2 intersection_scene_handler.cpp | MB 用 junction 多边形命中。公共计算成功后覆盖为 intersection_speed 0.5 | 公共计算命中急停也会返回 true，需同时看制动位 |
| 3 general_scene_handler.cpp | 四种特殊标志全假才进入，调用公共目标计算 | 即使注册顺序早于窄道，窄道为真时也不会抢占 |
| 4 narrow_scene_handler.cpp、5 platform_scene_handler.cpp | 从 scene 自定义字段取标志。先按静态距离 0.05、0.35、0.5、1 m 分档，再调用公共计算 | 0.35 的等号没有覆盖，公共函数会重写目标速度。不能直接把分档数值当最终轨迹速度 |

[公共目标](../../../算法/P1/src/decider/src/common_decider.cpp#L3) 检查路线、段号、分辨率，最近点查找从 10 m 最小距离开始隔点扫描。正常前视 10 m，按分辨率向上取整，段尾目标速度为零。障碍距离在 (0,1] m 时置急停。更远障碍按净距取目标索引，但 46–62 没有像 77 行那样把对应位置赋给 target_position。LP 五参数函数虽收到 target_pose，主体未使用该形参。需分别验证目标字段和实际轨迹是否受影响。

**输出合并的层次。** MB:3160–3202 先取进程内决策。已收到 LD 帧且 primary_scene=2 时覆盖 target_speed，覆盖 is_stop 的语句已注释。LD 结果缓存 4378–4395 不做与 LP 相同的轨迹版本和超时校验。LP 自己也订阅 LD，再独立处理动态 STOP、FOLLOW 和窄道参考。LD 内部的规则融合与 MB 内嵌 decider 是两个不同计算过程。

### 5. MB 到 LD 的八路桥接

| 输入 | 来源和位置（move_base.cpp） | 数据语义 |
|---|---|---|
| /vehicle/state | 3862–3890 | TF 位姿、里程计速度，长宽与前后悬来自注入。加速度固定 0，转角按归一化量与 max_steer 换算，挡位重编码 |
| /planning/global_path | 3892–3966 | 遍历曲线展平，累加弧长，task、mission、path 用 default_*，remaining_length 直接写总长。不能用这些 ID 唯一区分重规划 |
| /map/road_width_context | 4037–4134 | 夹紧当前段索引，在该段找最近采样点，等距取较窄处，累计前段里程。数组存在时必须与点数对齐。空数组才回退到段限制或默认值 |
| /map/map_element_context | 4137–4330 | 全路逐点校验，沿朝向法线生成道路和车道边界、限速及路口信息。任一坏点可导致整体无效 |
| /planning/local_planner_status | 3968–4022 | 使用最新 LP 结果和此前内部场景。plan_status≤0 映 UNKNOWN，1 映 SUCCESS，其余 RUNNING。仅错误 1 映参考阻塞，reference_line_blocked 取 !is_bypass。LP 自己的 0 正常、1 制动语义与此处不同 |
| /environment/context | 4358–4372 | 合成晴天，能见度 10000、摩擦 1、无恶劣天气。验证天气分支需专门输入 |
| /perception/obstacle_map | 4398–4509 | 单独订阅 /occupancy_grid。拒绝空帧、零时间、非法尺寸或原点、精确时刻 TF 缺失。合成原点和旋转，将值 ≥65 的栅格中心投到全局系，填 occupied_cells，不重采样 |
| /perception/obstacles | 4511–4592 | 从预测对象取字符串 ID、位姿、航向、二维速度模、矩形四角及预测点。预测序列空标为静态。LD 动态适配另读原始对象 |

前六路在非到达控制周期内发布，后两路由传感器回调独立发布。4332–4352 在 route_mutex_ 内转换并发布路径、路宽、地图元素，3096 提前避开 decider_mutex_。大地图下应分别测转换、发布、等待锁和等待 LP 所耗时间。

**可复核的宽度差异。** 以宽度 3.5 m、左右附加车道数均 0 的正常城区边为例，GP 按左右各 1.75 m 投影。map_parser.cpp:443–445 与 MB:1457–1460 将两个 0 写入非空数组。MB:4041–4055 以宽度乘车道数且要求左右计数和大于 0，所以路宽与地图元素会走无效分支。road_width_conversion_test.cpp:156–158 也明确拒绝双零。两个上下文默认都不强制必需。这里可以静态推导标志，实际场景中仍应记录两路 valid、failure_reason、窄道输出和所用边。

### 6. local_decision 的一次求值

[节点](../../../算法/P1/src/local_decision/src/local_decision_node.cpp#L663) 负责配置、订阅缓存、组帧、发布和可视化。[引擎](../../../算法/P1/src/local_decision/src/local_decision_engine.cpp#L330) 将本次输入加工为 DecisionContext，再构造决策帧、场景状态和调试输出。默认 [local_decision.yaml](../../../算法/P1/src/local_decision/config/local_decision.yaml) 配置 10 Hz、dynamic_decision.enabled=true、force_all_scenes=false、authoritative_obstacle_behavior=true。

#### 6.1 输入与规则链

- 节点 802–919 按节点时钟查接收年龄，负值无效。车辆 0.5 秒、全局路径必须收到但超时 0 表示无上限、必需障碍图 0.5 秒。道路宽度 1 秒、地图元素 0、环境 2 秒、对象与 LP 状态 0.5 秒，均非默认必需。PlanningInput 的场景有效性同时查接收时间和消息戳 0.5 秒。收到内容无效的栅格与没有收到栅格是两种状态。
- 1057–1122 组帧失败发 decision_valid=false、need_stop=true、零目标和约束，并更新 /local_decision/local_scene_status、/local_decision/debug_output、清除旧标记。引擎 606–629 对已经收到但路径无效的情况允许继续，由匹配与恢复逻辑表达。
- 各子模块按下表顺序运行。引擎 489–567 最终可能重新构造行为，因此调试中的原始行为不能当作最终授权。

| 子模块 | 当前功能与状态 |
|---|---|
| route_matcher.cpp:10–106 | 全局最近离散点匹配，提取 matched_s 前 20 m、后 3 m 的参考点，区分匹配有效与是否在路径上。自交和并行路应测跳段 |
| obstacle_analyzer.cpp:35–280 | 障碍投影、相对纵横距、预测最小距离、参考阻塞及侧向占用，按距离和 TTC 分级评分。高/中风险距离 5/10 m，时间 3/6 s |
| narrow_passage_detector.cpp:1520–4342 | 生成几何通道、稳定场景及候选中心线，详见 6.3 |
| scene_recognizer.cpp:18–185、lane_change_scene_recognizer.cpp | 主场景优先级为阻塞 100、固定路口 90、窄道 80、绕障 70、变道 60、跟车 50、巡航 10。保留次场景。变道查侧向空间、边界许可及前后间隙，默认 1.2/8/5 m，先左后右 |
| behavior_selector.cpp:13–320 | 按主场景选择巡航、窄道、跟车、避障、变道、路口或停车。环境调整后做切换确认，保持 3 帧，优先级 80 等旁路条件另判 |
| obstacle_decider.cpp:14–107、scene_fusion_policy.cpp:13–125 | 按 ID 关联风险，区分阻塞、跟随、让行和忽略。融合先处理紧急与已有停车，再看换道和让行。保留原始、融合、最终行为便于追责 |
| local_decision_engine.cpp:15–131、481–565 | 几何调速看未来 6 m 曲率、道路、窄道、occupied_regions。规则分支先调一次，权威动态结果重建后再调。已要求停车直接返回。风险下原速度接近零时可能被赋予几何目标速度，须单测零速跟车 |
| constraint_builder.cpp:13–144 | 默认上限 1.0，窄道 0.4、绕障 0.6、路口 0.5 m/s，并按天气限制跨参考线和速度。发布约束并不证明 LP 逐字段采用 |
| failure_monitor.cpp:10–115 | 统计连续失败与首错时刻，5 次或 3 秒达到持续失败。匹配失败、持续失败、无可用轨迹或窄道主场景不可通行置 recovery_required。MB 缓存该状态，未见直接触发重规划 |
| ros_msg_converter.cpp:23–41、其余双向转换 | 内部巡航、窄道通过、路口通过映射 KEEP，重规划请求映射 STOP，变道和避障映射 OVERTAKE。场景编号 2 指窄道，行为编号 2 指 FOLLOW，不能混用 |

#### 6.2 动态目标与指令有效性

1. [ROS 适配](../../../算法/P1/src/local_decision/src/dynamic_decision_ros_adapter.cpp#L901) 901–1090 缓存车辆、LP 预览、原始预测目标。接口 dynamic_decision_interface.cpp:179–338 检查新鲜度（各 0.5 秒）、map 帧、时间戳、方向和挡位、车身尺寸、有限数和轨迹退化。空预测序列被视为静态，动态预测按数组下标乘 0.1 秒赋时，速度和方向从预测点拟合。MB 对象桥中保留的速度另用于 FOLLOW 上限。
2. [计算内核](../../../算法/P1/src/local_decision/src/dynamic_decision.cpp#L1230) 使用接收结构化输入的 decide 重载。不要将 414 起的旧快照兼容入口与它混用。756–1001 对预测点做跳变过滤、尾段拟合与位置估计。最少 3 点，拟合窗口 1 秒，RMSE 上限 0.5。用实速与预览首点速度绝对值的较大者预测。若不超过 0.1 m/s，按 1 m/s² 起步到 2 m/s 的假设推进。该速度用于预测。P1 请求 10 秒、步长 0.2 秒，越过预览终点可提前结束。
3. 1551–1570 静态目标在走廊外或完全在后方时跳过。其余净距小于 3 m 选 STOP，否则 OVERTAKE。1597–1724 非同向预测冲突选 STOP。同向先看走廊内近距跟车，跟车阈值为 clamp(2 × 实速, 0.6, 2.5) m。再看冲突且净距至少 3 m、速差至少 1 m/s 的超越条件，再判走廊外汇入停车和其余追近跟随。1012–1066 多目标按 STOP、FOLLOW、OVERTAKE、KEEP 排序，同级非 KEEP 取较小包络净距。
4. 引擎 200–305 对 STOP 立即生效，恢复时连续有效非停车结果累计至 3 次才释放。保持时更新来源轨迹戳，跳过评估不等价于清零。权威模式以 0.5 m/s 中性行为重新构建，规则障碍停车不会自动保留，严重天气单独覆盖。FOLLOW 关联实测速度取上界。最终要继续查 LP 是否接受来源，以及点速是否实际受限。

| 发生条件 | LD 给出的信息 | LP 解释 |
|---|---|---|
| 必需输入未就绪 | 无效帧，停车意图、目标零速 | 更新无效缓存。不能单凭 need_stop 推断执行停车 |
| 检出窄道、地图场景不可用或地图窄道 | 默认跳过动态，保留规则信息，动态有效位为假 | 窄道信息仍可独立使用 |
| 已调用动态评估但失败 | 权威模式构造有效 STOP 并记稳定停车 | 来源戳若无法在预览缓存中找到，仍不予执行 |
| 正常动态评估 | 行为、序号、来源戳、目标 ID、速度、是否许可绕障 | 由第 7 节校验并在路径和轨迹两个阶段各消费一次 |

#### 6.3 窄道检测、参考线与历史

- [检测器](../../../算法/P1/src/local_decision/src/narrow_passage_detector.cpp#L1520) 先核对路径 ID、参考锚点漂移和几何，处理历史。732–1017 沿参考线建切片并提取窄区段。前视 20 m、间隔 0.2 m、横向搜索 5 m，侧向安全余量 0.05 m。150–394 处理占用区域或格点、车辆自身过滤及障碍佐证。与引擎几何调速只遍历区域有差别。
- 1850–2688 投影占用、聚合边界、跨稀疏间隙连接并构造分类宽度。2688–3300 选择前方有效通道并结合已锁定历史，判断几何通行性。1178–1269 的时间滤波正常进入累计 3 帧，暂缺可保留候选，未确认连续缺失超过 5 帧清历史，确认后连续 5 帧退出。不可通行可当帧抢占。
- 3464–3516 入口超过 7 m、缺起点或门、入口观察不足 3 次、连接短于 0.2 m 等情况可仅发属性。5 m 是建议连接长度。中心线用历史重投影、受约束横向平滑、几何投影和局部曲率检查（405–681、3825–4259）。候选失败再判历史能否覆盖，不能据 passable 推断 entry_path_ready。
- 1460 处有 ApplyKinematicDebounce，当前 Detect 中未看到调用。4100 设置 kinematic_passable=true。静态侵入阻断字段在 LP 有判断，当前 LD 未找到对应主动置位。此类分支用注入帧验证消费端。完整链要分开记录检测、入口就绪、参考被采纳、实际通过四件事。

### 7. local_path_planner 从曲线到轨迹

主要行号指 [local_path_planner.cpp](../../../算法/P1/src/local_path_planner/src/local_path_planner.cpp#L8782)。335–359 的 Nav2 接口是占位。当前入口是 onPlanningInput 和 onDeciderOutput，后者调用 7665 的五参数重载。2607 的另一个重载、11165 起的模拟上游和 11347 的模拟传感器都不能当默认实现。两个 debug_enable 均为 0。

#### 7.1 路径与输入状态

- 1437–1555 手自动切换更新接管等待并重置绕障。1571–1815 处理点云、轮廓、停车距离、底盘、里程计、定位和栅格。里程计速度按旧 0.3、新 0.7 滤波。LP 栅格按宽高、分辨率、原点 XY 管理缓存，只将值 100 当占用，非 base_link 告警仍接收。时间用接收时刻，新计划也重置 gridmap_time_。8091–8115 超过 1 秒降级，超过 5 秒报 14。1816–1881 另有雨量、风险和紧停输入。
- 8782–8864 取接口锁，处理 NORMAL、PAUSE、CANCEL。携带非空曲线时才 setPlan。1898–2194 先清工作路径再校验，直线需两端点，普通点列至少三点、足够朝向、曲率和速度等长。失败且无路径则在 8844–8849 提前返回，不发送局部结果。空点列直接跳过 setPlan，须与非空坏曲线分测。
- 普通计划以末端切向构造目标，基线前移 0.03 m，按 0.05 m 追加约 8 m 延长段。保存 route_global_plan_ 原路线、static_global_plan_ 当前静态参考、global_plan_ 工作路径以及相应速度数据。重置窄道、动态、绕障、策略和到达状态，清计算有效位。respawn 在 2111 提前返回，复位范围不同。setLimit 从曲线取约束，3 转前进 1、2 转倒车 2，其他编码可能沿用旧状态。setGlobalLimit 逐帧更新障碍等信息。
- movebase_interface_mutex_ 串行保护两个输入回调及预览路径读取，reached_flags_mutex_ 保护到达位，narrow_mutex_ 与 dynamic_decision_mutex_ 分开保护决策缓存。拆分前必须记录获取顺序、复制时点和清缓存操作。

#### 7.2 预览、绕障和碰撞

- 9308–9604 的预览窗口保留后方 2 m，不足时从起点沿切线补，前方默认 15+2 m。用量化到毫米的 XY 几何摘要更新路径版本，保留最近 32 个发布戳与版本。9322–9441 无效帧直接替换缓存，较小序号忽略，未知戳、负年龄、超过 0.5 秒、旧版本失效。取快照时再查接收年龄和路径版本。失效 FOLLOW 速度在来源有效时转 STOP。9696–9785 两适配器默认复用同一订阅。
- 8895–9006 有效 KEEP 或 OVERTAKE 且允许绕障，才放开原始路径修改。STOP 跳过生成。FOLLOW 只做禁止改路径的检查，原规划失败或试图改路则制动，否则限制计划速度。动态缺失时若尝试改路径，按 stop_without_decision / stop_on_timeout 保持。无效动态帧本身不会在轨迹阶段无条件清掉基础目标。
- 7489–7628 的 pathDecider 还要求 obstype=1 且上次指令和实际速度绝对值均值 ≤0.9 m/s。默认城区边为 0，所以 OVERTAKE 只是许可。普通非绕障路线仍检查障碍。规划结果 plan_status=0 表示正常、1 表示制动。
- 4142–4464 处理全局和旋转路径障碍。4858–4928 结合 [offset_transition.hpp](../../../算法/P1/src/local_path_planner/include/local_path_planner/offset_transition.hpp) 的弧长五次过渡，尝试至多 6 个连接起点，核车道边界和 tan(最大转角)/轴距曲率限值。5705–5972 用 OpenCV 足迹与占用图求交。5982–7293 检查终点、历史偏移、回原路、左右候选与连接。7808–7830 区分阻断 4、过短 100。普通与窄道足迹外扩不同，非绕障窄道分支 7591–7599 将左右检测宽度各设为 chassis_width_min_ 的一半，需按相同车体和栅格复核。
- 辅助源按职责分开。object_collision.cpp 管理足迹、变换及碰撞索引，transform_global_plan.cpp 处理位置变换和裁剪，hermite_curve.cpp 提供插值，strategy.cpp 管理横向偏差 PID 状态，debug.cpp 与 rolling_log.cpp 负责观测和日志。是否经过某辅助函数应按当前调用链判断。

#### 7.3 窄道参考与动态限速

1. 10532–10644 先检查控制到达与空计划，缓存基础目标。有效 STOP 置 stop 和零速，FOLLOW 取非负基础速度与跟随速度最小值。无效动态帧保留基础决策。随后调用窄道适配，失败可再次置 stop。
2. 10258–10528 检查接收时间、map 帧和是否允许倒车。已激活且超时按默认设置停车。不可通行、几何或运动学不通过、要求停止、静态侵入阻断均可触发 HOLD_STOP。可通行但无中心线时允许保留参考，只有一个点时拒绝。最大车线距离 0.8 m，航向差 0.52 rad。激活确认 2 个计算周期，并不保证对应两条独立消息。
3. 9786–10142 进行单调投影、过渡拼接、航向和曲率重建。10144–10257 从速度基线施加正值推荐速度和有效安全速度限制。离开时先释放限速，经过融合段末端再确认 5 个周期后恢复。10048–10075 的退出曲率 0.5 与过渡 1 m 相关检查需要区分日志告警与拒绝条件。

#### 7.4 速度计算、发布和反馈

- [velocity_set.cpp](../../../算法/P1/src/local_path_planner/src/velocity_set.cpp#L158) 35–193 对起步、曲率、末端与双向加速度施加限制，549–655 结合障碍距离、停止、恢复延时及加减速保护。LP:1282 将 cfg_max_deacc 至少设为 6.0，1303 用于停车减速度，YAML 中的 0.1 不能直接当最终值。357–383 的一条限速路径只对正目标速度生效，最多处理 200 点。零速 FOLLOW 和明确 STOP 需要不同测试。
- 7665–8755 处理计算状态、路径与定位、障碍、偏差、栅格时间、紧停及越界。计算得到的临时 VehicleControl 不直接驱动仿真车。10656–10702 锁存 compute_success、错误、时间和递增序号，失败无错误码时补 100。取消、暂停、接管等待、计算失败发布零速，其余发布普通轨迹。
- 10733–11006 发布窗口按前向障碍距离 / 分辨率取点，至少 10 点再裁到路径长度，倒车仍用前向发布范围。当前索引接近终点 5 个采样点以内且全路径最近点越过延长起点至少 2 点时判为过冲，从终点附近取约 8 m 零速点。点速取 global_velocity，缺项回退 last_speed_set，倒车限幅取负。预览在 9587 显式关闭停车位对点速的覆盖，普通控制轨迹保留该覆盖。两种对外发布都填 map、方向、底盘、ACCURATE_PARKING=2 和 goal_pose_。急停位与任务命令分开。CANCEL 输入重置发送标记，下一次零速发布带 CANCEL_TASK，PAUSE 可逐次携带。
- 9033–9066 发布 PLANNING_STAGE=0，带局部路径、障碍、到达和上次计算有效位。11008–11026 发布 CONTROL_STAGE=1，重点为计算快照。8756–8775 反馈 ARRIVE_DEST=2 设置 control_reached_ 与 goal_reached_，之后跳过轨迹计算并通过下一次规划结果反馈到达。ROTATION_DONE=1 仅记录，TASK_CANCELED=9 清取消状态。

### 8. 控制边界、健康与可观察证据

[控制节点](../../../算法/C1/src/c1_control/c1_control/tracker_node.py#L163) 100–177 按任务、场景代次和新段清状态。已收到 TaskContext 时取消以任务上下文为主，单靠 CANCEL_TASK 无法推断最终反馈。233–320 在授权、几何、里程计和轨迹新鲜度通过后只接受 map、ACKERMAN=0、前进=0、非负点速。LP 可以产生倒车轨迹，当前 C1 无此闭环能力。不得用同名常量跨层代值。

| 判据 | 可查证据 | 不能据此推出 |
|---|---|---|
| LP 计算成功 | PlanningResult 的 stage、compute_result_valid、compute_success、compute_stamp、compute_sequence | 轨迹一定非零、控制端已接收 |
| 请求停止 | 轨迹点速、estop_command、task_type、destination_info | 车辆已静止或 Action 已完成 |
| C1 到达 | 目标命令 2 下查距离 ≤0.15 m、航向差 ≤8°、最新车速绝对值 ≤0.005 m/s 持续至少 1 仿真秒、插值得到轨迹速度零、未被急停或任务指令拦下，反馈 2 | 不能套用命令 1 的终点 1 m 特例，也不能将中间段反馈当成整个任务完成 |
| C1 取消 | 进入取消分支且停稳后反馈 9 | 必然收到过带取消位的 LP 轨迹 |
| 导航结束 | Action 状态、finsh、S 的最终真值与目标对照 | 单凭状态心跳不能判定 |

[module_diagnostics](../../../算法/P1/src/module_diagnostics/diagnostic_source.cpp#L121) 提供 Source 和 Work，依次记录调用、阶段、条件、完成及异常退出。map_server、gp、move_base、decider、local_decision、local_planner 是六个逻辑来源，MB 进程上报两项。进程身份、启动和场景信息来自系统与 ET7_SOURCE_*。62–120 限制历史为 256 条，121–190 处理卡滞、活动错误、证据丢失与恢复。恢复 OK 需至少 2 秒且 4 次良好快照，间隔超过 1.5 秒重置。MB 的 diagnostic_work_budget.hpp 把发现、响应、局部处理和周期观测预算设成 2.5、10.5、2、1.5 秒，勿替换业务超时。communication_msgs 的 HeartBeat 与 GlobalPlannerFault 是另一套观测接口。carla_sim_msgs 的 diagnostic_source.hpp 是兼容包含，实际健康发布类型来自 module_diagnostics。


### 9. 全部包与接口索引

按 `git ls-files 算法/P1` 统计 533 个跟踪文件，含根目录 3 个，src 下 30 个带 package.xml 的包。按文件后缀计 165 个 msg、22 个 srv、1 个 action。计数包含兼容、测试及资源文件。点击包名打开其构建定义，展开下方条目可逐项核对接口。

| 包 | 文件数 | 接口数 | 职责与实际使用范围 |
|---|---:|---:|---|
| [p1_planning](../../../算法/P1/src/p1_planning/CMakeLists.txt) | 4 | 0 | 发布和启动入口。只有构建、配置及启动定义，负责参数覆盖与重映射 |
| [route_map_server](../../../算法/P1/src/route_map_server/CMakeLists.txt) | 20 | 0 | 地图解析、文件变更、取图服务和周期图消息 |
| [route_planner](../../../算法/P1/src/route_planner/CMakeLists.txt) | 55 | 0 | ROS 入口、配置和转换、GP 核心库、路线与排序服务、诊断及独立打包 |
| [move_base](../../../算法/P1/src/move_base/CMakeLists.txt) | 26 | 0 | Action、状态与中断、路径加工、任务循环、内部决策器调用、LD 桥 |
| [local_decision](../../../算法/P1/src/local_decision/CMakeLists.txt) | 59 | 0 | 规则链、动态预测、窄道、消息转换、调试可视化及专用仿真工具 |
| [local_path_planner](../../../算法/P1/src/local_path_planner/CMakeLists.txt) | 36 | 0 | 规划与决策回调、碰撞与绕障、窄道参考、速度曲线、轨迹和回执 |
| [decider](../../../算法/P1/src/decider/CMakeLists.txt) | 21 | 0 | MB 内嵌规则库，场景分派与基础目标点、速度、制动标志 |
| [geo_lib](../../../算法/P1/src/geo_lib/CMakeLists.txt) | 25 | 0 | 共享几何与曲线库，另含地图样例、launch 和 RViz 配置 |
| [planning_fault](../../../算法/P1/src/planning_fault/CMakeLists.txt) | 5 | 0 | 规划错误枚举、来源、附带信息与字符串格式化 |
| [module_diagnostics](../../../算法/P1/src/module_diagnostics/CMakeLists.txt) | 7 | 2 | 健康源共享库、事件跟踪及实际诊断消息 |
| [carla_sim_msgs](../../../算法/P1/src/carla_sim_msgs/CMakeLists.txt) | 39 | 34 | 兼容诊断头、序列化读取辅助及仿真接口。类型涵盖控制租约、模拟状态和场景服务，不表示启动 CARLA |
| [communication_msgs](../../../算法/P1/src/communication_msgs/CMakeLists.txt) | 12 | 3 | 心跳、错误状态、全局规划故障及状态缓存工具 |
| [move_base_msgs](../../../算法/P1/src/move_base_msgs/CMakeLists.txt) | 15 | 10 | MB 的 MoveBase Action，另含巡检和增删点类接口 |
| [route_map_srvs](../../../算法/P1/src/route_map_srvs/CMakeLists.txt) | 7 | 3 | 取图服务，另有动态区域、静态障碍服务定义 |
| [sta_nav_srvs](../../../算法/P1/src/sta_nav_srvs/CMakeLists.txt) | 7 | 3 | 路线规划、排序、自由路径服务定义。注意 /callfreepath 客户端实际类型 |
| [sta_nav_msgs](../../../算法/P1/src/sta_nav_msgs/CMakeLists.txt) | 15 | 11 | 业务图、边、节点、任务、路线、执行曲线和控制路径 |
| [sta_common_msgs](../../../算法/P1/src/sta_common_msgs/CMakeLists.txt) | 9 | 5 | 导航限制、点限制与自定义键值，另有同名基础几何消息 |
| [sta_graph_msgs](../../../算法/P1/src/sta_graph_msgs/CMakeLists.txt) | 7 | 3 | 另一组图接口。当前 /json_route_map 使用 sta_nav_msgs，勿因同名互换 |
| [sta_control_msgs](../../../算法/P1/src/sta_control_msgs/CMakeLists.txt) | 12 | 8 | 内部车辆控制和车态等类型。仿真执行命令由 C 端发出 |
| [sta_ui_msgs](../../../算法/P1/src/sta_ui_msgs/CMakeLists.txt) | 5 | 1 | MB 状态线程的车辆状态，区别于 LD 车辆输入 |
| [ld_decider_msgs](../../../算法/P1/src/ld_decider_msgs/CMakeLists.txt) | 9 | 5 | MB 与 LP 的两阶段协议、任务命令、基础场景 |
| [ld_local_decision_output_msgs](../../../算法/P1/src/ld_local_decision_output_msgs/CMakeLists.txt) | 45 | 43 | LD 桥、上下文、场景、障碍物、行为、约束和调试结构 |
| [ld_planning_msgs](../../../算法/P1/src/ld_planning_msgs/CMakeLists.txt) | 16 | 12 | LP 预览与对外轨迹、方向、底盘、停车与任务标志 |
| [ld_control_feedback_msgs](../../../算法/P1/src/ld_control_feedback_msgs/CMakeLists.txt) | 6 | 1 | C 返回 LP 的控制反馈。消息本身无任务号或段号 |
| [ld_logger_msgs](../../../算法/P1/src/ld_logger_msgs/CMakeLists.txt) | 5 | 1 | GP 日志消息 |
| [ld_sensor_msgs](../../../算法/P1/src/ld_sensor_msgs/CMakeLists.txt) | 9 | 5 | LP 降雨等传感接口，另含气体、温度等定义 |
| [location_msgs](../../../算法/P1/src/location_msgs/CMakeLists.txt) | 6 | 2 | LP 位姿及融合消息，S 使用 Location |
| [perception_fuse_msgs](../../../算法/P1/src/perception_fuse_msgs/CMakeLists.txt) | 22 | 18 | 预测目标及其几何、点列和传感器相关类型。MB 与 LD 两条路径消费 |
| [vcu_msgs](../../../算法/P1/src/vcu_msgs/CMakeLists.txt) | 10 | 6 | 底盘状态、命令和复位类型。默认 S 向 LP 提供 ChassisInfo |
| [en_control_msgs](../../../算法/P1/src/en_control_msgs/CMakeLists.txt) | 16 | 12 | 另一套巡检、地图切换和车辆指令接口，未见默认五节点直接读写该包消息 |

<details>
<summary>全部接口定义（按所属包查看字段、枚举、请求和响应）</summary>

**module_diagnostics**　[DiagnosticIssue](../../../算法/P1/src/module_diagnostics/msg/DiagnosticIssue.msg)、[ModuleHealth](../../../算法/P1/src/module_diagnostics/msg/ModuleHealth.msg)

**carla_sim_msgs**　[AppliedControl](../../../算法/P1/src/carla_sim_msgs/msg/AppliedControl.msg)、[CollisionEvent](../../../算法/P1/src/carla_sim_msgs/msg/CollisionEvent.msg)、[ControlCommand](../../../算法/P1/src/carla_sim_msgs/msg/ControlCommand.msg)、[ControlLease](../../../算法/P1/src/carla_sim_msgs/msg/ControlLease.msg)、[DiagnosticIssue](../../../算法/P1/src/carla_sim_msgs/msg/DiagnosticIssue.msg)、[ModuleHealth](../../../算法/P1/src/carla_sim_msgs/msg/ModuleHealth.msg)、[ModuleLaunchIdentity](../../../算法/P1/src/carla_sim_msgs/msg/ModuleLaunchIdentity.msg)、[ModuleLaunchIdentityArray](../../../算法/P1/src/carla_sim_msgs/msg/ModuleLaunchIdentityArray.msg)、[MotionConfig](../../../算法/P1/src/carla_sim_msgs/msg/MotionConfig.msg)、[MotionState](../../../算法/P1/src/carla_sim_msgs/msg/MotionState.msg)、[MotionStateArray](../../../算法/P1/src/carla_sim_msgs/msg/MotionStateArray.msg)、[ObstacleState](../../../算法/P1/src/carla_sim_msgs/msg/ObstacleState.msg)、[ObstacleStateArray](../../../算法/P1/src/carla_sim_msgs/msg/ObstacleStateArray.msg)、[OperationStatus](../../../算法/P1/src/carla_sim_msgs/msg/OperationStatus.msg)、[RoadSegmentConfig](../../../算法/P1/src/carla_sim_msgs/msg/RoadSegmentConfig.msg)、[SimStatus](../../../算法/P1/src/carla_sim_msgs/msg/SimStatus.msg)、[TaskContext](../../../算法/P1/src/carla_sim_msgs/msg/TaskContext.msg)、[VehicleGeometry](../../../算法/P1/src/carla_sim_msgs/msg/VehicleGeometry.msg)、[ApplyRoadConfiguration](../../../算法/P1/src/carla_sim_msgs/srv/ApplyRoadConfiguration.srv)、[CancelTask](../../../算法/P1/src/carla_sim_msgs/srv/CancelTask.srv)、[ConfigureMotion](../../../算法/P1/src/carla_sim_msgs/srv/ConfigureMotion.srv)、[ControlMotion](../../../算法/P1/src/carla_sim_msgs/srv/ControlMotion.srv)、[DeleteObstacle](../../../算法/P1/src/carla_sim_msgs/srv/DeleteObstacle.srv)、[GetRoadConfiguration](../../../算法/P1/src/carla_sim_msgs/srv/GetRoadConfiguration.srv)、[ImportMap](../../../算法/P1/src/carla_sim_msgs/srv/ImportMap.srv)、[LoadScene](../../../算法/P1/src/carla_sim_msgs/srv/LoadScene.srv)、[PrepareTaskRecording](../../../算法/P1/src/carla_sim_msgs/srv/PrepareTaskRecording.srv)、[PreviewRoadConfiguration](../../../算法/P1/src/carla_sim_msgs/srv/PreviewRoadConfiguration.srv)、[ResetScene](../../../算法/P1/src/carla_sim_msgs/srv/ResetScene.srv)、[SaveScene](../../../算法/P1/src/carla_sim_msgs/srv/SaveScene.srv)、[SetGoal](../../../算法/P1/src/carla_sim_msgs/srv/SetGoal.srv)、[SetInitialPose](../../../算法/P1/src/carla_sim_msgs/srv/SetInitialPose.srv)、[StartTask](../../../算法/P1/src/carla_sim_msgs/srv/StartTask.srv)、[UpsertObstacle](../../../算法/P1/src/carla_sim_msgs/srv/UpsertObstacle.srv)

**communication_msgs**　[ErrorState](../../../算法/P1/src/communication_msgs/msg/ErrorState.msg)、[GlobalPlannerFault](../../../算法/P1/src/communication_msgs/msg/GlobalPlannerFault.msg)、[HeartBeat](../../../算法/P1/src/communication_msgs/msg/HeartBeat.msg)

**move_base_msgs**　[MoveBase](../../../算法/P1/src/move_base_msgs/action/MoveBase.action)、[AddPoint](../../../算法/P1/src/move_base_msgs/msg/AddPoint.msg)、[AddPointReturn](../../../算法/P1/src/move_base_msgs/msg/AddPointReturn.msg)、[ArriveCrossing](../../../算法/P1/src/move_base_msgs/msg/ArriveCrossing.msg)、[ArriveNode](../../../算法/P1/src/move_base_msgs/msg/ArriveNode.msg)、[DeletePoint](../../../算法/P1/src/move_base_msgs/msg/DeletePoint.msg)、[EditPoint](../../../算法/P1/src/move_base_msgs/msg/EditPoint.msg)、[PatrolPathPlan](../../../算法/P1/src/move_base_msgs/msg/PatrolPathPlan.msg)、[PatrolPathPlanReturn](../../../算法/P1/src/move_base_msgs/msg/PatrolPathPlanReturn.msg)、[VehicleControl](../../../算法/P1/src/move_base_msgs/msg/VehicleControl.msg)

**route_map_srvs**　[GetDynamicArea](../../../算法/P1/src/route_map_srvs/srv/GetDynamicArea.srv)、[GetRouteMap](../../../算法/P1/src/route_map_srvs/srv/GetRouteMap.srv)、[GetStaticObs](../../../算法/P1/src/route_map_srvs/srv/GetStaticObs.srv)

**sta_nav_srvs**　[GetFreePath](../../../算法/P1/src/sta_nav_srvs/srv/GetFreePath.srv)、[GetRoutePath](../../../算法/P1/src/sta_nav_srvs/srv/GetRoutePath.srv)、[GetTspPath](../../../算法/P1/src/sta_nav_srvs/srv/GetTspPath.srv)

**sta_nav_msgs**　[Area](../../../算法/P1/src/sta_nav_msgs/msg/Area.msg)、[AskPath](../../../算法/P1/src/sta_nav_msgs/msg/AskPath.msg)、[ControlPath](../../../算法/P1/src/sta_nav_msgs/msg/ControlPath.msg)、[Curve](../../../算法/P1/src/sta_nav_msgs/msg/Curve.msg)、[Edge](../../../算法/P1/src/sta_nav_msgs/msg/Edge.msg)、[GeometryGraph](../../../算法/P1/src/sta_nav_msgs/msg/GeometryGraph.msg)、[Node](../../../算法/P1/src/sta_nav_msgs/msg/Node.msg)、[Path](../../../算法/P1/src/sta_nav_msgs/msg/Path.msg)、[RoutePath](../../../算法/P1/src/sta_nav_msgs/msg/RoutePath.msg)、[SelfDefine](../../../算法/P1/src/sta_nav_msgs/msg/SelfDefine.msg)、[Task](../../../算法/P1/src/sta_nav_msgs/msg/Task.msg)

**sta_common_msgs**　[Curve](../../../算法/P1/src/sta_common_msgs/msg/Curve.msg)、[NavLimit](../../../算法/P1/src/sta_common_msgs/msg/NavLimit.msg)、[Node](../../../算法/P1/src/sta_common_msgs/msg/Node.msg)、[PointLimit](../../../算法/P1/src/sta_common_msgs/msg/PointLimit.msg)、[SelfDefine](../../../算法/P1/src/sta_common_msgs/msg/SelfDefine.msg)

**sta_graph_msgs**　[Edge](../../../算法/P1/src/sta_graph_msgs/msg/Edge.msg)、[GeometryGraph](../../../算法/P1/src/sta_graph_msgs/msg/GeometryGraph.msg)、[Path](../../../算法/P1/src/sta_graph_msgs/msg/Path.msg)

**sta_control_msgs**　[BatteryInfo](../../../算法/P1/src/sta_control_msgs/msg/BatteryInfo.msg)、[ControlInfo](../../../算法/P1/src/sta_control_msgs/msg/ControlInfo.msg)、[LocationInfo](../../../算法/P1/src/sta_control_msgs/msg/LocationInfo.msg)、[PeripheralControl](../../../算法/P1/src/sta_control_msgs/msg/PeripheralControl.msg)、[SprayControl](../../../算法/P1/src/sta_control_msgs/msg/SprayControl.msg)、[VehicleControl](../../../算法/P1/src/sta_control_msgs/msg/VehicleControl.msg)、[VehicleInfo](../../../算法/P1/src/sta_control_msgs/msg/VehicleInfo.msg)、[WarningInfo](../../../算法/P1/src/sta_control_msgs/msg/WarningInfo.msg)

**sta_ui_msgs**　[VehicleState](../../../算法/P1/src/sta_ui_msgs/msg/VehicleState.msg)

**ld_decider_msgs**　[DeciderOutput](../../../算法/P1/src/ld_decider_msgs/msg/DeciderOutput.msg)、[DeciderScene](../../../算法/P1/src/ld_decider_msgs/msg/DeciderScene.msg)、[PlanningInput](../../../算法/P1/src/ld_decider_msgs/msg/PlanningInput.msg)、[PlanningResult](../../../算法/P1/src/ld_decider_msgs/msg/PlanningResult.msg)、[UserTaskType](../../../算法/P1/src/ld_decider_msgs/msg/UserTaskType.msg)

**ld_local_decision_output_msgs**　[BehaviorDecisionMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/BehaviorDecisionMsg.msg)、[ConflictZoneElementMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ConflictZoneElementMsg.msg)、[EnvironmentContextMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/EnvironmentContextMsg.msg)、[EnvironmentRiskInfoMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/EnvironmentRiskInfoMsg.msg)、[FollowingSceneInfoMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/FollowingSceneInfoMsg.msg)、[ForbiddenAreaElementMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ForbiddenAreaElementMsg.msg)、[GlobalPathMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/GlobalPathMsg.msg)、[GlobalPathSummaryMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/GlobalPathSummaryMsg.msg)、[HeaderMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/HeaderMsg.msg)、[IntersectionElementMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/IntersectionElementMsg.msg)、[IntersectionSceneInfoMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/IntersectionSceneInfoMsg.msg)、[LaneBoundaryElementMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/LaneBoundaryElementMsg.msg)、[LaneChangeSceneInfoMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/LaneChangeSceneInfoMsg.msg)、[LineStringMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/LineStringMsg.msg)、[LocalDecisionDebugOutputMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/LocalDecisionDebugOutputMsg.msg)、[LocalDecisionFrameMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/LocalDecisionFrameMsg.msg)、[LocalPlannerStatusMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/LocalPlannerStatusMsg.msg)、[LocalRouteContextMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/LocalRouteContextMsg.msg)、[LocalSceneStatusMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/LocalSceneStatusMsg.msg)、[MapElementContextMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/MapElementContextMsg.msg)、[NarrowPassageElementMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/NarrowPassageElementMsg.msg)、[NarrowPassageInfoMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/NarrowPassageInfoMsg.msg)、[ObstacleAnalysisMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleAnalysisMsg.msg)、[ObstacleDecisionListMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleDecisionListMsg.msg)、[ObstacleDecisionMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleDecisionMsg.msg)、[ObstacleInfoArrayMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleInfoArrayMsg.msg)、[ObstacleInfoMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleInfoMsg.msg)、[ObstacleMapCellMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleMapCellMsg.msg)、[ObstacleMapContextMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleMapContextMsg.msg)、[ObstacleMapRegionMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleMapRegionMsg.msg)、[ObstacleRiskInfoMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleRiskInfoMsg.msg)、[ObstacleSceneInfoMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/ObstacleSceneInfoMsg.msg)、[PathPointMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/PathPointMsg.msg)、[PlannerConstraintMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/PlannerConstraintMsg.msg)、[PolygonMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/PolygonMsg.msg)、[PoseMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/PoseMsg.msg)、[PredictedTrajectoryMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/PredictedTrajectoryMsg.msg)、[RoadBoundaryElementMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/RoadBoundaryElementMsg.msg)、[RoadWidthContextMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/RoadWidthContextMsg.msg)、[SceneRecognitionMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/SceneRecognitionMsg.msg)、[SpeedLimitElementMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/SpeedLimitElementMsg.msg)、[StopLineElementMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/StopLineElementMsg.msg)、[VehicleStateMsg](../../../算法/P1/src/ld_local_decision_output_msgs/msg/VehicleStateMsg.msg)

**ld_planning_msgs**　[ChassisType](../../../算法/P1/src/ld_planning_msgs/msg/ChassisType.msg)、[DestinationInfo](../../../算法/P1/src/ld_planning_msgs/msg/DestinationInfo.msg)、[EStopCommand](../../../算法/P1/src/ld_planning_msgs/msg/EStopCommand.msg)、[ErrorCode](../../../算法/P1/src/ld_planning_msgs/msg/ErrorCode.msg)、[Rotation](../../../算法/P1/src/ld_planning_msgs/msg/Rotation.msg)、[RotationPoint](../../../算法/P1/src/ld_planning_msgs/msg/RotationPoint.msg)、[RunDirectionType](../../../算法/P1/src/ld_planning_msgs/msg/RunDirectionType.msg)、[TaskType](../../../算法/P1/src/ld_planning_msgs/msg/TaskType.msg)、[Trajectory](../../../算法/P1/src/ld_planning_msgs/msg/Trajectory.msg)、[TrajectoryInfos](../../../算法/P1/src/ld_planning_msgs/msg/TrajectoryInfos.msg)、[TrajectoryPoint](../../../算法/P1/src/ld_planning_msgs/msg/TrajectoryPoint.msg)、[VehicleType](../../../算法/P1/src/ld_planning_msgs/msg/VehicleType.msg)

**ld_control_feedback_msgs**　[ControlFeedback](../../../算法/P1/src/ld_control_feedback_msgs/msg/ControlFeedback.msg)

**ld_logger_msgs**　[MqttLogger](../../../算法/P1/src/ld_logger_msgs/msg/MqttLogger.msg)

**ld_sensor_msgs**　[Cliff](../../../算法/P1/src/ld_sensor_msgs/msg/Cliff.msg)、[Gas](../../../算法/P1/src/ld_sensor_msgs/msg/Gas.msg)、[InstantStop](../../../算法/P1/src/ld_sensor_msgs/msg/InstantStop.msg)、[RainGuage](../../../算法/P1/src/ld_sensor_msgs/msg/RainGuage.msg)、[Temperature](../../../算法/P1/src/ld_sensor_msgs/msg/Temperature.msg)

**location_msgs**　[Fusion](../../../算法/P1/src/location_msgs/msg/Fusion.msg)、[Location](../../../算法/P1/src/location_msgs/msg/Location.msg)

**perception_fuse_msgs**　[BoundingBox](../../../算法/P1/src/perception_fuse_msgs/msg/BoundingBox.msg)、[CameraDetections](../../../算法/P1/src/perception_fuse_msgs/msg/CameraDetections.msg)、[CameraInfo](../../../算法/P1/src/perception_fuse_msgs/msg/CameraInfo.msg)、[Centroids](../../../算法/P1/src/perception_fuse_msgs/msg/Centroids.msg)、[CloudCluster](../../../算法/P1/src/perception_fuse_msgs/msg/CloudCluster.msg)、[CloudClusterArray](../../../算法/P1/src/perception_fuse_msgs/msg/CloudClusterArray.msg)、[DTLane](../../../算法/P1/src/perception_fuse_msgs/msg/DTLane.msg)、[DetectedObject](../../../算法/P1/src/perception_fuse_msgs/msg/DetectedObject.msg)、[DetectedObjectArray](../../../算法/P1/src/perception_fuse_msgs/msg/DetectedObjectArray.msg)、[Detection2d](../../../算法/P1/src/perception_fuse_msgs/msg/Detection2d.msg)、[Detection3d](../../../算法/P1/src/perception_fuse_msgs/msg/Detection3d.msg)、[Lane](../../../算法/P1/src/perception_fuse_msgs/msg/Lane.msg)、[LaneArray](../../../算法/P1/src/perception_fuse_msgs/msg/LaneArray.msg)、[LidarDetections](../../../算法/P1/src/perception_fuse_msgs/msg/LidarDetections.msg)、[Object](../../../算法/P1/src/perception_fuse_msgs/msg/Object.msg)、[ObjectsInfo](../../../算法/P1/src/perception_fuse_msgs/msg/ObjectsInfo.msg)、[WayPoint](../../../算法/P1/src/perception_fuse_msgs/msg/WayPoint.msg)、[WayPointState](../../../算法/P1/src/perception_fuse_msgs/msg/WayPointState.msg)

**vcu_msgs**　[ChassisCmd](../../../算法/P1/src/vcu_msgs/msg/ChassisCmd.msg)、[ChassisInfo](../../../算法/P1/src/vcu_msgs/msg/ChassisInfo.msg)、[ChassisInfo2](../../../算法/P1/src/vcu_msgs/msg/ChassisInfo2.msg)、[ChassisInfo3](../../../算法/P1/src/vcu_msgs/msg/ChassisInfo3.msg)、[ChassisReset](../../../算法/P1/src/vcu_msgs/msg/ChassisReset.msg)、[State](../../../算法/P1/src/vcu_msgs/msg/State.msg)

**en_control_msgs**　[AddPoint](../../../算法/P1/src/en_control_msgs/msg/AddPoint.msg)、[AddPointReturn](../../../算法/P1/src/en_control_msgs/msg/AddPointReturn.msg)、[ArriveCrossing](../../../算法/P1/src/en_control_msgs/msg/ArriveCrossing.msg)、[ArriveGoal](../../../算法/P1/src/en_control_msgs/msg/ArriveGoal.msg)、[ArriveNode](../../../算法/P1/src/en_control_msgs/msg/ArriveNode.msg)、[Charge](../../../算法/P1/src/en_control_msgs/msg/Charge.msg)、[DeletePoint](../../../算法/P1/src/en_control_msgs/msg/DeletePoint.msg)、[EditPoint](../../../算法/P1/src/en_control_msgs/msg/EditPoint.msg)、[MapSwitch](../../../算法/P1/src/en_control_msgs/msg/MapSwitch.msg)、[PatrolPathPlan](../../../算法/P1/src/en_control_msgs/msg/PatrolPathPlan.msg)、[PatrolPathPlanReturn](../../../算法/P1/src/en_control_msgs/msg/PatrolPathPlanReturn.msg)、[VehicleControl](../../../算法/P1/src/en_control_msgs/msg/VehicleControl.msg)

</details>

### 10. 代码导航与测试入口

下面的符号是阅读定位点。每项显示函数名和定义起始行，同一名称有多个重载时保留多个行号。构建范围以各包 CMake 为准。展开条目同时提供辅助头文件、配置与测试的直达链接。

<details>
<summary>p1_planning　实现与启动文件 1 个，头文件 0 个</summary>

- [launch/planning.launch.py](../../../算法/P1/src/p1_planning/launch/planning.launch.py)（133 行）
  - _share 16，launch_nodes 20，generate_launch_description 126

**参数和构建配置**　[config/planning.yaml](../../../算法/P1/src/p1_planning/config/planning.yaml)

</details>

<details>
<summary>route_map_server　实现与启动文件 4 个，头文件 4 个</summary>

- [src/main.cpp](../../../算法/P1/src/route_map_server/src/main.cpp)（97 行）
  - SignalHandle 7，createDirectory 30，getCurrentDateStr 38，main 48
- [src/map_parser.cpp](../../../算法/P1/src/route_map_server/src/map_parser.cpp)（467 行）
  - parseFromFile 12，getIndexById 141，loadJsonPoint 160，loadJsonLine 202，loadJsonBezier 263，loadJsonArea 332，getWeightFactor 393
  - setNormalEdge 426
- [src/map_server.cpp](../../../算法/P1/src/route_map_server/src/map_server.cpp)（184 行）
  - MapServer 6，serverCallback 58，heartbeatLoop 95，getHeartbeatStatus 122，mapChangeCallback 135
- [src/route_map.cpp](../../../算法/P1/src/route_map_server/src/route_map.cpp)（107 行）
  - RouteMap 8，~RouteMap 38，getMapName 47，isLoaded 52，getError 57，checkFileChange 62

**头文件**　[include/map_parser.h](../../../算法/P1/src/route_map_server/include/map_parser.h)、[include/map_server.h](../../../算法/P1/src/route_map_server/include/map_server.h)、[include/route_map.h](../../../算法/P1/src/route_map_server/include/route_map.h)、[include/types.h](../../../算法/P1/src/route_map_server/include/types.h)

**测试、样例与工具**　[test.sh](../../../算法/P1/src/route_map_server/test.sh)、[test/generate_10m_map.py](../../../算法/P1/src/route_map_server/test/generate_10m_map.py)、[test/map1.json](../../../算法/P1/src/route_map_server/test/map1.json)、[test/map2.json](../../../算法/P1/src/route_map_server/test/map2.json)、[test/map3.txt](../../../算法/P1/src/route_map_server/test/map3.txt)、[test/map4.json](../../../算法/P1/src/route_map_server/test/map4.json)、[test/map_server_test.cpp](../../../算法/P1/src/route_map_server/test/map_server_test.cpp)、[test/route_map_test.cpp](../../../算法/P1/src/route_map_server/test/route_map_test.cpp)、[test/temp.json](../../../算法/P1/src/route_map_server/test/temp.json)

**配套文件**　[launch/route_map_server.xml](../../../算法/P1/src/route_map_server/launch/route_map_server.xml)

</details>

<details>
<summary>route_planner　实现与启动文件 13 个，头文件 19 个</summary>

- [core/src/dji.cpp](../../../算法/P1/src/route_planner/core/src/dji.cpp)（929 行）
  - emitAlgorithmLog 18，GraphSearch 27，Dijkstra 31/33，setMap 37，build 42，edgeDis 101，addedge 105/134
  - getYawFromQuaternion 121，normalizeAngle 128，vehicleStartYaw 221，vehicleEndYaw 228，findShortestPath 237/804，outDegree 316，inDegree 329
  - isTopologicallyReachable 343，findShortestPathResult 373，AckermannQueueState 478，recordBlockedAngle 487，findAckermannPathResult 508，minDistance 722，setPath 732
  - getSolution 758
- [core/src/plan_validation.cpp](../../../算法/P1/src/route_planner/core/src/plan_validation.cpp)（210 行）
  - finitePoint 13，finiteQuaternion 17，supportedDirect 22，fail 26，isFiniteRoutePose 34，filterBoundaryEdges 38，validateRouteMapImpl 49
  - validateRouteMap 202
- [core/src/planner.cpp](../../../算法/P1/src/route_planner/core/src/planner.cpp)（1708 行）
  - yawFromQuat 58，quatFromYaw 66，routeStamp 74，logCurrentFault 84，message 88，remember 95，assembleResult 100
  - route 107，sortWaypoints 112，dynamic_changemap 118，checkRouteRequest 412，routeOnMap 441，getRoutePlan 673，unStopPlan 887
  - sortOnMap 1012，getEdge 1103，reconfigurePlan 1203，check_route_direct 1352，getmindis2edge 1388，updatepointcloudobstacle 1503，checkedgebypointcloud 1525
  - getmindis2node 1534，get_dyaw 1622，updateGraph 1635
- [core/src/road_geometry.cpp](../../../算法/P1/src/route_planner/core/src/road_geometry.cpp)（126 行）
  - distance 9，positiveAngle 10，orientation 11，projectRoad 15/23，attachRoad 89
- [core/src/tsp.cpp](../../../算法/P1/src/route_planner/core/src/tsp.cpp)（248 行）
  - TspSearch 8/12/15，tsp 11/14，extenedpth 17，findShortestPath 46，getlength 230
- [launch/route_planner.launch.py](../../../算法/P1/src/route_planner/launch/route_planner.launch.py)（22 行）
  - generate_launch_description 6
- [src/dji.cpp](../../../算法/P1/src/route_planner/src/dji.cpp)（63 行）
  - normalizeAngle 7，getYawFromQuaternion 8，writeRosLog 12，algorithmLog 35，Dijkstra 49/51，setMap 55，addedge 60
- [src/plan_validation.cpp](../../../算法/P1/src/route_planner/src/plan_validation.cpp)（23 行）
  - isFiniteRoutePose 7，filterBoundaryEdges 11，validateRouteMap 18
- [src/road_geometry.cpp](../../../算法/P1/src/route_planner/src/road_geometry.cpp)（38 行）
  - projectRoad 7，attachRoad 23
- [src/route_planner.cpp](../../../算法/P1/src/route_planner/src/route_planner.cpp)（1179 行）
  - logCurrentFault 105，initializeDiagnostics 113，publishDiagnostics 154，recordDiagnosticFailure 169，recordDiagnosticSuccess 223，RoutePlanner 243/248/257，~RoutePlanner 267
  - checkstring 274，checkpathstring 296，initialize 324，processPointcloud 607，obsCB 725，route_path_callback_impl 741，route_path_callback 805
  - tsp_path_callback_impl 833，tsp_path_callback 876，start_heartbeat 912，set_node_status 962，updateobstacle 973，prepareObstaclePoints 1069，routeStamp 1070
  - clearObstacleMarker 1073，historySize 1076，remember 1079，assembleResult 1084，writeMessage 1096，dynamic_changemap 1104，getRoutePlan 1111
  - unStopPlan 1119，updateGraph 1127，getEdge 1134，reconfigurePlan 1141，updatepointcloudobstacle 1148，checkedgebypointcloud 1155，getmindis2edge 1159
  - getmindis2node 1167，get_dyaw 1175，check_route_direct 1176
- [src/route_planner_config.cpp](../../../算法/P1/src/route_planner/src/route_planner_config.cpp)（146 行）
  - RoutePlannerConfig 13，setFailure 25，load 39，summary 131
- [src/route_planner_node.cpp](../../../算法/P1/src/route_planner/src/route_planner_node.cpp)（186 行）
  - SignalHandle 56，getCurrentDateStr 62，createDirectory 72，normalizeLogRoot 87，main 95
- [src/tsp.cpp](../../../算法/P1/src/route_planner/src/tsp.cpp)（9 行）
  - tsp 4/6，TspSearch 7

**头文件**　[core/include/route_planner_core/direct_decoder.hpp](../../../算法/P1/src/route_planner/core/include/route_planner_core/direct_decoder.hpp)、[core/include/route_planner_core/dji.hpp](../../../算法/P1/src/route_planner/core/include/route_planner_core/dji.hpp)、[core/include/route_planner_core/plan_validation.hpp](../../../算法/P1/src/route_planner/core/include/route_planner_core/plan_validation.hpp)、[core/include/route_planner_core/planner.hpp](../../../算法/P1/src/route_planner/core/include/route_planner_core/planner.hpp)、[core/include/route_planner_core/road_geometry.hpp](../../../算法/P1/src/route_planner/core/include/route_planner_core/road_geometry.hpp)、[core/include/route_planner_core/source_location.hpp](../../../算法/P1/src/route_planner/core/include/route_planner_core/source_location.hpp)、[core/include/route_planner_core/tsp.hpp](../../../算法/P1/src/route_planner/core/include/route_planner_core/tsp.hpp)、[core/include/route_planner_core/types.hpp](../../../算法/P1/src/route_planner/core/include/route_planner_core/types.hpp)、[include/route_planner/Dijkstra.h](../../../算法/P1/src/route_planner/include/route_planner/Dijkstra.h)、[include/route_planner/core_conversion.hpp](../../../算法/P1/src/route_planner/include/route_planner/core_conversion.hpp)、[include/route_planner/diagnostic_classification.h](../../../算法/P1/src/route_planner/include/route_planner/diagnostic_classification.h)、[include/route_planner/direct_decoder.h](../../../算法/P1/src/route_planner/include/route_planner/direct_decoder.h)、[include/route_planner/dji.h](../../../算法/P1/src/route_planner/include/route_planner/dji.h)、[include/route_planner/plan_validation.h](../../../算法/P1/src/route_planner/include/route_planner/plan_validation.h)、[include/route_planner/road_geometry.h](../../../算法/P1/src/route_planner/include/route_planner/road_geometry.h)、[include/route_planner/route_planner.h](../../../算法/P1/src/route_planner/include/route_planner/route_planner.h)、[include/route_planner/route_planner_config.h](../../../算法/P1/src/route_planner/include/route_planner/route_planner_config.h)、[include/route_planner/tsp.h](../../../算法/P1/src/route_planner/include/route_planner/tsp.h)、[include/route_planner/tsp_sa.h](../../../算法/P1/src/route_planner/include/route_planner/tsp_sa.h)

**参数和构建配置**　[cmake/core_dependency.cmake](../../../算法/P1/src/route_planner/cmake/core_dependency.cmake)、[cmake/diagnostics_config.hpp.in](../../../算法/P1/src/route_planner/cmake/diagnostics_config.hpp.in)、[config/route_planner_params.yaml](../../../算法/P1/src/route_planner/config/route_planner_params.yaml)、[core/cmake/core_dependencies.cmake](../../../算法/P1/src/route_planner/core/cmake/core_dependencies.cmake)、[core/cmake/route_planner_coreConfig.cmake.in](../../../算法/P1/src/route_planner/core/cmake/route_planner_coreConfig.cmake.in)、[update.yaml](../../../算法/P1/src/route_planner/update.yaml)

**测试、样例与工具**　[core/test/consumer/CMakeLists.txt](../../../算法/P1/src/route_planner/core/test/consumer/CMakeLists.txt)、[core/test/consumer/installed_core_test.cpp](../../../算法/P1/src/route_planner/core/test/consumer/installed_core_test.cpp)、[src/test.cpp](../../../算法/P1/src/route_planner/src/test.cpp)、[test/core_conversion_test.cpp](../../../算法/P1/src/route_planner/test/core_conversion_test.cpp)、[test/direct_decoder_test.cpp](../../../算法/P1/src/route_planner/test/direct_decoder_test.cpp)、[test/dji_failure_test.cpp](../../../算法/P1/src/route_planner/test/dji_failure_test.cpp)、[test/plan_validation_test.cpp](../../../算法/P1/src/route_planner/test/plan_validation_test.cpp)、[test/road_geometry_test.cpp](../../../算法/P1/src/route_planner/test/road_geometry_test.cpp)、[test/route_planner_config_test.cpp](../../../算法/P1/src/route_planner/test/route_planner_config_test.cpp)、[tools/package_gp.py](../../../算法/P1/src/route_planner/tools/package_gp.py)、[tools/test_package_gp.py](../../../算法/P1/src/route_planner/tools/test_package_gp.py)

**配套文件**　[bgp_plugin.xml](../../../算法/P1/src/route_planner/bgp_plugin.xml)、[core/CMakeLists.txt](../../../算法/P1/src/route_planner/core/CMakeLists.txt)、[launch/RP_planner.launch](../../../算法/P1/src/route_planner/launch/RP_planner.launch)、[launch/rp_planner.rviz](../../../算法/P1/src/route_planner/launch/rp_planner.rviz)

</details>

<details>
<summary>move_base　实现与启动文件 3 个，头文件 4 个</summary>

- [launch/move_base.launch.py](../../../算法/P1/src/move_base/launch/move_base.launch.py)（43 行）
  - generate_launch_description 9
- [src/move_base.cpp](../../../算法/P1/src/move_base/src/move_base.cpp)（4700 行）
  - getYawFromQuaternion 64，createQuaternionFromYaw 78，normalizeAngle 86，checkYaw 95，addLine 107，addArc 132，addPoints 166
  - MoveBase 227，~MoveBase 666，planning_result_callback 681，odom_callback 689，send_action_result 694，controlmode_cb 710，navrunstate_cb 728
  - gps_info_cb 735，navpause_cb 741，trafficstate_cb 754，replantimeset_cb 818，pause_cb 836，handle_goal_cb 855，uipause_cb 862
  - uicontinue_cb 895，reset_cb 912，upcontrol_cb 935，locatecontrol_cb 953，crosscheckcontrol_cb 972，up_obs_cb 991，respawn_path_cb 1011
  - routemap_cb 1017，get_robot_pose 1161，create_curve_path 1188，reconfigure_path 1398，reconfigure_traffic 1629，reconfigure_cross_check 1714，reconfigure_change_locate 1815
  - reconfigure_wait 1896，reconfigure_vel 1984，publish_zero_velocity 1994，start_heartbeat 2034，set_node_status 2047，pub_state_thread 2052，request_path 2269
  - controlpath2routepath 2461，finish_canceled_goal 2517，check_interrupts 2552，plan_global_path 2602，update_local_plan 2726，setup_control_plan 2756，run_control_cycle 2848
  - handle_control_error 3212，execute_cb 3364，request_unstop_path 3508，check_time_wait 3576，check_wait 3587，check_locate_wait 3615，check_cross_wait 3650
  - publish_control_path 3684，publish_global_path 3698，publish_empty_path 3739，get_default_limit 3753，reset_state 3795，get_limit 3843，convert_to_vehicle_state_msg 3862
  - convert_to_global_path_msg 3892，convert_to_planner_status_msg 3968，point_road_width 4037，convert_to_road_width_msg 4059，convert_to_map_element_msg 4137，publish_local_decision_input 4332，ld_decision_frame_cb 4378
  - ld_scene_status_cb 4388，ld_obstacle_map_cb 4398，ld_obstacles_cb 4511，set_decider_input 4596，decider_scene_pub 4603，update_intersection_scene_status 4629，update_static_obs_distance_cb 4647
  - handle_goal 4653，handle_cancel 4663，handle_accepted 4671
- [src/move_base_node.cpp](../../../算法/P1/src/move_base/src/move_base_node.cpp)（122 行）
  - SignalHandle 46，getCurrentDateStr 53，createDirectory 63，main 70

**头文件**　[include/move_base/diagnostic_cycle_timing.hpp](../../../算法/P1/src/move_base/include/move_base/diagnostic_cycle_timing.hpp)、[include/move_base/diagnostic_decider_input.hpp](../../../算法/P1/src/move_base/include/move_base/diagnostic_decider_input.hpp)、[include/move_base/diagnostic_work_budget.hpp](../../../算法/P1/src/move_base/include/move_base/diagnostic_work_budget.hpp)、[include/move_base/move_base.h](../../../算法/P1/src/move_base/include/move_base/move_base.h)

**参数和构建配置**　[cfg/MoveBase.cfg](../../../算法/P1/src/move_base/cfg/MoveBase.cfg)、[config/move_base_params.yaml](../../../算法/P1/src/move_base/config/move_base_params.yaml)

**测试、样例与工具**　[CMakeLists_test.txt](../../../算法/P1/src/move_base/CMakeLists_test.txt)、[make_test.sh](../../../算法/P1/src/move_base/make_test.sh)、[test/diagnostic_cycle_timing_test.cpp](../../../算法/P1/src/move_base/test/diagnostic_cycle_timing_test.cpp)、[test/diagnostic_decider_input_test.cpp](../../../算法/P1/src/move_base/test/diagnostic_decider_input_test.cpp)、[test/diagnostic_service_budget_test.cpp](../../../算法/P1/src/move_base/test/diagnostic_service_budget_test.cpp)、[test/diagnostic_tf_dependency_test.cpp](../../../算法/P1/src/move_base/test/diagnostic_tf_dependency_test.cpp)、[test/diagnostic_work_budget_test.cpp](../../../算法/P1/src/move_base/test/diagnostic_work_budget_test.cpp)、[test/move_base_test.cpp](../../../算法/P1/src/move_base/test/move_base_test.cpp)、[test/move_base_test_check_interrupts.cpp](../../../算法/P1/src/move_base/test/move_base_test_check_interrupts.cpp)、[test/move_base_test_gtest.cpp](../../../算法/P1/src/move_base/test/move_base_test_gtest.cpp)、[test/move_base_test_simple.cpp](../../../算法/P1/src/move_base/test/move_base_test_simple.cpp)、[test/replan_state_test.cpp](../../../算法/P1/src/move_base/test/replan_state_test.cpp)、[test/road_width_conversion_test.cpp](../../../算法/P1/src/move_base/test/road_width_conversion_test.cpp)、[test/test_local_decision_bridge.py](../../../算法/P1/src/move_base/test/test_local_decision_bridge.py)

**配套文件**　[launch/move_base.launch](../../../算法/P1/src/move_base/launch/move_base.launch)

</details>

<details>
<summary>local_decision　实现与启动文件 20 个，头文件 19 个</summary>

- [launch/local_decision.launch.py](../../../算法/P1/src/local_decision/launch/local_decision.launch.py)（44 行）
  - generate_launch_description 10
- [launch/narrow_channel_closed_loop.launch.py](../../../算法/P1/src/local_decision/launch/narrow_channel_closed_loop.launch.py)（43 行）
  - generate_launch_description 17
- [src/behavior_selector.cpp](../../../算法/P1/src/local_decision/src/behavior_selector.cpp)（320 行）
  - RuleBasedBehaviorSelector 9，SelectBehavior 13，BuildCruiseDecision 79，BuildNarrowPassageDecision 91，BuildFollowingDecision 131，BuildAvoidanceDecision 146，BuildLaneChangeDecision 160
  - BuildIntersectionDecision 176，BuildStopDecision 190，ApplyEnvironmentAdjustment 202，ApplyDebounce 248，ShouldBypassDebounce 304
- [src/constraint_builder.cpp](../../../算法/P1/src/local_decision/src/constraint_builder.cpp)（147 行）
  - DefaultConstraintBuilder 9，BuildConstraint 13
- [src/dynamic_decision.cpp](../../../算法/P1/src/local_decision/src/dynamic_decision.cpp)（1815 行）
  - clampDouble 25，projectionUsable 30，pointAtArcLength 38，planFrameAt 69，makeTarget 92，followDistance 104，actionName 108
  - build 118，scan 197，segmentDistance2 231，cellX 246，cellY 250，buildGrid 254，outsideCloser 305
  - inBandWithinArc 334，segmentFrame 375，project 385，DecideSnapshotCompatibility 414，decide 505/605/1230，observeStopTarget 522，updateCrossingState 583
  - crossedCompletely 596，UsesStoppedLaunchHypothesis 686，EgoPredictionSpeed 696，EgoPredictedAdvance 706，IsFinite 729，Clamp 733，IsUsableProjection 737
  - FitTail 756，PreparePrediction 871，PositionAt 960，OverlapsCorridor 1002，ActionRank 1012，BetterCandidate 1058，ConfigValidationError 1069
  - ActionText 1124，ReasonText 1134，EstimatePredictionHeading 1150，FinishTrace 1175
- [src/dynamic_decision_interface.cpp](../../../算法/P1/src/local_decision/src/dynamic_decision_interface.cpp)（510 行）
  - IsFinite 15，IsFinitePoint 19，NormalizeFrame 23，GearConflicts 31，SetError 41，AppendFreshnessFailure 47，LogInputFailure 67
  - DynamicDecisionInterface 140，BuildInput 179，Evaluate 321，ApplyOutput 338，Run 418
- [src/dynamic_decision_ros_adapter.cpp](../../../算法/P1/src/local_decision/src/dynamic_decision_ros_adapter.cpp)（1104 行）
  - Add 20/271，Sub 21，Mul 22，Cross 23，Segments 30，Finite 45，TransformPointToBase 48
  - BuildRectangle 52，ConvexHull 65，BuildTargetSweep 92，BuildArcBand 117，PathLength 148，BuildPathCorridor 153，PointAtArc 160
  - ThinPoints 169，DisplaySize 192，ActionColor 195，BehaviorName 210，ObjectKey 225，Visible 233，RosPoint 236
  - Base 243，Text 281，Lines 291，Polygons 323，Points 356，Arrow 366，MakeDisplayTransformQueryTimes 382
  - DynamicDecisionVisualizer 395，ResetTf 464，ShouldCapture 469，LookupDisplayTransform 481，BuildMarkers 518，PreparePublication 772，Publish 793
  - PublishFailure 840，SourceStampNs 876，InputFresh 880，DynamicDecisionRosAdapter 890，InitializeInputs 901，UpdateVehicleState 932，OnDynamicTrajectory 940
  - OnDynamicPerception 963，BuildSnapshot 989，Run 1017，PublishVisualization 1091
- [src/failure_monitor.cpp](../../../算法/P1/src/local_decision/src/failure_monitor.cpp)（115 行）
  - FailureMonitor 7，Update 10，IsPlannerFailed 105
- [src/lane_change_scene_recognizer.cpp](../../../算法/P1/src/local_decision/src/lane_change_scene_recognizer.cpp)（119 行）
  - RuleBasedLaneChangeSceneRecognizer 7，Recognize 11，LaneChangeAllowed 75，EstimateTargetLaneGaps 94
- [src/local_decision_engine.cpp](../../../算法/P1/src/local_decision/src/local_decision_engine.cpp)（761 行）
  - ApplyGeometryMotionTarget 15，Process 156，SetDynamicEvaluator 173，DescribeDynamicCycle 177，EvaluateDynamicForCycle 186，StabilizeDynamicOutput 200，BuildAuthoritativeDynamicBehavior 243
  - BuildAuthoritativeFallbackStop 307，ProcessToContext 330，BuildOutput 598，ValidateInput 606，BuildGlobalPathSummary 631，BuildDecisionFrame 644，BuildDebugOutput 667/702
  - BuildDecisionReason 740
- [src/local_decision_node.cpp](../../../算法/P1/src/local_decision/src/local_decision_node.cpp)（1452 行）
  - LocalDecisionNode 38，GetDynamicDecisionAdapter 54，LoadParams 59，InitEngine 547，InitDynamicDecisionAdapter 572，InitRos 605，OnTimer 663
  - IsFresh 801，BuildDecisionInput 812，PublishOutput 921，PublishNarrowPassageMarkers 931，PublishInputFailure 1057，OnLocalPlannerStatus 1124，OnVehicleState 1139
  - OnGlobalPath 1153，OnRoadWidthContext 1168，OnMapElementContext 1182，OnEnvironmentContext 1194，OnObstacleMapContext 1210，OnObstacles 1225，SignalHandle 1348
  - ParseGlogDir 1370，GetCurrentDateStr 1388，EnsureDirectoryExists 1399，main 1413
- [src/narrow_passage_detector.cpp](../../../算法/P1/src/local_decision/src/narrow_passage_detector.cpp)（4342 行）
  - ReferenceAtS 24，ProjectToReference 47，OffsetReference 87，NearestStationIndex 97，ComputeCellCenter 119，ComputeRegionCenter 132，CollectOccupiedPoints 150
  - DistancePointToSegment 306，PointInPolygon 319，IsCorroboratedByObstacles 336，IsInsideEgoFootprint 373，ReferenceHistoryWeight 395，SmoothConstrainedReferenceOffsets 405，ValidateReferenceLocalCurvature 592
  - InterpolateReferenceL 613，ProjectAndValidateReferenceGeometry 631，SliceBasedNarrowPassageDetector 682，LateralOffsetToSlice 723，BuildSlices 732，QueryRoadBoundary 797，ComputeSliceWidth 813
  - ExtractSegments 874，ClassifyReason 1017，ResetPassageHistory 1036，ValidateReferenceHistory 1052，ApplyTemporalFilter 1178，AggregateSliceBoundaries 1272，BridgeSparseGaps 1365
  - ApplyKinematicDebounce 1460，Detect 1520
- [src/obstacle_analyzer.cpp](../../../算法/P1/src/local_decision/src/obstacle_analyzer.cpp)（280 行）
  - RiskRank 13，RuleBasedObstacleAnalyzer 31，Analyze 35，AnalyzeObstacle 119，ProjectPointToReference 161，ComputePredictionMinDistance 219，ClassifyRisk 238
  - ScoreRisk 267
- [src/obstacle_decider.cpp](../../../算法/P1/src/local_decision/src/obstacle_decider.cpp)（107 行）
  - RuleBasedObstacleDecider 10，Decide 14，SafeDistanceForObstacle 91，DistanceToVehicle 99
- [src/ros_msg_converter.cpp](../../../算法/P1/src/local_decision/src/ros_msg_converter.cpp)（1079 行）
  - ToBehaviorMessageType 23，ToMsgVector 88，ToIntVector 98，ToMsg 107–695（多处），FromMsg 726–911（多处），FromMsgVector 771，ConvertToRos 928/1070/1074
  - ConvertFromRos 932–1044（多处）
- [src/route_matcher.cpp](../../../算法/P1/src/local_decision/src/route_matcher.cpp)（106 行）
  - Match 9，FindNearestPathPoint 58，ExtractLocalReference 82
- [src/scene_fusion_policy.cpp](../../../算法/P1/src/local_decision/src/scene_fusion_policy.cpp)（125 行）
  - RuleBasedSceneFusionPolicy 9，Fuse 13，BuildLaneChangeDecision 77，BuildStopDecision 93，HasYieldDecision 107，HasLaneChangeSecondaryScene 117
- [src/scene_recognizer.cpp](../../../算法/P1/src/local_decision/src/scene_recognizer.cpp)（387 行）
  - RuleBasedSceneRecognizer 11，ScenePriority 18，ConfidenceFromPriority 40，Recognize 61，BuildEnvironmentRiskInfo 189，IsIntersection 247，IsFollowing 276
  - IsObstacleAvoidance 330
- [src/simulation/narrow_channel_closed_loop_test.cpp](../../../算法/P1/src/local_decision/src/simulation/narrow_channel_closed_loop_test.cpp)（887 行）
  - QuaternionYaw 36，StampToNanos 41，MakeEngine 45，NearestPathIndex 74，BaseMarker 89，AddRectangleOutline 102，SceneName 120
  - BehaviorName 134，PlannerModeName 150，PlannerStatusName 164，NarrowReasonName 179，ChannelWidthClassName 195，NarrowChannelClosedLoopNode 210，OnTrajectory 281
  - OnControl 287，OnPlannerStatus 293，ResetScene 313，ApplyFeedback 338，BuildInput 394，BuildMarkers 423，OnTimer 797
  - main 881
- [src/simulation/narrow_channel_simulation.cpp](../../../算法/P1/src/local_decision/src/simulation/narrow_channel_simulation.cpp)（464 行）
  - Interpolate 13，MakePath 35，AddCell 78，AddWaterBarrier 91，AddWaterBarrierCorridor 108，AddWaterBarrierRow 117，SetRoadWidth 123
  - MakeScenario 133，ScenarioRunner 173，current 177，BeginCurrent 181，Tick 193，StatusMatchesCurrent 206，OnPlannerStatus 212
  - CompleteCurrent 248，Advance 257，BuildNarrowChannelScenarios 270，ToString 452

**头文件**　[include/local_decision/behavior_selector.hpp](../../../算法/P1/src/local_decision/include/local_decision/behavior_selector.hpp)、[include/local_decision/common_types.hpp](../../../算法/P1/src/local_decision/include/local_decision/common_types.hpp)、[include/local_decision/constraint_builder.hpp](../../../算法/P1/src/local_decision/include/local_decision/constraint_builder.hpp)、[include/local_decision/dynamic_decision.hpp](../../../算法/P1/src/local_decision/include/local_decision/dynamic_decision.hpp)、[include/local_decision/dynamic_decision_interface.hpp](../../../算法/P1/src/local_decision/include/local_decision/dynamic_decision_interface.hpp)、[include/local_decision/dynamic_decision_ros_adapter.hpp](../../../算法/P1/src/local_decision/include/local_decision/dynamic_decision_ros_adapter.hpp)、[include/local_decision/failure_monitor.hpp](../../../算法/P1/src/local_decision/include/local_decision/failure_monitor.hpp)、[include/local_decision/lane_change_scene_recognizer.hpp](../../../算法/P1/src/local_decision/include/local_decision/lane_change_scene_recognizer.hpp)、[include/local_decision/local_decision_engine.hpp](../../../算法/P1/src/local_decision/include/local_decision/local_decision_engine.hpp)、[include/local_decision/local_decision_types.hpp](../../../算法/P1/src/local_decision/include/local_decision/local_decision_types.hpp)、[include/local_decision/narrow_passage_detector.hpp](../../../算法/P1/src/local_decision/include/local_decision/narrow_passage_detector.hpp)、[include/local_decision/obstacle_analyzer.hpp](../../../算法/P1/src/local_decision/include/local_decision/obstacle_analyzer.hpp)、[include/local_decision/obstacle_decider.hpp](../../../算法/P1/src/local_decision/include/local_decision/obstacle_decider.hpp)、[include/local_decision/ros_msg_converter.hpp](../../../算法/P1/src/local_decision/include/local_decision/ros_msg_converter.hpp)、[include/local_decision/route_matcher.hpp](../../../算法/P1/src/local_decision/include/local_decision/route_matcher.hpp)、[include/local_decision/scene_fusion_policy.hpp](../../../算法/P1/src/local_decision/include/local_decision/scene_fusion_policy.hpp)、[include/local_decision/scene_recognizer.hpp](../../../算法/P1/src/local_decision/include/local_decision/scene_recognizer.hpp)、[include/local_decision/simulation/narrow_channel_simulation.hpp](../../../算法/P1/src/local_decision/include/local_decision/simulation/narrow_channel_simulation.hpp)、[src/narrow_reference_geometry.hpp](../../../算法/P1/src/local_decision/src/narrow_reference_geometry.hpp)

**参数和构建配置**　[config/local_decision.yaml](../../../算法/P1/src/local_decision/config/local_decision.yaml)、[config/narrow_channel_closed_loop.yaml](../../../算法/P1/src/local_decision/config/narrow_channel_closed_loop.yaml)

**测试、样例与工具**　[test/check_narrow_markers.py](../../../算法/P1/src/local_decision/test/check_narrow_markers.py)、[test/narrow_passage_test.cpp](../../../算法/P1/src/local_decision/test/narrow_passage_test.cpp)、[test/replay_dynamic_decision_bag.py](../../../算法/P1/src/local_decision/test/replay_dynamic_decision_bag.py)、[test/replay_narrow_bag.py](../../../算法/P1/src/local_decision/test/replay_narrow_bag.py)、[test/replay_narrow_frames.cpp](../../../算法/P1/src/local_decision/test/replay_narrow_frames.cpp)、[test/run_dynamic_algorithm_tests.sh](../../../算法/P1/src/local_decision/test/run_dynamic_algorithm_tests.sh)、[test/run_dynamic_gate_tests.sh](../../../算法/P1/src/local_decision/test/run_dynamic_gate_tests.sh)、[test/test_dynamic_decision_algorithm.cpp](../../../算法/P1/src/local_decision/test/test_dynamic_decision_algorithm.cpp)、[test/test_dynamic_decision_gate.cpp](../../../算法/P1/src/local_decision/test/test_dynamic_decision_gate.cpp)、[test/test_local_decision_engine.cpp](../../../算法/P1/src/local_decision/test/test_local_decision_engine.cpp)、[test/test_main.cpp](../../../算法/P1/src/local_decision/test/test_main.cpp)、[test/test_narrow_entry_path.cpp](../../../算法/P1/src/local_decision/test/test_narrow_entry_path.cpp)、[test/test_narrow_stability.cpp](../../../算法/P1/src/local_decision/test/test_narrow_stability.cpp)、[test/test_ros_msg_converter.cpp](../../../算法/P1/src/local_decision/test/test_ros_msg_converter.cpp)、[test/test_scenario_runner.cpp](../../../算法/P1/src/local_decision/test/test_scenario_runner.cpp)

**配套文件**　[config/dynamic_decision.rviz](../../../算法/P1/src/local_decision/config/dynamic_decision.rviz)

</details>

<details>
<summary>local_path_planner　实现与启动文件 10 个，头文件 12 个</summary>

- [launch/local_path_planner.launch.py](../../../算法/P1/src/local_path_planner/launch/local_path_planner.launch.py)（63 行）
  - generate_launch_description 9
- [src/debug.cpp](../../../算法/P1/src/local_path_planner/src/debug.cpp)（315 行）
  - Debug 19/25，~Debug 87，pub_follow_point 92，pub_near_point 98，pub_curr_pose 103，pub_goal_point 116，pub_plan 121
  - pub_turning_radius 128，pub_point 181，pub_path 194，create_marker 207，record 239，record_acc 268，record_steer 282
  - record_slow 294，exit 306
- [src/hermite_curve.cpp](../../../算法/P1/src/local_path_planner/src/hermite_curve.cpp)（204 行）
  - createVectorFromPose 24，getPointAndVectorFromPose 41，generateHermiteCurveForROS 56，generateHermiteCurve 84，fixPathDensity 131
- [src/local_path_planner.cpp](../../../算法/P1/src/local_path_planner/src/local_path_planner.cpp)（11436 行）
  - calcAbsoluteCoordinate 109，calcInverseCoordinate 133，calcNextPose 159，makeZeroTime 181，normalizeAngle 189，FromBoundary 203，evaluate 218
  - signedCurvature 223，distanceToPolyline 236，projectToPath 274，_zero_init_members 326，configure 335，cleanup 342，activate 344
  - deactivate 346，setPlan 348/1882/1898，setSpeedLimit 350，computeVelocityCommands 352/2607/7665，initialize 362/373/381，tele_typeCB 1437，updateVehiclePoseState 1516
  - resetAvoidanceState 1528，changeobsCB 1556，cloudCB 1571，contourCallback 1604，stopDistanceCallback 1631，cteStopCallback 1656，chassisCallback 1671
  - odomCallback 1682，locateTypeCallback 1718，lidarPoseCallback 1732，gridmapCallback 1749，rainGradeCallback 1816，riskCallback 1831，riskAllCallback 1846
  - eStopCallback 1861，getNodeTime 2197，setGlobalLimit 2204，setLimit 2226，generatePredictedTrajectory 2331，holdForAutoTakeover 2435，isGoalReached 3761
  - decelerateWithSignal 3771，getRobotPose 3783，getError 3824，getRunState 3826，getBypassPlanStatusAndPath 3831，getAvoidancePoint 3845，checkyaw 3858
  - checkLocation 3866，normalize2pi 3929，recordLog 3940，resetLog 4018，updateRiskLevel 4067，getPointCost 4099，getPointDis 4116
  - searchObstacleInGlobalPath 4142/4275，getCollisionWidth 4404，searchObstacleInRotatePath 4411，point2vector 4465，getPlaneDistance 4475，locationShift 4488，calcRelativeCoordinate 4502
  - calcCurvature 4522，smoothAccelerateInit 4543，smoothAccelerateReset 4548，smoothAccelerate 4550，trajectoryToMarkers 4585，smoothPath 4645，getTurnLight 4692
  - getTurnLightAvoid 4767，checkAvoid 4791，updateClosestWaypoint 4802，check_line_ok 4821/4931，double_sign 4828，vehicle_move_point 4834，makeOffsetConnection 4843
  - checkOffsetGeometry 4858，checkAvoidanceConnection 4903，check_line_ok_new 5034，mergedis 5139，checkoffsetplan 5152，creatBackLine 5304，record_plan_2_bag 5610
  - XY2map 5615，transformPoint 5638，footPrintToMarker 5648，footprintOverlapSum 5705，cv_getPointObs 5724，cv_checkPathObs 5889，cv_checkPointObs 5948
  - searchObstacleInPath 5982，global2map 7296，map2global 7302，updatelocalmap 7308，creatbeziercurve 7360，pathDecider 7489，pathDeciderAndPlanning 7517
  - runPlanningWithoutPathMutation 7615，getLocalPath 7636，getObstacleInfo 7649，speedPlanning 7657，controlFeedbackCallback 8756，onPlanningInput 8782，narrowReferenceStateName 9085
  - setNarrowReferenceState 9097，resetNarrowReferenceState 9110，publishNarrowCenterline 9135，publishNarrowEntryMarker 9170，publishNarrowReferencePaths 9235，publishNarrowExitTransition 9260，dynamicDecisionGateStateName 9283
  - setDynamicDecisionGateState 9297，resetDynamicDecisionState 9308，updateDynamicDecisionCache 9322，getDynamicDecisionSnapshot 9425，computeDynamicDecisionTrajWindow 9444，publishDynamicDecisionTrajectory 9473，publishDynamicDecisionStatus 9635
  - narrowPassageCallback 9696，dynamicDecisionCallback 9780，buildFusedNarrowPlan 9786，recomputePathOrientation 10100，recomputeNarrowCurvature 10117，applyNarrowSpeedLimit 10144，restoreRouteReferenceSmoothly 10203
  - updateNarrowPassageReference 10258，onDeciderOutput 10532，findNearestIndexFull 10733，isVehicleOnExtension 10754，computeTrajWindow 10772，fillTrajectoryPoints 10828，publishTrajectoryInfos 10862
  - publishZeroVelocityTrajectory 10937，publishControlResult 11008，buildSimGlobalPath 11042，simMovebaseTimer 11165，simSensorTimer 11347，getHeartbeatStatus 11424
- [src/main.cpp](../../../算法/P1/src/local_path_planner/src/main.cpp)（101 行）
  - SignalHandle 18，getCurrentDateStr 25，createDirectory 35，main 42
- [src/object_collision.cpp](../../../算法/P1/src/local_path_planner/src/object_collision.cpp)（396 行）
  - ObjectCollision 10/30，~ObjectCollision 77，setFootprint 80，setVehicleWidth 98，reSetVehicleWidth 103，setFootprintFront 108，setFootprintRear 159
  - setFootprintFull 209，transformFootprint 229，isCollision 258，position2index 331，isOutOfRange 351，obstacleInFront 365
- [src/rolling_log.cpp](../../../算法/P1/src/local_path_planner/src/rolling_log.cpp)（267 行）
  - RollingLog 13/21/50，init 33，~RollingLog 48，write 53，closeLogFile 101，setFileName 108，setMaxFiles 127
  - setMaxFileSize 129，setHeader 135，rollLogFiles 141，openLogFile 179，buildFileName 204，createLoggingFolder 215，getDateTimeStr 237
  - setNode 248，getCurrentLogInfo 251，isWritable 261，getLogFolder 266
- [src/strategy.cpp](../../../算法/P1/src/local_path_planner/src/strategy.cpp)（173 行）
  - Strategy 14，reset 16，steerDeltaByCteIntegral 31，steerDeltaByCteProportion 77，steerDeltaByCteDiff 95，setPIDParams 126，getPIDParams 133
  - calculateTotalSteerDelta 140，getState 158，clearIntegralWindup 167
- [src/transform_global_plan.cpp](../../../算法/P1/src/local_path_planner/src/transform_global_plan.cpp)（272 行）
  - getXPose 41，transformPose 111，findClosestPoint 144，pruneGlobalPlan 200
- [src/velocity_set.cpp](../../../算法/P1/src/local_path_planner/src/velocity_set.cpp)（665 行）
  - ~VelocitySet 33，changeStartVelocity 35，applyCurvature 64，applyAcceleration 99，velocityPlan 158，checkWaypoint 196，changeVelocityForStopping 206
  - changeVelocityForDeceleration 245，avoidSuddenAcceleration 267/306，avoidSuddenDeceleration 388，initializeNewVelocity 415，calcInterval 420，calcWaypointIndexReverse 446，changeVelocity 466/549
  - getSize 656，getVelocity 658

**头文件**　[include/local_path_planner/debug.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/debug.h)、[include/local_path_planner/diagnostic_input.hpp](../../../算法/P1/src/local_path_planner/include/local_path_planner/diagnostic_input.hpp)、[include/local_path_planner/diagnostic_trajectory.hpp](../../../算法/P1/src/local_path_planner/include/local_path_planner/diagnostic_trajectory.hpp)、[include/local_path_planner/hermite_curve.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/hermite_curve.h)、[include/local_path_planner/local_path_planner.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/local_path_planner.h)、[include/local_path_planner/object_collision.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/object_collision.h)、[include/local_path_planner/offset_transition.hpp](../../../算法/P1/src/local_path_planner/include/local_path_planner/offset_transition.hpp)、[include/local_path_planner/rolling_log.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/rolling_log.h)、[include/local_path_planner/strategy.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/strategy.h)、[include/local_path_planner/transform_global_plan.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/transform_global_plan.h)、[include/local_path_planner/utils.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/utils.h)、[include/local_path_planner/velocity_set.h](../../../算法/P1/src/local_path_planner/include/local_path_planner/velocity_set.h)

**参数和构建配置**　[config/control.yaml](../../../算法/P1/src/local_path_planner/config/control.yaml)、[config/gridmap_generator.yaml](../../../算法/P1/src/local_path_planner/config/gridmap_generator.yaml)、[config/lidar.yaml](../../../算法/P1/src/local_path_planner/config/lidar.yaml)、[config/vehicle.yaml](../../../算法/P1/src/local_path_planner/config/vehicle.yaml)

**测试、样例与工具**　[test/avoidance_connection_test.cpp](../../../算法/P1/src/local_path_planner/test/avoidance_connection_test.cpp)、[test/candidate_behavior_test.cpp](../../../算法/P1/src/local_path_planner/test/candidate_behavior_test.cpp)、[test/collision_consistency_test.cpp](../../../算法/P1/src/local_path_planner/test/collision_consistency_test.cpp)、[test/corner-input.csv](../../../算法/P1/src/local_path_planner/test/corner-input.csv)、[test/diagnostic_input_test.cpp](../../../算法/P1/src/local_path_planner/test/diagnostic_input_test.cpp)、[test/diagnostic_trajectory_test.cpp](../../../算法/P1/src/local_path_planner/test/diagnostic_trajectory_test.cpp)、[test/input_boundary_test.cpp](../../../算法/P1/src/local_path_planner/test/input_boundary_test.cpp)

**配套文件**　[launch/record_topics.sh](../../../算法/P1/src/local_path_planner/launch/record_topics.sh)

</details>

<details>
<summary>decider　实现与启动文件 8 个，头文件 9 个</summary>

- [src/common_decider.cpp](../../../算法/P1/src/decider/src/common_decider.cpp)（120 行）
  - GeneratePlanningTargetAndSpeed 3，ComputeCurveProject 89
- [src/decider.cpp](../../../算法/P1/src/decider/src/decider.cpp)（79 行）
  - SceneDecider 5，~SceneDecider 9，SetDeciderParam 14，SetCurrentPose 19，SetGlobalPath 23，SetCurrentCurveId 27，SetLocalPlanPath 31
  - SetLocalPlanObstacleInfo 35，SetLocalPlanStatus 42，SetByPassPath 47，SetAvoidancePoint 52，SetIntersectionStatus 57，SetNarrowStatus 61，SetPlatformStatus 65
  - SetStaticObsDistance 69，SceneDeciderProcess 73
- [src/decision_manager.cpp](../../../算法/P1/src/decider/src/decision_manager.cpp)（28 行）
  - MakeDecision 5
- [src/general_scene_handler.cpp](../../../算法/P1/src/decider/src/general_scene_handler.cpp)（31 行）
  - match 4，decide 8
- [src/intersection_scene_handler.cpp](../../../算法/P1/src/decider/src/intersection_scene_handler.cpp)（31 行）
  - match 3，decide 7
- [src/narrow_scene_handler.cpp](../../../算法/P1/src/decider/src/narrow_scene_handler.cpp)（44 行）
  - match 4，decide 8
- [src/obstacle_scene_handler.cpp](../../../算法/P1/src/decider/src/obstacle_scene_handler.cpp)（91 行）
  - match 4，decide 8，GeneratePlanningTarget 46
- [src/platform_scene_handler.cpp](../../../算法/P1/src/decider/src/platform_scene_handler.cpp)（45 行）
  - match 4，decide 8

**头文件**　[include/common.h](../../../算法/P1/src/decider/include/common.h)、[include/common_decider.h](../../../算法/P1/src/decider/include/common_decider.h)、[include/decider.h](../../../算法/P1/src/decider/include/decider.h)、[include/decision_manager.h](../../../算法/P1/src/decider/include/decision_manager.h)、[include/general_scene_handler.h](../../../算法/P1/src/decider/include/general_scene_handler.h)、[include/intersection_scene_handler.h](../../../算法/P1/src/decider/include/intersection_scene_handler.h)、[include/narrow_scene_handler.h](../../../算法/P1/src/decider/include/narrow_scene_handler.h)、[include/obstacle_scene_handler.h](../../../算法/P1/src/decider/include/obstacle_scene_handler.h)、[include/platform_scene_handler.h](../../../算法/P1/src/decider/include/platform_scene_handler.h)

**参数和构建配置**　[cfg/decider_params.yaml](../../../算法/P1/src/decider/cfg/decider_params.yaml)

**测试、样例与工具**　[test/test_scene_decider.cpp](../../../算法/P1/src/decider/test/test_scene_decider.cpp)

</details>

<details>
<summary>geo_lib　实现与启动文件 2 个，头文件 7 个</summary>

- [src/geo_ulti.cpp](../../../算法/P1/src/geo_lib/src/geo_ulti.cpp)（1076 行）
  - doublenumequal 14，disPoint2Line 21，disPoint2Arc 46，isPointOnline 63，isPointOnArc 89，getCrossPoint 103，getVertical 116
  - getSegmentVertical 137/146，getAngularBisector 155，offsetline 173，verticalOffsetline 192，verticalOffsetArc 228，greatArcFrom3Point_a 248，creatArcFromcrossLine 267/318/333
  - lineSideOfPoint 306，isInPolygonClose 372，isInPolygon 382，zoomPolygonClose 414，zoomPolygon 434，bezier3funcX 443，bezier3funcY 451
  - bezier3fun 459/468，bezier2fun 481，bezierInterploation 489，beziersimplesmooth 505，beziersmooth 587/655，factorial 694，clothoidcooridnate 704
  - clothoid 736/755，interline 766，comcurvefun 783，variance 869，curvefun 888，getLineCrossArc 1007，getSeglineCrossArc 1059
- [src/spiral.cpp](../../../算法/P1/src/geo_lib/src/spiral.cpp)（51 行）
  - valueAt 5，addline 16，addarc 33

**头文件**　[include/geo_lib/Arc.h](../../../算法/P1/src/geo_lib/include/geo_lib/Arc.h)、[include/geo_lib/Cubic_spline.h](../../../算法/P1/src/geo_lib/include/geo_lib/Cubic_spline.h)、[include/geo_lib/Curve.h](../../../算法/P1/src/geo_lib/include/geo_lib/Curve.h)、[include/geo_lib/Line.h](../../../算法/P1/src/geo_lib/include/geo_lib/Line.h)、[include/geo_lib/common.h](../../../算法/P1/src/geo_lib/include/geo_lib/common.h)、[include/geo_lib/geo_ulti.h](../../../算法/P1/src/geo_lib/include/geo_lib/geo_ulti.h)、[include/geo_lib/spiral.h](../../../算法/P1/src/geo_lib/include/geo_lib/spiral.h)

**参数和构建配置**　[data/default_limit.yaml](../../../算法/P1/src/geo_lib/data/default_limit.yaml)、[data/edgelimit.yaml](../../../算法/P1/src/geo_lib/data/edgelimit.yaml)、[data/pointlimit.yaml](../../../算法/P1/src/geo_lib/data/pointlimit.yaml)

**测试、样例与工具**　[src/test.cpp](../../../算法/P1/src/geo_lib/src/test.cpp)、[src/test_ros.cpp](../../../算法/P1/src/geo_lib/src/test_ros.cpp)、[test/mytest.cpp](../../../算法/P1/src/geo_lib/test/mytest.cpp)

**配套文件**　[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/geo_lib/cmake/CMakeLists_ros2.txt)、[data/graph.rviz](../../../算法/P1/src/geo_lib/data/graph.rviz)、[data/route.txt](../../../算法/P1/src/geo_lib/data/route.txt)、[launch/geo_lib.launch](../../../算法/P1/src/geo_lib/launch/geo_lib.launch)、[launch/geo_lib.rviz](../../../算法/P1/src/geo_lib/launch/geo_lib.rviz)、[launch/map.launch](../../../算法/P1/src/geo_lib/launch/map.launch)、[launch/nav3d.rviz](../../../算法/P1/src/geo_lib/launch/nav3d.rviz)、[src/point.txt](../../../算法/P1/src/geo_lib/src/point.txt)

</details>

<details>
<summary>planning_fault　实现与启动文件 1 个，头文件 1 个</summary>

- [src/plan_fault.cpp](../../../算法/P1/src/planning_fault/src/plan_fault.cpp)（144 行）
  - planErrorReason 7，PlanFault 68，ok 70，clear 74，trySet 81/85，adopt 97，code 111
  - reason 115，stage 119，evidence 123，label 127，format 133

**头文件**　[include/planning_fault/plan_fault.h](../../../算法/P1/src/planning_fault/include/planning_fault/plan_fault.h)

**测试、样例与工具**　[test/plan_fault_test.cpp](../../../算法/P1/src/planning_fault/test/plan_fault_test.cpp)

</details>

<details>
<summary>module_diagnostics　实现与启动文件 1 个，头文件 1 个</summary>

- [diagnostic_source.cpp](../../../算法/P1/src/module_diagnostics/diagnostic_source.cpp)（495 行）
  - now_ns 20，env 24，line 25，retain 62，set_issue 88，snapshots 121，Source 219
  - create 220，~Source 271，begin 281/284，phase 300/472，observation_failed 321/469，update_condition 323，condition 340/475
  - call_condition 353/482，finish 365，related_gid 444，Work 452/454/455，~Work 460，complete 489

**头文件**　[include/module_diagnostics/diagnostic_source.hpp](../../../算法/P1/src/module_diagnostics/include/module_diagnostics/diagnostic_source.hpp)

**测试、样例与工具**　[test/diagnostic_source_test.cpp](../../../算法/P1/src/module_diagnostics/test/diagnostic_source_test.cpp)

</details>

<details>
<summary>carla_sim_msgs　实现与启动文件 1 个，头文件 2 个</summary>

- [diagnostic_take.c](../../../算法/P1/src/carla_sim_msgs/diagnostic_take.c)（46 行）
  - et7_gid_size 9，et7_take 11

**头文件**　[include/carla_sim_msgs/diagnostic_input_age.hpp](../../../算法/P1/src/carla_sim_msgs/include/carla_sim_msgs/diagnostic_input_age.hpp)、[include/carla_sim_msgs/diagnostic_source.hpp](../../../算法/P1/src/carla_sim_msgs/include/carla_sim_msgs/diagnostic_source.hpp)

</details>

<details>
<summary>communication_msgs　实现与启动文件 0 个，头文件 3 个</summary>


**头文件**　[include/communication_msgs/error_state_publisher.h](../../../算法/P1/src/communication_msgs/include/communication_msgs/error_state_publisher.h)、[include/communication_msgs/global_planner_fault_tools.hpp](../../../算法/P1/src/communication_msgs/include/communication_msgs/global_planner_fault_tools.hpp)、[include/communication_msgs/heart_beat_publisher.h](../../../算法/P1/src/communication_msgs/include/communication_msgs/heart_beat_publisher.h)

**测试、样例与工具**　[test/global_planner_fault_test.cpp](../../../算法/P1/src/communication_msgs/test/global_planner_fault_test.cpp)

**配套文件**　[cmake/CMakeLists_ros1.txt](../../../算法/P1/src/communication_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/communication_msgs/cmake/CMakeLists_ros2.txt)、[src/dummy.cpp](../../../算法/P1/src/communication_msgs/src/dummy.cpp)

</details>

<details>
<summary>各包清单、兼容构建文件及其他配套资源</summary>

[P1 使用说明](../../../算法/P1/README.md) 和各包的 package.xml 可用于核对声明依赖。兼容构建文件是否参与当前构建，以同包顶层 CMakeLists.txt 为准。

| 包 | 文件 |
|---|---|
| p1_planning | [package.xml](../../../算法/P1/src/p1_planning/package.xml) |
| route_map_server | [package.xml](../../../算法/P1/src/route_map_server/package.xml) |
| route_planner | [package.xml](../../../算法/P1/src/route_planner/package.xml) |
| move_base | [package.xml](../../../算法/P1/src/move_base/package.xml) |
| local_decision | [package.xml](../../../算法/P1/src/local_decision/package.xml) |
| local_path_planner | [package.xml](../../../算法/P1/src/local_path_planner/package.xml) |
| decider | [package.xml](../../../算法/P1/src/decider/package.xml) |
| geo_lib | [package.xml](../../../算法/P1/src/geo_lib/package.xml) |
| planning_fault | [package.xml](../../../算法/P1/src/planning_fault/package.xml) |
| module_diagnostics | [package.xml](../../../算法/P1/src/module_diagnostics/package.xml) |
| carla_sim_msgs | [package.xml](../../../算法/P1/src/carla_sim_msgs/package.xml) |
| communication_msgs | [package.xml](../../../算法/P1/src/communication_msgs/package.xml) |
| move_base_msgs | [CHANGELOG.rst](../../../算法/P1/src/move_base_msgs/CHANGELOG.rst)、[cmake/CMakeLists_ros1.txt](../../../算法/P1/src/move_base_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/move_base_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/move_base_msgs/package.xml) |
| route_map_srvs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/route_map_srvs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/route_map_srvs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/route_map_srvs/package.xml) |
| sta_nav_srvs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/sta_nav_srvs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/sta_nav_srvs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/sta_nav_srvs/package.xml) |
| sta_nav_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/sta_nav_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/sta_nav_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/sta_nav_msgs/package.xml) |
| sta_common_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/sta_common_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/sta_common_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/sta_common_msgs/package.xml) |
| sta_graph_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/sta_graph_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/sta_graph_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/sta_graph_msgs/package.xml) |
| sta_control_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/sta_control_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/sta_control_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/sta_control_msgs/package.xml) |
| sta_ui_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/sta_ui_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/sta_ui_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/sta_ui_msgs/package.xml) |
| ld_decider_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/ld_decider_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/ld_decider_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/ld_decider_msgs/package.xml) |
| ld_local_decision_output_msgs | [package.xml](../../../算法/P1/src/ld_local_decision_output_msgs/package.xml) |
| ld_planning_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/ld_planning_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/ld_planning_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/ld_planning_msgs/package.xml) |
| ld_control_feedback_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/ld_control_feedback_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/ld_control_feedback_msgs/cmake/CMakeLists_ros2.txt)、[log/COLCON_IGNORE](../../../算法/P1/src/ld_control_feedback_msgs/log/COLCON_IGNORE)、[package.xml](../../../算法/P1/src/ld_control_feedback_msgs/package.xml) |
| ld_logger_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/ld_logger_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/ld_logger_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/ld_logger_msgs/package.xml) |
| ld_sensor_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/ld_sensor_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/ld_sensor_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/ld_sensor_msgs/package.xml) |
| location_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/location_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/location_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/location_msgs/package.xml) |
| perception_fuse_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/perception_fuse_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/perception_fuse_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/perception_fuse_msgs/package.xml) |
| vcu_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/vcu_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/vcu_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/vcu_msgs/package.xml) |
| en_control_msgs | [cmake/CMakeLists_ros1.txt](../../../算法/P1/src/en_control_msgs/cmake/CMakeLists_ros1.txt)、[cmake/CMakeLists_ros2.txt](../../../算法/P1/src/en_control_msgs/cmake/CMakeLists_ros2.txt)、[package.xml](../../../算法/P1/src/en_control_msgs/package.xml) |

</details>

#### 测试构建与现有覆盖

下表按当前 CMake 和文件内容归类。默认发行构建关闭测试。测试文件存在、已被注册、实际运行通过是三种不同证据。

| 范围 | 已有入口 | 仍需验证 |
|---|---|---|
| 地图与 GP | route_map_test、map_server_test，GP 的 core_conversion、road_geometry、direct_decoder、dji_failure、plan_validation、route_planner_config 六组 | 有效图被破坏、同一进程多任务、TSP 过滤 ID、动态改图和 40 多段转角。core/test/consumer 独立配置，tools/test_package_gp.py 另跑 |
| MB 和 decider | road_width_conversion、replan_state、local_decision_bridge、五个 diagnostic 测试及 test_decider | move_base_test*.cpp 不能算入当前主 CMake 自动覆盖。补交错结果、首段丢失、任务抢占、重复取消与默认城区双零车道 |
| LD | 动态算法和门控、引擎与消息转换、场景和窄道入口稳定性，另有窄道仿真及 bag 回放工具 | test_dynamic_decision_gate 默认非权威，部分权威测试强制所有场景。补默认 force_all_scenes=false、authoritative_obstacle_behavior=true 组合、源戳拒绝、同 ID 换路和零速前车 |
| LP | candidate_behavior_test 合编 candidate_behavior、avoidance_connection、input_boundary、collision_consistency，另有输入和轨迹诊断 | 四个行为夹具显式关闭动态与窄道适配。应补两个开关同时开启，含参考切换、连续发布和控制回执 |
| 横向依赖 | plan_fault_test、global_planner_fault_test、diagnostic_source_test | 健康恢复与业务失败并存、时钟暂停、序号与历史溢出。兼容接口包还需 clean build 验证类型生成 |

#### 关键 ROS 端点速查

| 方向 | 端点 | 对照字段或用途 |
|---|---|---|
| S 到 MB | /move_base_action | move_base_msgs/MoveBase，actiontype、start、goal、followpath、route_path，反馈 statecode/base_position，结果 finsh |
| 地图到 GP、MB、S | /callroutemap、/json_route_map | route_map_srvs/GetRouteMap、sta_nav_msgs/GeometryGraph 的 nodes、edges、areas |
| MB 或其他调用方到 GP | /callroutepath，另有 /calltsppath | sta_nav_srvs/GetRoutePath 的 plantype、points、routepath。TSP 用 GetTspPath，普通 S 导航不依赖排序 |
| MB 到 LP、LD、C1 | /local_planner/planning_input | PlanningInput 的 header、robot_pose、nav_limit、is_narrow_channel、has_curve、curve、user_task_type。NORMAL=0、PAUSE=1、CANCEL=2 |
| LP 到 MB、S | /local_planner/planning_result | PlanningResult 两种阶段。用 result_stage、compute_sequence、compute_stamp、header.stamp 区分，缺少逐请求关联号 |
| MB 到 LP | /local_planner/decider_output | DeciderOutput 的 robot_pose、target_pose、target_speed、is_stop |
| LP 到 LD | /local_planner/dynamic_decision_trajectory | TrajectoryInfos 的预览时间戳、方向、位置和名义速度。不是给 C1 的控制轨迹 |
| LD 到 MB、LP、S | /local_decision/local_decision_frame | LocalDecisionFrameMsg 中 scene_recognition、behavior_decision、planner_constraint。来源戳为纳秒，LD HeaderMsg 的 timestamp 为秒 |
| LD 到 MB 或调试端 | /local_decision/local_scene_status、/local_decision/debug_output | failure_code、failure_count、recovery_required、匹配、窄道和行为原因 |
| LP 到 C1、S | /trajectory_infos | 点位姿与 longitudinal_velocity_mps、destination_info、run_direction_type、task_type、estop_command |
| C1 到 LP | /control_feedback | Header 与 feedback。跨任务延迟回执没有内置业务 ID 可供核对 |
| MB 业务等待 | /up_control、/ui/traffic_state、/locate_control、/crosscheck_control、/set_replan_time | 放行、交通区 ID 匹配、定位与交叉检查、重规划计数。另见 MB:710–1015 的 UI、重置和上层暂停回调 |
| 观测接口 | /move_base/GlobalPlanner/plan、/control_path、/global_route_path、/nav_error_code、/sim/module_health | 显示路径、段、剩余路径、任务错误码与模块健康，不能混作控制回执 |


#### 端点时序

MB:484–489 与 LP:1314–1336 的 PlanningInput 和 DeciderOutput 沿用深度 1，结果发布深度 10、MB 订阅深度 1。LD:606–644 车辆/路径/宽度/元素/环境/栅格/对象/状态队列深度依次 10、1、5、2、5、2、5、10。LP 对 LD 共用帧使用 best_effort、volatile，预览发布为 reliable。网络发现和调度可能改变到达顺序。MB:3684 定义了 /control_path 发布辅助函数，未见主循环调用，不能作为唯一的分段证据。

## Risks / Trade-offs

下表按影响范围列出调查优先级。每项的可见事实和需要实测的问题分列，防止把静态风险当成已发生的故障。

| 编号 | 已确认的代码事实 | 下一步证据与判断 |
|---|---|---|
| R1 | 两种结果共用话题、单槽缓存和 ready 标志，分两次取锁读取 | 延迟上一轮 CONTROL_STAGE，使它跨越下一次输入。对照本轮唤醒来源、路径长度、到达位和计算序号，确认是否混帧 |
| R2 | MB 先回 Action 再发两路取消消息，零速辅助函数仅写缓存 | 逐一对齐任务状态、阶段、LP 最后一帧、C1 授权及反馈 9、仿真真值。验证取消期间不再发新段 |
| R3 | 城区双零车道计数、两种路宽算法、两种栅格占用阈值和时间基准 | 同步记录道路有效位、格点 65/99/100、原点旋转和 TF 缺失。分别比较 LD 风险与 LP 碰撞 |
| R4 | 地图加载失败可保留旧数据，MB 只取首图，GP 重规划持有进程级历史 | 测有效到损坏到修复、删除重建、同进程换任务，核对服务、话题、业务区、图摘要和被封边 |
| R5 | LP 状态到 LD 的映射与源语义不一致，MB 对 LD 窄道速度无同等来源戳检查，路径标识固定 | 对照失败计数、恢复位、旧窄道帧与新路径同时出现时的目标速度。确认业务实际依赖后再决定是否修改 |
| R6 | 零速 FOLLOW、停车意图、有效 STOP 与最终点速分别判断 | 固定静止前车，改变曲率、是否有预测点和可用源戳，记录目标速度、速度数组、急停位与真实速度 |
| R7 | 默认地图不能覆盖自由绕障，LP 行为夹具关闭两适配器，C1 不接受倒车 | 分别做默认道路、obstype=1、窄道、倒车的模块验证，勿用一个城区成功案例代替所有模式 |
| R8 | 状态线程和执行线程共享多份路径，回调有同步等待，投影与桥接需遍历路径 | 构造长路、并行目标、暂停恢复及慢服务。记录各阶段耗时分布、TF 等待、锁等待和丢帧，避免用平均帧率替代时序验证 |

## Migration Plan

本次没有运行时迁移。先保存可复现的 P1 包、参数、地图和录制摘要。按 [验证清单](tasks.md) 建立模块级输入输出和相同条件的闭环对照。后续行为变化另立变更，明确选择保留还是修正上述差异。保持原始模块包及配套 C1 可直接回选，避免覆盖已登记的 P1 编号。仅新增文档无需部署或重启。

## Open Questions

- 默认城区录制中道路与地图元素有效率、两个阶段交错频率、等待超时分布各是多少？按场景和车辆版本采集后再定量描述。
- 相同 P1+C1 重复运行时，减速起点、停车位置和到达时间的自然波动范围是多少？尚无本次测量依据，暂不人为指定重构容差。
- 自由路径、外部点列、倒车和仅发布规划的分支是否仍有其他部署在用？现状全部保留记录，删减范围由后续变更决定。
