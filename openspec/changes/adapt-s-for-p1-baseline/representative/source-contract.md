# Q26.8 等待回调的发布与收取契约

后续三张同版票在 [4259](stopped4259/README.md) 遇到新的窗内缺口。前 1,821 个控制周期的实收可逐条定位，最后一轮两路均无实收。下文保留 4265 的历史取证。末帧附加检查及合成反例见[独立实验](stopped4259/experiments.md)。

[4265 仍为证据不足](wait-order-4265.json)。在暂停恢复后，前一周期候选等待回调有六次晚于下一条错误码。两路各自的值和数量与末帧前控制日志相符，跨话题实收仍违反[原顺序要求](../../../../S/tools/tad_sim/representative_wait_window.py#L70)。本机合成试验能重现一种产生交错的机制。4265 没有记录中间件的发布、接收和执行器就绪轮次，无法证明这次交错只有一个成因。

这里用 E 表示 S 收到的 `/nav_error_code`，W 表示 `/obstime_count`。E409、W31 是原通道内从 1 起的实收顺位。控制周期按 `move_base.cpp:3226` 日志顺序编号。它们都不是 P1 报文里携带的源序号。

## 4265 的实测证据

[封存报告](wait-order-4265.json)来自 `s-q11-9hra2esd`，位置 4265，运行号 `3acb9b3e17bf43c9964569bdad520238`。其规范 JSON 摘要由[原件复算程序](wait_order_trace_4265.py#L21)固定。下表和测试仅复核报告中的投影，整车原件、双日志、同车双时钟和身份由[原件入口](wait_order_trace_4265.py#L192)另核。

- **暂停与停稳**　39900 ms 首次低速，40900 ms 确认停稳并请求暂停，40950 ms 冻结，保持 2,002,160,816 ns，41000 ms 恢复第一步。41000、41050 ms 为仅墙钟过期，41100、41150 ms 在确认续期，四步均拒控。41200 ms 首次重新接受，控制序号 855。这五步均是全制动、速度 0。局部事实不能代替整车安全验收。
- **同戳与实收**　W10–31 共 22 条的仿真源戳为 40950 ms。用实际 `[begin_ns,end_ns)` 划分，保持开始前收 1 条，保持中收 0 条，恢复后收 21 条。同时，[按时钟区间复核](wait_pause_review.py#L169)有 20 条等待入口日志位于保持中，最后一行是 7973。日志行、W 源戳和收到 W 的时刻是三种不同证据。
- **第一处交叉**　候选周期 409 的入口日志正是 7973。W31 在恢复后 529,579,579 ns 才被 S 记录。E409、E410、W31 的实收序号分别为 26237、26238、26239，观察 SDK 均为 41450 ms，归入 41500 ms 帧，即恢复后的第 11 个 50 ms 步。按原门槛核到周期 410 时，上一条候选 W 的序号 26239 大于本次 E 的 26238，因此停派。E409 与 E410 的回调相隔 905,748 ns，两周期的 3226 日志相隔 100,474,000 ns。这两个间隔分别描述收取和日志，不能据此算出某条报文的队列延迟。
- **末帧**　182250 ms 末帧读至 5,475,986 字节。两份日志中相关的 5,233 行有 5,230 行已读，末帧前无未读控制行。后 3 行对应 1 个控制周期及 1 次等待入口，首行晚于末帧墙钟上界 9,232,061 ns。末帧前 1,821 个 E、1,443 个 W 与各通道的日志投影相符。1,444 次等待入口与 1,443 次实收的差额在窗口外。这项[补充复核](wait_order_trace_4265.py#L248)不能消除较早的六处交叉。

### 六处交叉

按报告的 `interval.cross_cycle_pairs` 和 `interval.cross_cycle_blocks` 交叉核对。每行的下一条 E 与前一条候选 W 是两个相邻的 S 全局序号，单调时钟支持这个先后。七个相关周期内两路原序合并为 `E E W E W E W E W E W E W W`。同周期候选 W 没有早于对应 E，故须与[3801 的同周期反向](wait-order-3801.json)分开说明。

|前周期|W 顺位|W 源戳 ms|下一条 E 序号|随后 W 序号|两者归档帧 ms|W 晚于该 E 的 ns|
|---:|---:|---:|---:|---:|---:|---:|
|409|31|40950|26238|26239|41500|44639|
|410|32|41000|26273|26274|41500|43563|
|411|33|41100|26300|26301|41550|35083|
|412|34|41200|26335|26336|41550|42108|
|413|35|41250|26369|26370|41600|31868|
|414|36|41400|26405|26406|41600|28360|

W31–37 的归档帧减观察 SDK 依次为 50、0、50、0、50、0、50 ms。结合[步前收取](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L1078)、[更新 SDK](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L1097)、[步后收取](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L1165)和[步尾清空记录](../../../../S/runs/s-q11-qiys2knz/S/adapter/recording.py#L217)的契约，首个交叉发生在 41500 ms 帧更新 SDK 之前。只改末帧或步后收取无法覆盖它。4265 未记录各次就绪快照，无法判定 W31 在 E409 被取出时是否已经就绪。

## P1 源码能证明的范围

[冻结分支凭证](../evidence/formal/wait-branch-check-4092.json#L44)和[分支核验代码](../../../../S/tools/tad_sim/probes/formal_wait_branch_check.py#L35)固定了源码和头文件。本文配套测试按与[正式摘要](../../../../S/tools/tad_sim/release_store.py#L81)一致的 Python 读取方式核对 `move_base.cpp` 和 `move_base.h`，并检查显式发布、计数变更及唯一控制调用点。行号只适用于这版源码。运行时还需独立核对模块身份、原始清单和隔离域。

|发布路径|源码约束|证据边界|
|---|---|---|
|[错误码 E](../../../../算法/P1/src/move_base/src/move_base.cpp#L3221)|每次进入 `handle_control_error` 先调用 3223 发布 Int16，随后记录 3226 成功条件和 3227 错误码。|Int16 没有头、源戳或周期编号。进入控制函数的次数不能由 SDK 步数推算。|
|[障碍等待 W](../../../../算法/P1/src/move_base/src/move_base.cpp#L3272)|成功条件为假且[错误码为 4](../../../../算法/P1/src/move_base/include/move_base/move_base.h#L128)，写 3274 入口，停车和反馈，递增计数。未超时才在 3307 调用发布。源戳为 `this->now()`。|3274 和可能出现的 3299 都早于该发布调用，不能代替实收。|
|[改参 W](../../../../算法/P1/src/move_base/src/move_base.cpp#L818)|`/set_replan_time` 回调记录 `obs time set to`，重置计数，另发 `(上限,0,上限)`。|无需先发 E。上限为 5000 时点坐标可与最初 9 条障碍 W 相同，出现此日志须另查。|

[两个发布器](../../../../算法/P1/src/move_base/src/move_base.cpp#L324)独立创建，各传深度 1。正常完成的同一控制线程内，若确实进入障碍等待且未超时，调用顺序为 E、3226/3227、3274、可能的 3299、W、下次 E。[动作线程切换](../../../../算法/P1/src/move_base/src/move_base.cpp#L4682)和独立改参路径须另查。即使 [PlanningResult](../../../../算法/P1/src/ld_decider_msgs/msg/PlanningResult.msg#L26) 有计算序号，[P1 诊断](../../../../算法/P1/src/move_base/src/move_base.cpp#L3087)也读取了它，该序号没有传至 E、W 或上述四处日志。旧记录中同戳同值的 W 不能凭载荷证明各自发布身份，也无证据表明 4265 出现了复制。

### 复位和时钟

- [初始计数](../../../../算法/P1/src/move_base/include/move_base/move_base.h#L498)为 −1，[当前上限](../../../../算法/P1/src/move_base/config/move_base_params.yaml#L9)为 5000。第 k 次连续障碍入口的内部计数为 k−1。第 1、11、21… 次写 3299，W 中的 y 在第 10、20、30… 次递增。第 50,000 次 y=5000 仍有 W，第 50,001 次进入超时重规划、复位且无本次 W。这个计数不能当作实际经过的时间。
- [成功分支](../../../../算法/P1/src/move_base/src/move_base.cpp#L3228)在 `compute_velocity_command && setlimitok` 成立时先复位，随后才处理 `ispause_` 或 `traffic_wait_`。还须关注 [改参](../../../../算法/P1/src/move_base/src/move_base.cpp#L823)、[重规划失败保留旧路](../../../../算法/P1/src/move_base/src/move_base.cpp#L2667)、[接受替代路径](../../../../算法/P1/src/move_base/src/move_base.cpp#L2714)、[超时重规划](../../../../算法/P1/src/move_base/src/move_base.cpp#L3284)和 [reset_state](../../../../算法/P1/src/move_base/src/move_base.cpp#L3795)。单次无 W、其他错误、长间隔、冻结和速度降至零均不足以断言复位。[等待分组](../../../../S/tools/tad_sim/probes/formal_wait_check.py#L74)及[独立日志核对](wait_terminal_review.py#L50)拒绝不符合分段条件的记录。
- [仿真与导航暂停分离](../specs/simulation-events/spec.md#L50)。Q26.8 在[同一锁定任务](../../../../S/tools/tad_sim/representative_freeze.py#L50)上暂停原生协调器。[导航暂停](../../../../算法/P1/src/move_base/src/move_base.cpp#L2593)可跳过控制周期，`ispause_` 还[影响规划输入](../../../../算法/P1/src/move_base/src/move_base.cpp#L2963)。三者不能相互推断。
- [move_base 使用仿真时间](../../../../算法/P1/src/p1_planning/config/planning.yaml#L37)，[S 发送 /clock](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L1111)。[控制循环](../../../../算法/P1/src/move_base/src/move_base.cpp#L3390)用 [10 Hz](../../../../算法/P1/src/move_base/include/move_base/move_base.h#L179) `rclcpp::Rate`。本机 Humble 的 `/opt/ros/humble/include/rclcpp/rclcpp/rate.hpp` 第 115 行将它绑定为 `GenericRate<std::chrono::system_clock>`。冻结仿真时仍可能执行控制循环，中断、局部到达和动作结束也会[跳过错误处理](../../../../算法/P1/src/move_base/src/move_base.cpp#L3480)。

## 本机复现与后继核验

[本机合成试验](monitor_probe.py)锁定实际安装的 Humble `rclpy/executors.py` 摘要。第 400–402 行原始订阅只交给回调消息本体，第 722–728 行按就绪订阅执行，第 755–760 行在零等待轮尾报超时，第 777–784 行在等待参数改变时重建迭代器。若两个订阅同时就绪且首路有积压，改变等待参数可能让首路先执行第二次，丢掉原轮尚未服务的第二路机会。

[三类合成输入](monitor_probe.py)分别测试旧版两次不同超时的轮询、执行完整就绪轮、刻意迟发第一条 W。独占本地域中的[合成发布器](monitor_probe.py#L175)与订阅端分进程运行，两个发布器深度各 1，监视端深度各 100。每路各发 22 条，每次发 W 后等待约 0.1 秒。跨进程是为了覆盖正式实录的 CDR 对齐方式。完整轮场景还在发布调用之间独立生成与 P1 格式相同的日志，检查发布区间，并用[归档和回读](monitor_probe.py#L53)核对原始记录。

旧轮询能重现以 E E 开始的交错。同轮已就绪的两路在完整执行时可交替收到。刻意迟发 W 时，即使完成整轮，原判仍拒绝。这个反例故意更改合成端的发布顺序，不能据此判断 P1 在 4265 晚发了 W。探针的分支日志、双日志副本和先前帧时间轴是合成的，只观察两路订阅和指定的调用时序，未执行 P1/C1、正式控制循环或原生暂停。它不能证明 4265 当时的 DDS 队列、根因或新副本稳定性。

后继版本仅在[冻结的正式 Q26.8 条件](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L320)启用[整轮收取](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L151)，每次只取原始订阅的一条消息和对应中间件元数据。[首帧登记](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L1105)和[两个深度 100 的监视订阅](../../../../S/runs/s-q11-qiys2knz/S/adapter/recording.py#L206)不能保证两路同时就绪。原 `sequence`、[单调时刻](../../../../S/runs/s-q11-qiys2knz/S/adapter/recording.py#L120)、归档帧和载荷不重排。`round` 是 S 的执行器轮次，不是发布周期号。

### 逐回调发布端点

[正式启动文件](../../../../算法/P1/src/p1_planning/launch/planning.launch.py#L81)没有给该节点设置额外命名空间。[节点构造](../../../../算法/P1/src/move_base/src/move_base.cpp#L228)及[参数文件](../../../../算法/P1/src/p1_planning/config/planning.yaml#L28)对应 `/move_base`。[新监视器](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L199)在每条真实监视回调后、返回前查询该话题当时发现的发布者，把快照放在同条 `q26_observer` 中。检查[冻结的两条话题](../../../../算法/P1/src/move_base/src/move_base.cpp#L324)时，要求每次恰好看见一个发布者，命名空间为 `/`，节点名为 `move_base`，E 类型为 `std_msgs/msg/Int16`，W 类型为 `geometry_msgs/msg/PointStamped`。

[端点复核](wait_source_review.py#L163)沿用[既有端点检查](recovery_sources.py#L21)的非零、不可复用要求。本机 Humble 的 `/opt/ros/humble/include/rmw/rmw/types.h` 第 42 行定义 `RMW_GID_STORAGE_SIZE` 为 24 字节。冻结平台的原始转换为 `bytes(...).hex()`，因此只接受 48 位小写十六进制 GID。同一话题在这辆车的全部回调中须保持同一 GID，两话题的 GID 必须不同。未发现发布者、同时发现多个发布者、节点名为 `_NODE_NAME_UNKNOWN_`、端点变化、身份或类型不符，均不能用后续快照补认。控制前段没有 W 时仍逐条核 E。如果整车无 W 回调，第二路端点无法核实，明确保留缺证，不能据此宣称 P1 没有发布。

**快照只描述查询时发现的端点。** 即便所有快照一致，也无法由图查询反查某条早已入队的消息究竟由谁发送，或排除两次查询之间临时出现的写入者。报告始终保留 `message_gid_verified=false`。消息级 GID 和逐回调图快照是两类不同证据。[正式入口](wait_pause_review.py#L230)使用默认的 `/move_base` 检查。[独立探针](monitor_probe.py#L96)只允许指定 `/monitor_probe_source`，合成节点不能用于正式双监测。探针在积压前[确认两个端点的节点名](monitor_probe.py#L228)，再[核对回调后的端点快照](monitor_probe.py#L299)。正式核验不会替早期缺证补填身份。

### 源时间、时钟和实收

- [源时间复核](wait_source_review.py#L27)以本机墙钟、UTC+8、日志 1 µs 量化和同车双监测偏移为约束。E 应晚于上一周期末条日志的量化上界且早于本周期 3226。W 应晚于本周期 3274 或 3299 的量化上界，早于下一条 E 或末帧下界。按各话题原位对照，重复顶替、同一话题源时间重复、发布时刻落在日志量化边界或缺少源时间均须列为未决。控制前段没有 W 的周期仍逐条核 E。
- [独立时钟校核](wait_source_review.py#L110)逐轮交叉计算墙钟与单调钟的偏移。轮开始记录“单调、墙钟、单调”。每次取数后记录“单调、墙钟”，再由原监视回调记录单调时刻。两种测量都以墙钟值减去后一次和前一次单调值作为偏移区间的两端，同轮各条必须存在共同偏移。不同轮允许变化，不把某轮的偏移套给全车。
- [两路旁证](block_boundary.py#L10)均先读单调钟、再读墙钟，差值可作为采样时的偏移上界。各路分别保留最小、最大样本差和覆盖范围。新核验对照各路采样上界中的最大值，不拿最小差值当取数时的偏移下界。原末帧判定保留。新发布与暂停时序还参考整车各轮的偏移范围，暂停边缘无法区分时保持未知。离散采样不能排除两次记录之间瞬时校时。
- [中间件字段与原实收](wait_source_review.py#L320)分列发布墙钟、可用的接收墙钟、取出时的单调时钟和墙钟、S 记录时刻、SDK 观察时刻及归档帧。未知接收时刻和发布者序号保持未知。W 的仿真源戳另由[原始 CDR](block_review.py#L29)读取，按 1000 ms 原点和 50 ms 网格复核。不能拿仿真戳替代发布墙钟。未提供发布者序号时，只能在单一来源、冻结程序和同主机时钟条件下验证发布区间与实收是否一致。
- [S 的等待入口](../../../../S/tools/tad_sim/representative_business_findings.py#L104)在等待条数不等时才进入[末帧边界](../../../../S/tools/tad_sim/representative_wait_window.py#L159)。[额外末帧收取](../../../../S/runs/s-q11-qiys2knz/S/adapter/tad_ros_runtime.py#L449)仅限 Q26.1。后继 Q26.8 无论有无尾差，都要保留 [R 的严格实收顺序核验](wait_pause_review.py#L112)，再核验[同车源时间](wait_pause_review.py#L268)。任一项未核清均保留原判和冲突。没有这些新字段的历史原件不得追补或改判。

### 4259 之后的独立末步监听

上文的 S 代码链接指向 4259 的实际部署。后续实现的[交接](../../../../S/adapter/tad_ros_runtime.py#L168)、[双订阅等待集合](../../../../S/adapter/tad_ros_runtime.py#L1347)和[录制入口](../../../../S/adapter/recording.py#L120)均保留原截点。主线程先[记录末帧时刻](../../../../S/adapter/tad_ros_runtime.py#L1265)，随后通知退出。只允许回调结束严格早于该时刻的数据归帧。不能用先到录制入口、发布时刻或图查询开始时间替代完成时刻。末步独立监听仍需同车双日志判定控制周期，不能靠就绪轮或空轮推定完整。见[独立隔离验收](terminal4259/README.md)。

## 离线复核

在仓库根可用以下命令核对报告投影、本地源码和纯内存反例。四项均不启动 ROS、读取实库或派车。

```sh
python3 -B openspec/changes/adapt-s-for-p1-baseline/representative/test_source_contract.py
python3 -B openspec/changes/adapt-s-for-p1-baseline/representative/test_order_model.py
python3 -B openspec/changes/adapt-s-for-p1-baseline/representative/test_wait_source_review.py
python3 -B openspec/changes/adapt-s-for-p1-baseline/representative/test_wait_source_integration.py
```

[源码契约测试](test_source_contract.py)覆盖发布点、复位、控制日志、跨周期交错、暂停和末帧。它固定了 4265 的既有报告，不替代从原件重新生成报告。[执行器反例](test_order_model.py)使用内存就绪队列和离散步数，只说明哪些时序可能发生。[时钟与发布区间反例](test_wait_source_review.py)及[单车接线测试](test_wait_source_integration.py)使用内存数据。后继正式核验仍须使用已关闭来源、同车原件和[专项入口](wait_pause_review.py#L499)。任何离线结果均不自行签认、修改历史或恢复批量。
