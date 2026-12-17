# S 平台适配验证记录

## 1.1 隔离启动与退出

2026-12-17，在已安装发行版、已导入 P1 和 C1 的 Ubuntu 主机，从仓库根目录执行 `python3 -B S/tools/tad_sim/probes/isolated.py smoke`。需要用户命名空间、网络命名空间和本机回环权限。

脚本打印独立的 `/tmp/s-probe-*` 目录。在其中复制当前 S 工具、地图、车型和已导入的两个模块，新建桌面场景索引、协调器数据库、HOME、套接字目录、ROS 日志和域锁。复用已安装的 TAD Sim 与虚拟环境。私有网络只有回环，IPC、PID 和挂载的进程视图隔离。域号在私有网络内从 30 开始分配。调用原生服务和 Control 准备横车场景，随后取消、释放并等待协调器退出。正常运行自动退出，超时由外层终止隔离进程组所在的进程命名空间。原始日志和前后摘要保留在输出目录。

[本次结果](isolation.json)显示轮询 HTTP 200、内部方案 1、准备就绪、无新增录制，原八处文件树摘要一致。主机探测前后均未发现同名运行服务，本次未验证与正在运行的桌面并发。初始化日志出现找不到 TADSIM_GLOBAL 的提示，尚需通过实际重置和 Traffic 数据判断影响。此项只验证隔离准备与退出。

## 1.2 旧录制只读回归

从仓库根目录执行 `python3 -B S/tools/tad_sim/probes/check_legacy.py`，依赖本机原始录制和[三份参考摘要](../../design-p2-planning/review/stage-3/results.json)。[实测结果](legacy.json)记录每份档案的字段、输入快照、帧数及时间。共 3,520 帧，SDK 与仿真时钟逐帧一致。两份桌面 XML 长度约 0.004936 m，三次 SDK 车型消息摘要相同。两次横车事件均在 8.00 s 触发，8.10 s 首次观测到运动。未增加运行、会话或快照。

b074981e 的 4.00 s 原始帧和回放均显示横向偏差超限、实速 0 和已应用的 3.95 s 全制动。原始帧所带轨迹发布于 3.90 s。[旧读取器](../../../../S/tools/tad_sim/history.py#L119)按发布时间查找，会展示 4.00 s 发布、4.10 s 才首次入档的轨迹。两种时间语义须在 6.7–6.9 分开，不能将后者当作 3.95 s 控制器已收到的输入。旧档案只有栅格样点及多边形，没有完整栅格。

## 1.3 最小直道原生探测

执行 `python3 -B S/tools/tad_sim/probes/isolated.py straight`。脚本生成单参考线业务图、左借道规则及 OpenDRIVE，仅在独立试验进程用该图初始化旧转换器。两次独立启动已安装的 P1 route_map_server，分别通过 ROS 域 31 和 32 读取原图和回转图的 /json_route_map。域 30 运行原生协调器、Traffic、P1 和 C1，使用旧转换器的回转图，记录至约 5 s 主动结束。另用原生 txSimService 读取地图点列。输出目录包含 map.json、rules.json、hadmap.json、straight.svg、SDK 和调度日志。

[本次读回](straight.json)共 102 步。原生配置中 Traffic 有初始化和停止回执，启动时的 TADSIM_GLOBAL 提示未阻止本次加载。起点横纵误差小于 1 mm，终点平面误差约 12.4 mm。原生服务读到两条车道中心和三条边界，横向偏差约 0.25 mm。用原生路界点列与标线值生成[等比例俯视试样](straight.svg)并核对渲染。试样采用示意路面色，未验收桌面整窗。车道材质分别设置 asphalt、concrete，原生道路 mat 均为 0，不能据此区分材质或证明摩擦生效。车道 sl 均为 5，保留原值，不能替代规划限速读回。

| 输入 | P1 实际发布 | 对平台适配的影响 |
|---|---|---|
| 直接读取业务图 | 1 条边，路宽 6 m，车道宽 3 m，左右附加数 1/0，obstype=1，限速 1.5 m/s | 保留原参考线。另存的分方向借道规则未被该消息独立表达，不能从宽度或 obstype 推定 P1 已采用左借道权限 |
| 原生图经城区转换器回转 | 2 条边，各自路宽 3 m，左右均为 0，obstype=0，限速 1.5 m/s | 丢失附加车道及绕障类型，不能用回转图代替业务源图。第 3 组须按已确认设计直接接入业务图 |

上述短程运行只用于能力探测，未达终点，不计入首测或正式批次。

## 1.4 原生交通试验与清障缺口（初次探测）

从仓库根目录分别执行下列试验。将每次打印的工作目录按顺序代入检查脚本。每次使用独立的城区场景副本，额外全局 SDK 模块 Readback 直接订阅 TRAFFIC。检查脚本比对原生帧与 S 归档、原资料前后摘要及 Traffic 收包日志。

```bash
python3 -B S/tools/tad_sim/probes/isolated.py script
python3 -B S/tools/tad_sim/probes/isolated.py traffic
python3 -B S/tools/tad_sim/probes/isolated.py static
S/venv/bin/python -B S/tools/tad_sim/probes/check_world.py "$SCRIPT_DIR" "$TRAFFIC_DIR" "$STATIC_DIR"
```

[三次试验](world.json)各 222 帧、0–11.05 s。以下时间均为各消费方所在的 SDK 步，首次观测可能晚于引擎内部生效。

| 对照 | 原生世界、接收方与限制 |
|---|---|
| 脚本触发与未触发 | 828d1d33 中，1 号车预设 8.00 s 启动。Readback 在 8.05 s 读到 1.4 m/s，8.10 s 位置改变。规划 SDK 归档 8.10 s 首见速度。预置 2 号车 2.00 s 出现，50 s 启动条件未到，全程静止。预置定时出现不能证明临时新增 |
| 被拒 | 在临时 XML 副本中将 velocity 替换为 remove，S 的 [traffic_inputs](../../../../S/tools/tad_sim/native_scene.py#L131) 报未知动作。未发到引擎，不能推断引擎拒绝 |
| 运行中移动和未知 ID | 756ca469 开启 ManualVehicle 和相应日志，在 9.00–9.45 s 每 50 ms 向 TX_Manual_Vehicle 同发已有 1 号和未知 77 号车辆的位姿。原生记录 10 次每次 2 项。未出现 77 号车。1 号经纬度全程不变，9.05 s 瞬时速度约 12.42 m/s 不能证明移动成功。原 8 s 启动效果也未复现，不能直接启用此模式 |
| 静物生命周期 | 8a78213c 的静物 77 号请求 Cone、0.4 × 0.4 × 0.7 m，试填 start_t=2、end_t=7。静物从第 0 步就存在，超过 7 s 以及上述同 ID 车辆指令结束后仍在，222 帧位置和尺寸一致。静物 t 逐步增加 50，顶层 Traffic.time 始终为 0。原生类型返回 -1，未证实模型身份。S 归档从 50 ms 起连续 221 帧有静物 1073741901。两个试填字段未证明是受支持的生命周期接口 |

对照 TAD Sim v1.0.0 [交通订阅](https://github.com/Tencent/TAD_Sim/blob/v1.0.0/simcore/traffic/app/src/worldsim_sim_template.cpp)、[手动车辆处理](https://github.com/Tencent/TAD_Sim/blob/v1.0.0/simcore/traffic/app/manual_vehicle/tad_manual_vehicle_system.cpp)与[本地消息](../../../../S/vendor/tad-python-sdk-1.0.0/traffic.proto#L19)。协调器登记的交通输入包含主车定位、回放切换及车辆手动指令，未发现可直接调用的静物增删通道。该手动处理按 ID 匹配已有车辆。安装包中出现的车辆增删和 Kill 符号缺少桌面方案可调用的证据。以上结论限于已测接口，未验证厂商其他部署。

**初次探测结论。** 当时 Q7、Q11、Q18.2、Q18.7 和按运行状态清障的专项缺证。后续补充试验和分工确认见下文。禁止用画面隐藏、消息过滤、移出视野或中断数据证明清障。保留两条待审路径。

- S 在隔离环境增加由原生协调器调度的世界模块，仅拥有可编辑静物。需要调整原计划的静物归属，核对跨模块身份、时序、冲突和失联保护。应验证原生 Traffic 车辆能否感知这些静物，未验证前不能声称交通交互等价。统一世界真值供碰撞、感知和回放，并要求删除回执、持续有效的后续世界帧及下游更新。此试验不涉及替换厂商二进制。
- 保持全部静物由 Traffic 管理。先向厂商核实可用指令与版本，再评估扩展协议、引擎构建、打包分发与回归成本。未获授权前不改引擎。车辆和行人的任意编辑仍需另取证。

## 1.5 原生天气、暂停和步进

从仓库根目录执行以下命令，最后一条使用前两次分别打印的目录。核查 [SDK 帧、原生消息、ROS 回调与实际控制](runtime.json)。原始资料在各自临时目录的 world.jsonl、observed.jsonl、parameters.json 和 S/runs/tad-sim/runs/运行编号/ 下，仓库保留复现工具、参数及摘要。以下为能力试验，未实现正式界面。

```bash
python3 -B S/tools/tad_sim/probes/isolated.py clock
python3 -B S/tools/tad_sim/probes/isolated.py navigation
S/venv/bin/python -B S/tools/tad_sim/probes/check_runtime.py "$CLOCK_DIR" "$NAV_DIR"
```

| 操作 | 实际支持 | 缺证和影响 |
|---|---|---|
| 天气 | fa3aeb5c 的隔离配置注册发行版 Enviroment 及 libenvpb.so，周期 1 s。环境文件两条记录，50 ms 首读能见度 30000、干燥。4000 ms 配置的雨天在 5050 ms 首读能见度 120、雨型 1、强度 0.8。保留消息原始十六进制 | [envpb](https://github.com/Tencent/TAD_Sim/blob/v1.0.0/simcore/envpb/envpb.cpp) 按时间选择记录，[消息](https://github.com/Tencent/TAD_Sim/blob/v1.0.0/common/message/environment.proto)中能见度单位 m，降水强度单位 mm/h。仅证实定时环境消息。未校准编辑器强度换算，未证实运行中手改、渐变、渲染、附着或算法输入，不能推算已生效 |
| 世界暂停 | 5.55 s 原生暂停，单调墙钟超过 3 s 未新增世界帧。调用 [step](https://github.com/Tencent/TAD_Sim/blob/v1.0.0/simcore/framework/src/service/server_impl/http_session.cc) 一次再十次，逐步回读 5.60–6.10 s，原生与录制各增加 11 帧，停止发指令后仍暂停 | 5.60 s 出现 stale_state，门控拒绝并全制动，5.75 s 首次重新接受。不能把恢复后短时制动算作障碍反应。保留墙钟保护。叠加导航暂停、暂停编辑和连续运行等价性待测 |
| 导航暂停 | e61fa940 在 6.00 s 发布 /ui/pause，10.00 s 发布 /ui/continue，均为零值 PointStamped。move_base 有对应回调。实速由 0.705 m/s 降至 6.30 s 的 0，并保持至继续，10.10 s 首次恢复运动。横车在 8.10 s 已被规划 SDK 观测到运动 | 发送时刻取旁路最近时钟，回调日志未给精确仿真毫秒。零速首帧与按持续时间确认停稳是不同事件。本次未叠加其他停因 |

## 1.6 部署参数与逐通道取证

e61fa940 试验在私有 ROS 域通过 list_parameters 和 get_parameters 读取运行中的节点。[完整参数](parameters.json)含 P1 地图 14、全局规划 32、move_base 63、局部规划 145、局部决策 193 项，C1 控制 10 项。六个节点 use_sim_time 均为 true。C1 前视基础 0.5、上限 2.5、时间 0.8。有效值回读不证明每项都参与了该次运算，仍需第 2 组按包默认值、配置覆盖、环境注入分项核验。

| 通道与来源 | 本次可证实的事实 | 禁止据此推出 |
|---|---|---|
| /json_route_map 与地图服务 | route_map_server 发布，move_base 有订阅。另见 1.3 内容回读 | 规划已逐段采用方向和借道权限 |
| /chassis/odom、/pose、/chassis_info | S 发布。里程计订阅有 C1、LP、move_base，后两路由 LP 订阅 | 每一帧定位和底盘均被采用 |
| /perception/prediction/objects | S 发布，move_base、LD、S 自身有订阅。P1 的 [LD 输入快照](../../../../算法/P1/src/local_decision/src/dynamic_decision_ros_adapter.cpp#L1034) 有 147 条 received_perception=1，例中 objects=1、prediction_points=101。可证实 LD 有感知输入 | 147 次独立新消息、所有帧精确收取时刻、move_base 消费或每个目标参与决策 |
| /occupancy_grid、/segmented_cloud_pure | S 发布。栅格订阅有 LP 和 move_base，点云订阅有 LP 和 GP。152 条 LD 输出中 137 条地图有效，所查 occupancy_grid 数组均为空 | LD 摘要可以还原全部栅格，或证明每帧原始点云、栅格和遮挡均正确 |
| /crosscheck_control、/ui/traffic_state、/ui/traffic_state/reply | 旧城区固定输入，move_base 登记订阅和回复发布端。本次查询时回复无订阅者 | 已放行、正确访问号或许可有效期。专项仍须关闭旧固定输入 |
| /local_decision/local_decision_frame、/trajectory_infos | 旁路取得 LD 帧，有 3 条最高风险 ID 为 1。LP 发布轨迹，C1 与 S 有订阅 | 某个目标直接导致某次制动，或 C1 采用了特定轨迹帧 |
| /sim/task_context、/sim/control_lease、/sim/vehicle_geometry | S 发布，C1 有订阅 | 逐条授权或几何已生效 |
| /sim/control_cmd → /sim/applied_control → 车速 | C1 发出控制请求，S [门控和车辆推进](../../../../S/adapter/tad_ros_runtime.py#L590)后发布实际控制。观测到 305 个不同请求，258 个应用回执中 46 个禁止控制，212 个接受项全部按场景代次、任务号、源序号及三项执行量匹配，应用帧与归档一致 | 每个请求均执行，或应用回执来自 C1。旁路在发车后接入，计数仅限采样区间 |

例中请求 140 在仿真 6.05 s 全制动，第 123 帧 6.10 s 接受，实速 0.567 m/s，下一帧 0.417 m/s。原始 ROS 时戳比 SDK 多 1 秒。停止试验后五个 P1 进程日志先记录退出信号，随后启动器报告退出码 -2。保留该退出状态，不能把人工中止的试验计作任务成功。

**反例。** 私有域 33 只有 s_readback 节点，复用 [S 实际回调](../../../../S/adapter/tad_ros_runtime.py#L239)自行发布并订阅空目标数组。perception_rx 得到 1000 ms 和 only_s，P1 消费证据为空。因此订阅关系、S 自收及旁路观测单列，不能填入 P1 接收时间。正式验收仍缺少点云、栅格及各通道逐帧消费证明。

## 1.4 补充试验 · 单主车可撤路障

2026-12-17 用户授权仅在隔离环境试验。使用 [100 m 试验直道](straight.json)，无其他交通参与者，P1/C1 采用原安装包。独立 SDK 模块 [ProbeBarrier](../../../../S/tools/tad_sim/probes/barrier.py) 持有可编辑静物，发布 S_PROBE_STATIC。通过私有目录逐步读取上一步主车真值。隔离副本的 [主车 SDK 入口](../../../../S/tools/tad_sim/probes/barrier_ego.py) 将静物与原生 TRAFFIC 合并，继续使用原有碰撞计算、ROS 感知及归档。启动后第一步外，缺包、错代和非前一步数据中止试验。没有从原生 TRAFFIC 中过滤物体。试验车辆和插件的启动入口仅在临时副本配置。

[试验结果与回放关键帧](barrier.json) · [1,176 帧明细](barrier.csv)。运行编号 74bcfd455fac4ec3bd38c97588e512f0。表中时间为仿真秒，明细首列为毫秒。空值表示没有对应值或未采到，0 表示已读到零值。原始工作目录为 `/tmp/s-probe-7fg39od5`，原始录制位于其中 S/runs/tad-sim/runs/运行编号/，供本机临时复核。

| 时刻 | 事件及证据 |
|---|---|
| 1.00 → 1.05 | 试验模块新增 77 号路障，主车下一步读到静物 1073741901。中心 (50, 1.5) m，长 2 m、宽 6 m，试验高度取 1 m |
| 24.65 → 25.65 | 主车已起步。试验用后轴纵向在 [23, 49) m 作为接近条件。首次满足连续低速的起点为 24.65 s，保持 1 s 确认停稳。后轴约 29.485 m，最小净距 17.747 m。记录为 planner_stop，单凭停因码无法证明唯一因果 |
| 30.65 → 30.70 | 连续 5 s 等待届满。模块读取 30.65 s 主车真值，在 30.70 s 删除持有的实体并发布空集合。这一步主车还在使用 30.65 s 状态 |
| 30.75 | 主车收到有效空集合，回放中实体消失，净距变为空。旁路观测对象 1 → 0、点云 160 → 0、占用格 4961 → 0。此后每一帧均无路障。删除条件满足与主车首次观测相隔两步 |
| 31.05 → 54.50 | 实速重新高于 0.05 m/s，随后整车通过原有路障远端。回放无碰撞。将原路障轮廓放回实测通过位置作几何对照，净距为 0。未实车撞击。58.75 s 后轴到 56.08 m 后主动结束，档案标为中断，未测到终点 |

**适用边界。** 协调器中主车订阅 TRAFFIC 和 S_PROBE_STATIC，Traffic 模块没有订阅后者。因此只证实 S 管理的这道静物在单主车世界被移除。未覆盖原生静物删除、其他车辆或行人对它的响应、任意移动或编辑器渲染。物体存在期间有 8 帧点云 162 点，按归档轮廓复算，浮点平移使两条边各多采一点。0 ms 缺对象旁路采样，新增至整车通过期间三路连续。对象和点云在 1.05 s 就可见，栅格 18.85 s 才首次占用。需先按 Q18.5 统一裁剪。旁路数据未证明 P1 逐帧消费。本次保留旧直道转换和输入方式，不作为正式场景 C 或七项验收证据。

```bash
python3 -B S/tools/tad_sim/probes/isolated.py barrier
S/venv/bin/python -B S/tools/tad_sim/probes/check_barrier.py "$BARRIER_DIR"
S/venv/bin/python -B S/tools/tad_sim/probes/check_barrier.py "$BARRIER_DIR" --csv
S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim/probes/check_join.py
```

将第一条打印的路径代入 BARRIER_DIR。检查器按真实采样确定停车、删除及通过时刻，不保证不同运行的调度延迟完全相同。离线测试包含 14 s 超阈重置到 20.05 s 触发、倒向低速、未起步、跨代、断流、静物重号及保留原生实体。

## 1.4 同场对照与分工确认

用户确认只有主车运行待测算法，允许 S 的可编辑路障与原生脚本交通同场。此决定取代上文试验前的待选路径，已写入[现行设计](../design.md)。Traffic 无须为这类路障额外规划避让，场景要求的脚本停车仍须实测。

[同一横车脚本对照](mixed.json)中，b63350d2 无临时路障，b151251e 有路障。两次原生场景摘要相同。主车 SDK 在 8.10 s 首见横车启动，0.05–14.00 s 共 280 个同一时刻的经纬度、朝向和速度逐帧一致。

| S 动作时刻 | 主车回读 | 实测结果 |
|---|---|---|
| 2.00 s | 2.05 s | 横车前方增加 1 × 2 m 路障，落点无重叠 |
| 3.00 s | 3.05 s | 移到横车位置会重叠，拒绝，原实体位置不变 |
| 5.00 s | 5.05 s | 沿同一方向平移 4 m，回读新位置 |
| 9.95–12.50 s | 52 帧 | 1 号横车与 1073741901 号路障的轮廓相交，实速 1.4 m/s。按双方身份和坐标记录，主车无碰撞。52 帧属于同一次持续接触 |
| 12.50 s | 12.55 s | 路障删除，接触结束。回放核对事件、实体和碰撞帧 |

第一次并行试验互相出现在宿主进程快照中，文件摘要相同，进程不一致。该轮不计入结果。脚本增加排他锁，按顺序重跑后两次文件与进程快照均一致。试验仅验证固定方向平移及同场取证，参考上一步主车真值，主车包络使用保守矩形。通用旋转扫掠、动作提交时复检、全场景接入与界面仍归 4.3 等后续任务。原生交通任意增删和移动的局限保留。

```bash
python3 -B S/tools/tad_sim/probes/isolated.py mixed_base
python3 -B S/tools/tad_sim/probes/isolated.py mixed
S/venv/bin/python -B S/tools/tad_sim/probes/check_mixed.py "$BASE_DIR" "$MIXED_DIR"
```

将前两条打印的目录依次代入 BASE_DIR、MIXED_DIR。

## 2.1 场景尺寸隔离与修正

在发行版自带的 txSimService 上通过 /openscene/v2、/savescene/v2 复现问题。对照 [v1.0.0 场景写入代码](https://github.com/Tencent/TAD_Sim/blob/v1.0.0/simcore/map_server/hadmap_server/map_parser/src/xml_parser/entity/simulation.cpp#L1096-L1104)，原生保存把中心 x、y、z 分别写入高、长、宽。四份桌面及调度车型目录中的尺寸正确。原始试验还发现该服务实际返回 id，桌面保留 sceneid 兼容读取。缺失副本地图时准备会拒绝，补齐隔离目录后重试。

[原生实测](geometry.json)包含修正差异、原件摘要、修正副本摘要及重置测量。两份原件未变，另存副本重开后长、宽、高分别为 2.587439、1.426981、2.477000 m，SDK 轴距 1.198997 m，参考点为后轴中心。运行 502f47d8 取得 62 个 SDK 步后主动停止。解析 [VehicleGeometoryList](https://github.com/Tencent/TAD_Sim/blob/v1.0.0/common/message/vehicle_geometry.proto) 的参考点、车头、挂车、中心和标量，保留原始测量。序列化舍入容差取 0.00001 m。旧示例未声明中心和尺寸时只在运行副本补入。字段部分缺失、其他错值和目录失配不自动纠正。

桌面通过 /api/scenes/geometry 检查旧场景，已知错写允许另存原生副本。保存前校验名称、编号和旧值，保存成功后凭一次性标识检查同一场景，临时文件核验后原子替换。原生服务写入和后续校验分两步，后一步失败时禁止按已修正发车。当前覆盖 T100 单车头 SIM，XOSC 通过原有原生转换流程后进行发车核验。已检查打补丁后的原生脚本语法及后端实际保存链路，尚未在可见窗口点击另存弹窗。

```bash
python3 -B S/tools/tad_sim/probes/isolated.py geometry
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim/test_ego_geometry.py
python3 -B S/tools/tad_sim/probes/check_legacy.py
```

## 2.2 冻结包与完整版本

[完整交付摘要及注册身份](../../../../S/tools/tad_sim/frozen_modules.json)分别固定 P1.0.0 和 C1.0.0。校验交付包的原始文件、解包后的安装树、启动入口、参数和 ROS 消息定义，再对照独立安装的源树与构建，原包及已安装记录不改写。包内无源码时，源码摘要来自清单，须以已安装源树或冻结身份交叉核验。

运行 `PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim/test_version_identity.py`。本机五项均执行且通过。两个冻结包逐项一致。旧测试包无完整版本映射。临时构造的 C3.1.0、C3.2.0 使用真实协议定义和不可用于实跑的测试入口，覆盖重复导入、同号异构建、异名占用相同版本、冒用冻结版本及协议冲突。试验包只在测试目录中存在。

## 2.3–2.5 主车配置、启动参数和调度恢复

使用临时 SQLite 库验证同一 T100 在两个场景中的保存、改名、另存、版本切回、默认值变更及批量覆盖。两个并发保存请求只有一个能写入相同修订。旧组合歧义保留原名，发车时禁止回退。缺包可读，重新导入原包后重新检查。校验依据包括 C1 的 TrackerConfig 和 P1 的 RoutePlannerConfig。未声明可编辑范围的项按原值保留，不能通过调参改写车型或时钟。旧记录中 405 项固定参数与[运行回读](parameters.json)逐项同值同类型，另有 5 项任务注入和 47 项 ROS 服务质量设置。

[隔离实跑](binding.json)使用城区横车穿行副本，分别将规划 d_line 和控制 lookahead_base 设为 3.20 m、0.60 m。只修改手动试验配置。重置后核对两份 SDK 回执和原生调度选择，核实五个规划进程及独立跟踪器。仿真 2.75 s 时实际进程 410 项参数与预期相符，2.80 s 下发任务，5 s 后主动停止。试验前后受保护数据一致。用不同方案编号的独立测试验证加载取消、调度异常和回滚。故意移除原方案后恢复失败，重新打开调度库也无法继续发车。

```bash
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim/test_{ego_config,module_parameters,module_binding,live_session,ego_geometry}.py
python3 -B S/tools/tad_sim/probes/isolated.py binding
```

## 2.6 原生桌面实测

用隔离的用户目录和 S 副本启动原生 Electron 1.0.0，由 [verify.mjs](../../../../S/tools/tad_sim/desktop/verify.mjs) 操作实际窗口。窗口、协调器及场景服务已退出。第二个完整规划版本 P3.1.0 由 [window_fixture.py](../../../../S/tools/tad_sim/probes/window_fixture.py) 在临时目录创建，仅验证界面、默认值、参数和插件比较，不可运行。未给旧 P2/C2 补版本号。

- [分类管理](desktop/分类管理.png)可导入已校验的包。[版本详情](desktop/版本详情.png)、[版本默认参数](desktop/版本默认.png)及[版本对比](desktop/版本对比.png)独立打开。移开临时 C1 目录后看到[缺包提示](desktop/缺包提示.png)，导入原发行包后再次打开，两项恢复兼容。未出现保存组合与应用入口。
- 在[横车穿行的算法配置](desktop/配置检查.png)里分别用中文和原名搜索。检查[2.60 m 冲突](desktop/前视冲突.png)、[仅看修改](desktop/前视差异.png)、单项及整模块恢复、取消和确定。保存前读库为 0.50 m，保存后 0.60 m。打开路口转弯仍是 0.50 m。回到原场景是 0.60 m，恢复默认并保存后为 0.50 m。
- 将 41 号横车穿行改为测试规划版本，另存为 43 号副本，读库核实二者均为测试版本。只在副本切回 P1.0.0 后，41 仍为 P3.1.0，42 和 43 为 P1.0.0，三者控制均为 C1.0.0。改变测试版本的默认参数和默认选择，确认[已保存场景保持原值](desktop/默认版本隔离.png)，随后恢复全局默认选择。[分项记录与最终读库](desktop/checks.json)
- 独立副本中按顺序执行窗口动作 catalog、open 横车穿行、inspect-config select、parameters、open 路口转弯、check-restore。在副本中临时移开 C1 并生成界面对照包，再执行 repair、open 横车穿行、check-restore reset、configure test P3.1.0 C1.0.0、savecopy 测试主车副本、configure test P1.0.0 C1.0.0、defaults-test。原生保存成功弹窗会遮挡按钮，驱动现会先关闭成功提示。

## 3.1–3.2 业务路网与原生地图

导入保留原始字节与独立的 simulation.json。物理道路只按已确认的归属分组，同层参考线不自动补路面或连接。源图中的 P1 map4.json 有 24 条参考线，l_27 与 l_23 的平面位置一致，高程分别为 7 和 3.5 m。P1 当前 [地图服务](../../../../算法/P1/src/route_map_server/src/map_parser.cpp#L175) 将节点高程归零。导入保留原高程并记录不一致，l_11 和 l_17 缺宽也单列。无地理原点的地图采用经度 121、纬度 31 的仿真投影原点，标为 local_only，不作实地定位。

[六段对照](site.json)使用单向入口、直行及左转连接边、两个出口和独立变宽段。实际 txSimService 返回 4 条道路和 2 条车道连接。按原路段 ID、车道、路口、前后继及首尾坐标比对，端点偏差均小于 5 mm。原生路口连接数据未给出宽度、限速。普通路段的 sl 字段为 5，原图限速为 1.5 m/s，不能据此证明限速精确一致。宽度从 3 增至 5 m 的 taper 在原生端正确变化，规划仍收到 3 m，审计列出冲突，不得计为通过。

运行 ebe1be12 实测 112 步，2.15 s 下发任务，超过 5.5 s 主动停止，随后切回城区准备并释放。六条边的规划字段取自同一运行内 /callroutemap 的空请求回复，逐项核对源图和 /json_route_map。核对 [GP 获取地图的调用](../../../../算法/P1/src/route_planner/src/route_planner.cpp#L756) 和当前进程的日志回执，GP 确认收到 8 节点 6 边 0 区域。GP 自身未逐段打印数值，不能把服务端数据称为 GP 内部逐字段日志。

```bash
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/maps/test_business_map.py S/maps/test_site_map.py
python3 -B S/tools/tad_sim/probes/isolated.py roads
python3 -B S/tools/tad_sim/probes/check_roads.py PROBE_DIR
```

## 3.3　业务地图副本

在独立桌面启动后运行 `node S/tools/tad_sim/desktop/verify.mjs map-edit`。脚本用 editing.py 生成三段原件，操作实际工具栏“图”按钮、文件选择器、属性栏和 SVG 控制点，下载两份文件并重新导入，核对原件逐字节不变。删除 bridge 后出现[两组断路并拒绝发布](editor/删除连接边.png)，恢复上一版后 v7 发布，重导为新副本 v1，[宽度与限速](editor/地图副本重导.png)、[曲线](editor/曲线控制点.png)和完整内容身份均一致。复验时将虚线从参考线调整到与 OpenDRIVE 一致的首车道右界，[第二次重导](editor/第二次重导.png)的业务地图字节相同，建筑随机编号独立。

以首次真实下载的 [map.json](editor/map.json) 和 [simulation.json](editor/simulation.json) 做隔离运行 [0a0f7af5](editor-check.json)。主车任务在第一段，SDK 运行 111 步后手动结束。GP 日志收到四个节点三条边。地图话题与 GP 所用查询服务的字段及采样点一致。校验 2.5 m、0.8 m/s、方向 108、连接关系及 517 个曲线点，按相同累计弧长比例双向插值比较，最大差异小于 1e-12 m。1 cm 为采样对照的工程检查值，与专项性能门限分开。建筑为装饰，连通分量为弱连通性，不能由此推定所有方向或整车都能通过。

```bash
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/maps
python3 -B S/tools/tad_sim/probes/isolated.py editing
PYTHONPATH=S/maps:S/tools/tad_sim S/venv/bin/python -B S/tools/tad_sim/probes/editing.py PROBE_DIR
```

## 3.4　地图引用、升级和回放

[版本对照](map-versions.json)中运行 f489cd1a 在 4 m 宽道路录制，到 4 s 后手动停止。场景甲升级至平移 3 m、缩窄到 2.5 m 的 v4，乙保留 v2。甲起点由 (10, 0) 移至 (10, 3)。读取旧录制 3.00 s 的回放数据仍使用旧版 OpenDRIVE、4 m 车道和原快照，录制数据库摘要不变。

桌面用 `node S/tools/tad_sim/desktop/verify.mjs map-versions` 创建两个原生场景，检查[差异与定位预览](editor/场景版本预览.png)、[单独升级](editor/单个场景更新.png)及[原生重开](editor/编辑器-路段复验924166甲.png)。最初仅修改数据库路径时原生窗口报文件不存在。核对 Tencent v1.0.0 parser_json.cpp 的 XmlToJson 后改为保留同名 .sim 入口，用事务日志另存修订并在索引提交失败时恢复。重开截图在加载遮罩消失后补取。用该桌面另存的原生输入核对 after_save，两个场景分别引用 v4 和 v2。

测试覆盖道路平移和转向、两种定位切换、固定月台不动、引用路段拆分与删除、越界、轮廓重叠、过期请求、批量失败回滚、S 路障位置和旧录制。新建场景默认最新发布版。原生编辑后若有仅用原生车道、路线描述而未建立业务参考线对应关系的交通对象，标出相关编号并阻止覆盖。当前不自动猜测车道关系。

```bash
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/maps/test_map_positions.py
python3 -B S/tools/tad_sim/probes/isolated.py map_versions
```

## 4.3　正式执行链路中的可编辑路障

[实跑结果](production-world.json)使用原生调度器、S 的正常 T100 SDK 入口和冻结的 P1/C1，未加载临时试验模块。复制横车脚本，在隔离副本中加入 13 s 速度目标 0。对照组 432c27de 和路障组 b3d3e81b 使用相同原生场景，均在 14 s 后主动停止。0.05–14.00 s 共 280 帧的横车原生经纬度、朝向、车速逐帧差值均为零。8.00 s 启动条件，8.10 s 首次观测到目标车速。13.00 s 脚本停车条件，13.05 s 首次观测到实速为零。无原生动作生效回执，生效时刻留空。

S 在同一 SDK 步中独立维护可编辑静物，按当步主车位姿和实际收到的 Traffic 对象检查落点与扫掠。Traffic 对象时间比 SDK 观测早一拍，保留各自时间。路障 77 在 2 s 加入，3 s 移动冲突被拒且位置不变，5 s 合法移动。9.95–12.50 s 共 52 帧横车接触，横车速度均为 1.4 m/s，主车未碰撞。12.50 s 最后一帧接触发生在动作前，撤除后同一帧世界实体及 S 自订阅的对象消息已清空该编号，下一帧无接触。复验曾因原断言漏计撤除步的接触失败，已核对该帧的前后顺序并固定起止帧断言。逐帧存档和回放抽查一致。另将两次人工动作转为事件保存到隔离副本，原录制库摘要未变。

检查了延迟到达的同号旧指令、重复请求、同一步多次变更、世界包缺失、错代、Traffic 丢帧、首次碰撞与移除同帧、旋转扫掠。未测所有原生脚本条件；此项验证单一绝对时间速度动作。主车完整感知及消费仍由首测验证。操作格式见[说明](../../../../S/tools/tad_sim/WORLD.md)。

```bash
python3 -B S/tools/tad_sim/probes/isolated.py production_world
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim S/maps S/adapter S/tools/tad_sim/probes/check_join.py --disable-warnings --tb=short
```

本次回归 110 项通过，用时 77.92 s。

## 3.5 综合测试场

在业务地图中选「新建园区」，调整[几何参数](editor/园区参数.png)，生成独立副本并[发布版本](editor/园区路网.png)。配置、专项区和路线保存在地图的 `s_yard` 中。运行 `python3 -B S/tools/tad_sim/probes/isolated.py yard` 复验[逐组读数与加载摘要](yard.json)。最后一次单独运行时受保护文件和服务清单均未变。一次并行开窗导致服务清单变化的结果已排除。

11 张地图均由 P1 地图服务读回 65 段，逐段核对端点、方向、限速和车道宽度。原生服务返回 27 条车道连接，分别找到了普通、停车、让行和受控路口的直行连接。通道设定值 1.6–2.6 m，每步 0.1 m，原生左右边线间距误差均小于 0.005 m。外环闭合，窄通道、靠台和对向支路均按拓扑接入外环。

本项只核对几何和连接。未验证整车掉头、跨区行驶及路口规则执行。建筑为补充轮廓。两段渐变与 P1 固定宽度有差异，静态障碍段的左借道与跨线授权尚未证明能在 P1 中等价执行，三段保留落点阻断。

## 3.9 场景快照

`python3 -B S/tools/tad_sim/probes/isolated.py map_versions` 在隔离资料中准备同一场景两次，分别开启和关闭录制。[be5f6715 与第二次准备](sealed.json)的快照标识同为 99303d21…，运行请求各自独立。实跑后改图，重开原录制仍定位到原图。组合快照清单保存原生资源摘要、任务和 S 配置及模块绑定，SDK 另核对工作副本。旧版清单仍按原格式读取。

`test_config_transfer.py` 覆盖 90 kB 原生依赖、中文分段、缺块、重号、总摘要、提交中断、重开及外部改写。HTTP 处理器拒绝超限单包，只有分段完整后才调用保存。共享同图的不同业务配置和绑定产生不同快照标识。`test_navigation_goal.py` 验证途经点与终点重合时保持原始点列，另存重合下标，不能仅凭到达推断车辆经过弯道。

## 3.8 起点轮廓

`python3 -B S/tools/tad_sim/probes/isolated.py start_pose` 在真实 SDK 上加载跨线反向的后轴位姿 (10, 1.5, π)。[原生回读与结果](start-pose.json)中 96ceaeda 首帧与保存值一致，2150 ms 派发。P1 随后返回「全局规划未找到可行路线」及 feedback 21，46 步，无碰撞，保留为算法失败。另在 489b8e0f 临时加载副本中将初始角度增加 0.01 rad，SDK 重置拒绝该差异。两个角度比较按模 2π 处理。

`S/maps/test_start_area.py` 检查非对称车身、跨线、反向、路面内部空洞、车角越界、初始重叠和 SDK 回读。原地图升级样例偏移 0.5 m、偏航 0.1 rad，在路宽缩至 2.5 m 后有约 0.101 m² 车身越界。保留该反例并验证预览阻断，再明确将偏移改为 0.25 m 测试正常升级。没有自动吸附。

复核补测了城区车道 `-1/6030/-1` 的弯道采样接缝。仅在同一车道相接处拼接，保留真实空洞。另测主车加载时向前偏移 0.02 m，虽小于 0.03 m 回读容差，实际车头已碰到初始路障，仍须拒绝。若 0 ms 必需路障因重叠或原生数据缺失无法投放，禁止空场继续。

## 3.7 业务元素

按 [S 的编辑说明](../../../../S/README.md)在临时窗口运行 `verify.mjs elements`，实测[绘制区域、入口线和停车点](editor/业务元素绘制.png)、[禁用前查看影响](editor/禁用引用.png)、[重开问题草稿](editor/业务草稿.png)并修复。接着用 `verify.mjs draft-gate` 暂时禁用该停车点，真实 `/api/v2/prepare` [返回 400](editor/draft-gate.json)，没有新增运行，测试后还原场景覆盖。

`S/maps/test_business_elements.py` 使用同一份原图，基础停车距离 3 m、场景 5 m、新版 4 m。检查未决冲突禁止更新、分别选择场景和地图、另一场景仍为 3 m、区域形状继承、失效引用、事件循环及错区许可的目标检查。该项覆盖编辑与配置检查。事件执行、算法实际接收和车辆响应由 4.1–4.4 单独验证。

## 直道权限回读

`python3 -B S/tools/tad_sim/probes/isolated.py permission` 在 100 m 校准直道上以 `obstype=1`、左附加 1、右附加 0、每道 3 m 运行。原生两车道，GP 一条参考线。[短跑 64b85071](permission.json) 共 112 步，2100 ms 派发。旁路订阅的两种消息均来自 move_base，126 次有效宽度记录均为左 3、右 0、总宽 3 m，126 条车道记录均允许向左和向右换道。LD 的 `OnRoadWidth` 日志同值 126 次。此处是内部消息观测，未测车辆越线行为。另见 [宽度换算](../../../../算法/P1/src/move_base/src/move_base.cpp#L4048)和[双向标志](../../../../算法/P1/src/move_base/src/move_base.cpp#L4187)。该短跑不计入 A/B/C 验收。

## 3.6 测试区

右上角地图工具栏选择全景、专项或「新建测试区」。在「管理测试区」调整范围、改名或排序。在「所属测试区」选定并保存场景归属。创建业务地图场景默认继承正在浏览的同一地图的测试区，可另选。删除有引用的区域须选择转移目标。视野范围用经纬度保存，归属用场景编号与独立地图副本区分。

隔离窗口运行 `verify.mjs zones`、`zone-drive 横车穿行 P1.0.0 C1.0.0`、`yard-zone`。城区测试覆盖[框选](editor/路段框选.png)和[重开](editor/重开测试区.png)。在 1.8 m 园区的窄道场景中[浏览月台](editor/浏览月台.png)，[重开回到窄通道](editor/园区归属复验.png)。两场景转移、过期引用数量、排序、改名与原件摘要见 `S/maps/test_view_zones.py`。

调用 `python3 -B S/tools/tad_sim/probes/check_zones.py <隔离副本的 S/runs/tad-sim>` 对照[运行中的相机位置](editor/运行中切换测试区.png)和[实录](zones.json)。0–2900 ms 共 59 帧，每步 50 ms，2000 ms 下发任务。2550、2650、2700 ms 的视野变化保留同一个原生地图对象、场景、任务起始时刻、所属区和运行编号。手动结束短跑，仅检查切换连续性。

## 4.1 仿真时钟及事件依赖

运行 `python3 -B S/tools/tad_sim/probes/isolated.py event_clock`。在隔离副本 `/tmp/s-probe-f10gblbd` 的 [7415ba0b 记录](events.json)中，82 帧实录从零开始。连续低速 500 ms 后放置路障 73，等待确认后延迟 350 ms 移至 x = 51 m。850 ms 完成后触发撤障，1050 ms 读回实体为空。逐帧对照历史库中实体、请求及 SDK 世界回读。该回读仅代表世界观测，主车感知与算法接收需分开核查。

`S/adapter/test_scene_events.py` 检查八类触发、组合、重复上限、时空漂移与依赖。模拟反馈中 8100 ms 首次观测保留空生效时刻，8300 或 9000 ms 抵达后分别于 10300 或 11000 ms 继续。未到达、被拒及无反馈均不会派发依赖动作。这部分是调度测试，未证明原生行人能按动态指令执行。

## 4.2 事件编辑和执行节点

在新的隔离副本 `/tmp/s-window-niu71pv7` 启动桌面，使用 1200 × 720 窗口依次运行下列验收。第一轮在该尺寸发现原生标签栏遮挡业务元素，已缩短标签间距。长链自动分行。主车配置弹窗开启动画曾引起鼠标落点变化，重试后完成，验收脚本增加等待。

```bash
driver=/home/leador/planning-sim-dev/S/tools/tad_sim/desktop/verify.mjs
node_bin=/usr/lib/chatgpt/resources/cua_node/bin/node
"$node_bin" "$driver" events
"$node_bin" "$driver" event-drive 横车穿行 P1.0.0 C1.0.0
"$node_bin" "$driver" event-replay 2510f096cd46a4e8fd40b99d9a8a1ada
"$node_bin" "$driver" edit 横车穿行
"$node_bin" "$driver" elements
"$node_bin" "$driver" draft-gate
```

重测时将 event-replay 的编号换成本次 event-drive 输出。验证地图取点、组合条件、依赖连线、属性修改、撤销及重做，另画一条触发线并关联 1 号车，[禁用副本](editor/事件副本.png)后保存重开。删除副本，再构造并重开[循环依赖草稿](editor/循环动作草稿.png)。修复后[重开节点](editor/事件节点重开.png)，保留 1900 m 距离、等待条件、2000 ms 延时及原车。业务元素入口复测正常，禁用停车点后准备请求返回 400，未新增运行。按 4.3 命令全套回归 133 项通过，用时 80.19 s。随后增加禁用副本不会派发、删除后共享对象不变的测试，重跑 `S/adapter/test_scene_events.py` 和 `S/maps/test_business_elements.py`，9 项通过。

[输入摘要、实际指令及回放状态](editor/event-editor.json)对应隔离目录 `S/runs/tad-sim/runs/2510f096cd46a4e8fd40b99d9a8a1ada`。共 94 帧，0–4650 ms，主动停止。逐帧读取 history.db，世界中仅在 1000–3950 ms 有 S 路障 1。1000 ms 满足组合条件，1500 ms [尚未满足结果条件](editor/事件回放1500.png)，2000 ms [进入延时](editor/事件运行计时.png)，4000 ms 撤障，[4050 ms 仍可查到完成](editor/事件回放4050.png)，倒拖到 950 ms 所有高亮清空。这里用仿真时刻作为等待条件，仅验证事件编辑、实际路障及帧同步。原生交通动态调速仅允许保留草稿并显示阻断，未用路障结果推断行人到岛或脚本响应。

## 4.4 区域许可与旧城区隔离

使用私有直道 10 → 37 m 和凹形 s_17，两次入区经过西、东两条入口线，停车点为 18、29 m。两次均主动停止，属于平台探测，不计入 Q23。运行目录分别为 `/tmp/s-probe-zu35ysnc`、`/tmp/s-probe-661rg5sy`，原始帧在各目录的 `S/runs/tad-sim/runs/<token>/history.db`。源文件保护摘要及服务清单前后一致。复测将输出目录代入检查命令。

```bash
python3 -B S/tools/tad_sim/probes/isolated.py permits
python3 -B S/tools/tad_sim/probes/isolated.py expired
python3 -B S/tools/tad_sim/probes/check_permits.py "$PROBE_DIR"
```

检查器逐帧检查 50 ms 连续性和无固定输入，交叉核对地图话题与服务、P1 路径拆段、事件索引、发送及回显原文、日志字节偏移、状态与实速。下列时刻均为仿真秒，日志为首次读到的时刻。状态 5 为 P1 报告区域等待，起步取随后实速绝对值首次超过 0.05 m/s。

| 运行及入口 | 输入及回显 | 等待、放行日志、状态 1、起步 |
|---|---|---|
| [7063c24a 西](permit-reentry.json) | 7.10 提前发，P1 推区 XXXX。8.60 入区不发。20.00、20.10、20.20 限次错区 18，均无回显，回调记录 traffic_run_=0，实速 0。20.70 单发 17，回显 #5 | 18.90、20.75、20.80、20.95 |
| 7063c24a 东 | 29.90 重入，38.90 起每 100 ms 周期错区，250 ms 内 3 次，仍静止。39.60 重播 #5，回显候选 [5,9]。40.30 标记过期及 41.00 至应答时已经移动 | 38.80、39.65、39.70、39.85 |
| [7e6afa2f 西](permit-expired.json) | 为排除已恢复的影响，另在静止等待中 19.25 发送标记 0 ms 过期的 17，回显 #5 | 17.45、19.30、19.35、19.50 |
| 7e6afa2f 东 | 错区周期发送后仍在等待，38.10 起每 100 ms 至应答，同帧收到 #9，未重发 | 37.30、38.20、38.20、38.40 |

P1 仅匹配编号，无法核验访问或有效期。重入重播和过期两项均发生通行，不能认作按访问有效性检查通过。单一状态会遮蔽并存停因。两次无其他交通者，未验证行人停因或 Q23 的环路专项。首轮探测 c571b89e 用于定位回调和处理帧混用，复核后分别存储并保留步尾回调。边界压线、同帧同号歧义、应答与超时同帧、停止条件与拒绝回读篡改见 `S/adapter/test_traffic_permits.py`。旧入口 1 和 48 以及新入口禁用对照见 `test_ready_deadline.py`。

## 4.5 独立暂停与冻结编辑（首轮验证）

在临时桌面副本 `/tmp/s-window-umhx67dr` 运行 `verify.mjs pause-drive 横车穿行 P1.0.0 C1.0.0`。首次加载遮罩和配置弹窗动画各中断一次鼠标定位，打开后重试成功。[窗口操作记录](editor/paused.json)与[实际截图](editor/导航暂停与世界步进.png)对应 5e05f9bcb74d87742e3e854d6a85d245，共 183 帧。6.35 s 发送 /ui/pause，7.20 s 已停稳，单步到 7.25 s，再推进 0.5 s 到 7.75 s，三帧状态均为 2、实速均为零。恢复世界后状态仍为 2。8.75 s 另发 /ui/continue，9.05 s 状态 1、实速 0.078 m/s。此窗口在新增租约年龄与冻结事件修改之前验证，已关闭。

从仓库根目录执行 `python3 -B S/tools/tad_sim/probes/isolated.py paused`。最终[命令与逐帧实测](paused.json)来自 `/tmp/s-probe-1du8t5j3/S/runs/tad-sim/runs/36b33ab6108041a5ab3d792d40872b80/history.db`，251 帧，主动结束。原生场景文件逐字节未变，原保护目录与服务未变。以单次的连续四段各 0.5 s 对比同一脚本车匀速区间，不能推广到其他轨迹。

| 区间 | 回读 |
|---|---|
| 8.55–9.05 s 连续运行 | P1 暂停状态 2，主车静止，原生横车累计行驶约 0.69997 m |
| 9.05 s 世界冻结 | 撤销路障 71、保留 72、同位置另加 73、添加未触发事件。墙钟超过 3 秒，无仿真步。此前各帧及原始清单均无事件覆盖 |
| 9.10–9.55 s 十次单步 | 重发相同请求号无额外步。首步 72 生效一次，73 因重叠拒绝。租约墙钟年龄 3095 ms、仿真年龄 0，控制门控拒绝，9.30 s 重新接受。横车累计约 0.69997 m，主车静止 |
| 9.60–10.05 s 一次前进 500 ms | 十个中间帧全部入库。9.60 s 新事件尝试撤除 71，按实际不存在拒绝。已触发事件拒绝再改。横车累计约 0.69997 m，主车静止 |
| 10.05–10.55 s 恢复世界 | 横车累计约 0.69997 m，主车保持暂停。单独继续导航后 12.45 s 实速 0.591 m/s，状态 1 |

复核修正暂停回执唤醒与立即步进竞争，冻结请求绑定冻结帧，禁止失效任务下发。回归见 `test_paused.py`。冻结编辑现有路障、人工触发、未触发的事件及撤销已接通。新增与修改事件通过本机接口实测，未验证完整窗口编辑。临时加入横穿行人和动态脚本车尚未验证。原生 Traffic 已有车辆的预设运动和 S 路障均不能作为该项通过依据。天气、感知与调参按各通道另验。

### 4.5 补测临时交通与原有对象同场

在独立窗口副本 `/tmp/s-window-_b9dp0u7` 执行 `verify.mjs temporary-drive 横车穿行 P1.0.0 C1.0.0`。[操作记录](editor/temporary-drive-横车穿行-P1.0.0-C1.0.0.json)对应 cbaa846afa811abb5709ef0378769f34，共 200 帧。暂停导航后于 6.15 s 冻结，[预览行人](editor/冻结预览横穿行人.png)、撤销、重新添加行人和车辆。冻结帧没有临时对象，6.20 s 单步后各一，推进半秒至 [6.70 s](editor/冻结步进两路交通.png)，主车状态 2、实速 0。恢复世界再继续导航，9.80 s 状态 1、实速 0.063 m/s。该窗口验证操作流程，已关闭。

初次隔离检查器的局部变量覆盖导致校验中断。修正后在 `/tmp/s-probe-d8tv4rn2` 跑通，另查到大坐标下到站帧速度晚一步归零。修正剩余距离舍入并增加逐帧速度断言后，从仓库根目录重跑 `python3 -B S/tools/tad_sim/probes/isolated.py temporary`。[最终回读](temporary.json)取自 `/tmp/s-probe-ck_71x_y/S/runs/tad-sim/runs/202e7d28c096406c9178f29381a58dd0/history.db`，共 251 帧，间隔 50 ms。前后保护清单一致，隔离服务已关闭。

* 9.05 s 冻结，9.10 s 两个保留的脚本各执行一次，重叠添加被拒绝，撤销对象未出现。原生车、临时车和临时行人可使用各自的 1 号。S 旁路感知在 9.10 s 读到两个临时对象，无未来路线。没有据此判定 P1 已消费或对行人避让。
* 从 8.55 s 起，连续半秒、十次单步、一次半秒步进、恢复半秒，原生车每段位移约 0.69997 m，主车均静止且导航状态为 2。按仿真时间逐帧重算两条临时路线，另对六个时刻的历史回读核对对象。脚本车行驶 1.5 m，在 10.60 s 停车。行人横穿 4.2 m，在 12.10 s 停止。另发继续导航后 12.45 s 主车状态 1、实速 0.450 m/s。
* 独立复核后增加跨步接触、同帧移除仍保留主车接触、移动朝向和回读校验用例。S 内部平移轮廓按折线分段核对，主车转向仍按帧检查。混合接触要区分 Traffic 和 S 的采样时刻。上述试验未验收 8.5 全路扫掠。

## 4.6 调参回执和显式保存

仓库根目录执行 `python3 -B S/tools/tad_sim/probes/isolated.py tuning`。首轮在 /tmp/s-probe-01py0ud8 验证两次发车。独立复核发现仅检查参数写入无法证明条件满足，另有未推进就停止时预览记录丢失的风险。增加实际速度、节点重名、修订类型检查和停止时未处理请求留存。修正后的[参数事件、保存回执及保护清单](tuning.json)来自 /tmp/s-probe-26xfk_it。录制位于其 S/runs/tad-sim/runs/运行编号/history.db。服务已关闭，前后保护清单相同。

* 横车穿行副本 3c86573e24e24826ac8ab37c88fba5cc 共 105 帧。2.10 s 读回 C1 基础前视 0.50 m。5.05 s 冻结，撤销 0.70 m，重复申请 0.60 m。5.10 s 只保留一次 next_start，未下发，无当前生效时刻。另行主动保存到场景 2 修订 2，原配置快照不变。末次预览、撤销和剩余待执行申请只记 manual_unprocessed。
* 3468fb19560d4071a8889afbb6430a21 共 102 帧。3.70 s 实际回读 0.60 m，无运行调参。包内值仍为 0.50 m。
* 私有域独立 ROS 节点 tuning_fixture，输入速度 0.3 时不下发，100 ms 零速申请，150 ms 读到设置回执和模块提交事件，200 ms 独立读回 2.0 后确认参数生效于 100 ms。该节点只验证动态参数链路。冻结算法未声明动态能力。
* 复现 `PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim/test_{tuning,module_parameters}.py`，15 项通过，含缺回执、动时提交、拒绝、重名、回读冲突、过期、撤销和基线批量锁定。

## 4.7 运行干预与地图操作

按 [WORLD.md](../../../../S/tools/tad_sim/WORLD.md) 在临时桌面副本执行 `verify.mjs intervention-drive 横车穿行 P1.0.0 C1.0.0`。首次数字输入参数类型和重复控件标识使验收中断，修复后发现原生模块表遮挡处置面板。改用独立显示层重验。独立复核另复现旧授权回调和错误成功回执问题，增加旧按钮、运行身份、对象实例、占用与扫掠复查。

最终[操作记录](editor/intervention-drive-横车穿行-P1.0.0-C1.0.0.json)对应 `/tmp/s-window-6tskm_ho/S/runs/tad-sim/runs/4292c6153bc4a0c8135c43d7de0cc1e4/history.db`，1200 × 720 原生窗口。按只读 SQLite 逐帧核对 0 至 5350 ms 共 108 帧，4 条 manual_request，1 条 barrier，2 条 script_actor 和 1 条 tuning。窗口与本轮临时服务均已关闭。

* 5150 ms 冻结。间距 5 m，2 × 1 m 路障同向中心 7.768 m，[旋转 90°](editor/旋转后相对间距.png) 后 7.268 m。5200 ms 按实际后轴姿态放置，净距与投影间距均 5 m。后轴方式输入 5 m，同向预览间距 2.232 m。
* [地图放置](editor/地图直接放置.png)滚轮旋转后 Esc 取消，预览队列为空。再添加临时车，5250 ms 生效，实测偏转 15°。从[右键菜单](editor/车辆右键菜单.png)停车，5300 ms 速度为零。5350 ms [主动保存调参](editor/调参主动保存.png)，场景修订 2，原运行绑定仍为 0.50 m。
* 同一冻结帧由窗口演示[候选变化](editor/模拟候选更新.png)、旧同意回调失效、复核失败、[三级确认](editor/模拟恢复等级3.png)与[四级复位](editor/模拟恢复等级4.png)。验证收起后警告保留，普通继续和缺少停稳证据均不能解锁，四级还需重评任务。P1 没有可核验的相应回执，演示只记模拟，不写入真实运行操作，不作为专项通过依据。
* 只勾选路障[转入草稿](editor/干预导入草稿.png)，调整触发时间到 6200 ms，保存后[重开](editor/干预改时重开.png)只有一项，录制仍在 5200 ms 生效。此次窗口未另测完整脚本路线改写或天气和感知故障，后两者按第 5 组接入。
* S 工具、地图、适配器和 check_join 回归 171 项通过。再补主车运动中 5、10、15 m 三例，`PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim/test_editable_world.py S/adapter/test_script_actor.py` 共 21 项通过。

## 5.1–5.2 逐车感知与统一裁剪

执行 `PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim/test_sensor_wire.py S/tools/tad_sim/test_ego_config.py S/adapter/test_observation.py`，24 项通过。固定 25 m 前向栅格，目标近端 49 m，前向距离 10、20、30 m 时，后轴分别越过 39、29、19 m 首次检测，正切零面积不报。30 m 的目标先于栅格入界。验证全局真值、理想、模拟全漏检及原入口的碰撞、最小净距一致，使用安装版 ROS 消息反序列化已发布的对象、101 点匀速预测、点云和有符号栅格。改动脚本路线、撤障时刻不改变观测。

* 独立复核按线段交点和视野比对 5 万条射线及 4 万格点。修复完全隐藏的第三目标分割其他目标、两侧可见时中心落入未知区、栅格多占一行和业务新场景首次打开才继承配置。复验见 test_hidden_and_partial_surfaces、test_no_phantom_row 及原生探测。原生坐标转换约 0.3 nm 误差曾造成 2 m 方块多占 40 格，现将距格线小于 10 nm 的边对齐。
* 运行 `python3 -B S/tools/tad_sim/probes/isolated.py observation`。首次在无桌面地图服务的私有域调用注册入口被拒绝。改用已落地的业务地图和同一新建主车事务。[运行 a8320f59](observation.json) 在 /tmp/s-probe-dz51epl9。新建后修改默认距离 25 → 30 m，旧主车和发车快照仍为 25 m。84 帧，50 ms 真值净距 37.232 m，空对象、0 点、0 占用。300 ms 移入 5 cm，42 点、40 格。500 ms 进入视野内，1600 格。600–850 ms 世界两个实体，感知一个，遮挡未知 46480 格。900 ms 第二目标移出遮挡后两个均可见。原服务与受保护目录摘要前后一致。
* S 侧发布记录和 s_rx 自订阅分列，未证实冻结 P1 按帧收取、保留未知格或正确处理。本次为移动实体探测，未执行首测。

## 5.3 模拟扰动与断流恢复

* 操作及模型说明见 [WORLD.md](../../../../S/tools/tad_sim/WORLD.md)。执行 `python3 -B S/tools/tad_sim/probes/isolated.py faults`。[运行 b4d6ff22](sensor-faults.json) 在 /tmp/s-probe-dsq5r2ms。84 帧，1100 ms 触发 100 ms 延迟、0.05 m 位置标准差和每帧误检，种子 17。1200 ms 交付两目标及一误检。1400 ms 转为连续两帧全漏检，1300 ms 样本被同一步新样本取代，1350 ms 样本于 1450 ms 迟到丢弃。1500 ms 恢复观测。1650、1700、1750 ms 断流无发布，1800 ms 再次交付。原服务与受保护文件未变。
* 在 /tmp/s-window-sn4xwcci 运行 `verify.mjs sensor-drive 横车穿行 P1.0.0 C1.0.0`。[主车配置](editor/主车感知配置.png)模拟感知、前向 20 m、种子 17。首轮 045684d1 原车不在视野，无法据空观测验证漏检。[复验 11dc5487](editor/sensor-drive-横车穿行-P1.0.0-C1.0.0.json) 只读核对 history.db，0 至 5750 ms 共 116 帧。5550 ms 冻结，5600 ms 新增可见路障 1073741825，净距 5 m。5650 ms [断流](editor/感知断流.png)无发布，5700 ms 恢复同编号，5750 ms [全漏检](editor/感知漏检.png)空观测已发布，missed 仅此目标，仍有两个世界实体、净距约 4.982 m。桌面与私有协调器均已退出。
* `PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim S/maps S/adapter S/tools/tad_sim/probes/check_join.py --disable-warnings --tb=short`，203 项通过。包含同种子重放与异种子对照、过期丢弃及 1、2、5、10、20 次指定墙体漏检。此处验证 S 的采样和发布，P1 实际处理仍须逐项核验。


## 6.1 新旧录制策略

5.4 运行中天气归属待确认期间独立验证录制契约。执行 `PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim S/maps S/adapter S/tools/tad_sim/probes/check_join.py --disable-warnings --tb=short`，224 项通过。沙箱内单跑 ROS 测试无法读取初始化脚本，完整回归在沙箱外执行。

* [策略契约测试](../../../../S/tools/tad_sim/test_recording_policy.py) 用场景 1 修订 3、模拟准备及真实 LiveSession、历史库验证日常默认 auto、locked、off，旧入口缺省关闭并严格接受布尔值。关闭时没有历史数据库。平台检查强制 locked，禁止用旧删除入口移除。批次与基线的策略检查拒绝降级，仍须经第 7 组准入，未启动采集。
* 两个并发相同请求复用一次准备结果。相同编号不同内容、冲突修订、旧入口重复和释放后的旧 token 均被拒绝。仅记录已受理的编号以防关闭录制后令牌重用。历史锁定管理及自动清理按 6.3 验证，桌面选择按 6.4 验证。

* 独立复核补测两种降级风险。含新版字段但缺少有效绑定的清单，规划和控制 SDK 都拒绝。先到的 stop 即使没有会话也登记编号，清空取消缓存后迟到的准备仍失败。

## 5.4 原生时表和天气通道（部分验证）

执行 `python3 -B S/tools/tad_sim/probes/isolated.py weather` 及 `python3 -B S/tools/tad_sim/probes/isolated.py weather_ramp`，同一隔离城区副本配置，分别为独立运行。下列探测不计首测或正式采集。操作见 [场景天气](../../../../S/tools/tad_sim/WORLD.md)。

* ddfdd29c 在运行时修改全局方案成员，SQLite 已写入但实际协调器仍只加载 Traffic。全程缺测，LD 日志为 valid=0。改为在独立配置启动前注册发行版 Enviroment，使用原库 libenvpb.so，50 ms 调度，旧入口保持原算法话题。复验 97240bef 在 /tmp/s-probe-dh9xxmpr，首帧缺测，4100 和 6100 ms 分别收到原生降雨及恢复。独立核对 143 帧和 LD 日志，未知 1、晴 102、雨 40。对照实际进程，仅 LD 订阅重映射。复核另发现雨型却无强度可能被判晴，现按矛盾输入标记，不用原生文件推定默认晴天。
* 3c0051f4 在 /tmp/s-probe-mrn3zp1d 首次跑完 55 s，发现 11 帧取整后相差 51 ms。原生时间插值向下取整，保留原始值，按此版本同步步容许 1 ms 取整误差。a57af4b8 与回归并行时超过探测墙钟等待，保留该次中断。探测在 25 s 加进度检查，未改仿真步长、控制保护或门限。
* [21211350 完整复验](weather-ramp.json) 在 /tmp/s-probe-k9li9quu，仅启用算法输入。1102 帧，首帧未知，其余 1101 帧均核对时间、降水、能见度及光照。4 s 开始渐变，4.15 s 首次读到 0.15 mm/h，14.10 s 达 30 mm/h，保持至 44.10 s，54.10 s 恢复无雨。按顺序在 9.10、14.10、44.10、49.10、54.10 s 实速为 1.080、0、0、0.586、1.034 m/s。LD 回调见原文，EnvAdjust 记录速度目标 1 → 0.5 及严重天气时 1 → 0。不能从 EnvRisk 初值、回调读取时刻和同帧车速反推作用关系。410 项参数读回无差异。原服务和受保护资源前后摘要一致。
* [通道回归](../../../../S/adapter/test_weather.py) 单开四项、联动及全关，覆盖有雨无强度、过期、未来、缺测、未核实时基和模型标记。[物理计算对照](../../../../S/tools/tad_sim/test_sensor_wire.py) 以 1.5 m/s 初速满制动推进真实的 S 积分函数，干燥 0.375 m，模拟附着 0.25 时约 0.459 m。仅为未标定纵向限幅模型，未证明实车附着或原生渲染。

* 窗口 /tmp/s-window-4z2zphx_ 首次点击落到相邻控件。重试发现原生编辑器在保存时自动增加了环境文件，干燥同时标强度 0.5。原方案因此拒绝发车。修正为显式选择仅覆盖运行副本。在 /tmp/s-window-vb0a6w4d 用 `verify.mjs weather-drive 横车穿行 P1.0.0 C1.0.0` 保存[四项配置](editor/场景天气.png)，启动等候超时返回时已到 6400 ms。改长测试等待并用 `weather-current 73b9b716f5661e21022f3b498c448be2` 核对同一运行，29 s 冻结并手动结束。[运行帧](editor/weather-current-73b9b716.json)和[桌面示意](editor/天气联动.png)可查。截图上方标识被原生标题遮挡，后续将标签下移了 26 px，尚未复拍。
* 只读核查 73b9b716 共 581 帧连续，录制 auto，状态 interrupted。原生环境文件摘要与运行清单原件摘要一致。5600 ms 达 30 mm/h，感知前向距离从 25 m 降到 12.5 m。5650 ms 车辆才应用附着推算值 0.25。两帧实速 0.19537 → 0.07279 m/s，纵向减速度 2.45166 m/s²，与该段模型限幅一致。新旧契约、保留原件和异常输入等完整回归共 225 项通过。三份桌面脚本语法、git diff --check 和 OpenSpec 严格校验通过。
* 手动或按区域等运行条件触发时，原生 Enviroment 没有在线更新入口。是否允许另以 S 模拟天气驱动这些操作尚待用户决定。未改厂商引擎，5.4 保持未勾选。
