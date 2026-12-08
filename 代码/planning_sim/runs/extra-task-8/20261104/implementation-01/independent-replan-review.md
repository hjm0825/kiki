# ET8 本轮整合独立只读审阅

2026-11-04；范围：planning_sim-A六子模块初次迁移及MB/LP三方合并补丁。结论为有限静态审阅，未构建、运行、联网或改源码。主库/子库提交与最终验收尚未完成。

## 需要处理

1. **MB新增上游障碍等待缺少真实阶段归因。** `ws/src/move_base/src/move_base.cpp` 的 `check_interrupts` / `if (up_obs_control_)` 分支发布原生停车并返回SKIP_CYCLE，但没有像相邻nav_pause/TF等待那样设LEGAL_* phase。因此等待期间诊断仍停在前一TF/本地步骤，不能区分新的真实等待原因。建议只补 `mb_diag::phase(&diagnostic, "LEGAL_UPSTREAM_OBSTACLE_LOOP", mb_diag::loop_seconds)`，不改停车/循环业务。现Source::phase每次更新推进时间，不能未经实测夸大为必然无限期超时；确定缺口是等待阶段归因遗漏。
2. **LP继承的绝对头路径需收敛。** `local_path_planner/CMakeLists.txt` 仍有 `/opt/leador/hjm/src/corefunction/local_path_planner/install/ld_planning_msgs/include`。这项不是新引入，但当前改动触及构建且ET8要求可迁移/真实依赖。建议依靠已有 `ament_target_dependencies(... ld_planning_msgs)`，移除该冗余绝对路径后用安装态构建验证；不因为路径字符串存在就声称已发生误读，也不扩为全工程存量整改。

## 已核对

- 六子库开发分支分别decider_sim_feature、move_base_sim_feature、route_planner_sim_feature、local_path_planner_sim_feature、decision_planning_sim_feature、sim_feature；没有detached HEAD。各origin均为真实公司URL，.gitmodules路径/分支一致，Git管理区在A专属worktree modules下。此结论不证明远端网络或最终提交可push。
- messages原ws510文件与before-ws逐字节完全一致。原177接口定义保留，perception仅新增标准ROS2入口，未改消息；不能以此代替真实消费者编译。
- GP原ws全部42文件完整保留；候选与历史来源同提交，按已审差异移植合理。
- MB总开关为启动只读参数、默认true、仿真覆盖false。8pub/2转发订阅/2输出订阅的创建位于gate内，发布主入口和4回调有guard，两处新决策消费均有gate。原decider链不受该gate控制。
- MB request_path保留tmp_path成功后才更新原routepath，诊断参数传入正确；plan_global_path候选失败保留任务/路径逻辑未被旧ws整函数回退。两处compute_time发布与ET7完成观察同时保留。各已有Action真实终态/finsh修复保留。
- LP raw odom直接使用真实值，旧1e-4归零未移植；空原云/去NaN后空云清缓存，以及两个compute入口的空点集保护均存在。C++17/诊断依赖保留。
- LP dynamic/narrow两个adapter=false时不创建相应新订阅/动态timer，新融合消费受gate约束。onPlanningInput新增手动/接管分支仍走真实PlanningResult末尾完成；onDeciderOutput新增接管等待走原生零轨迹及真实control_result/诊断完成，未发现新增早退漏complete。
- decision_planning/local_decision及mpc_planner-main已有COLCON_IGNORE；真实ld_local_decision_output_msgs保留独立入口，未重复搬入messages。

## 未证明

构建、安装导出、节点启动、同域新帧注入隔离、原生静态绕障/不可绕停车、取消/恢复、接管、重规划失败安全性、旧ET7平台回归、实际远端发布及新克隆恢复均仍须主代理推进。当前gitlink还指候选基线，子库修改未提交；不能将这种状态说成最终可恢复验收组合。R1/R2修复后的审阅需以主代理实际差异及验证记录为准。


## build-02前补充复核

主代理反馈build-01 30包构建成功；本子审阅未运行或独立核验该构建日志，不将该反馈写成本子验证结果。已实际读取确认：MB上游障碍等待已加LEGAL_UPSTREAM_OBSTACLE_LOOP并沿用loop_seconds；LP冗余/opt绝对include块已移除，其ld_planning_msgs ament依赖仍在。上述原R1/R2的源码整改完成，构建/运行以主记录为准。

新增 `move_base/test/test_local_decision_bridge.py` 已通过ament_cmake_pytest注册，依赖rclpy/ament_index_python已声明。有限代码检查：测试启动真实安装态move_base，分别覆盖显式false与默认true；检查原链端点保留、8个新pub和4个新sub，运行时反向修改只读参数必须被拒绝；日志在pytest临时目录，ROS_DOMAIN_ID避开已知仿真173，且只停止/kill自有Popen进程。没有运行测试。

**测试覆盖修订建议（已通知主代理）：** disabled分支当前在原链两个端点出现后立即退出发现循环，DDS图异步传播下可能早于新端点被发现而断言absence，造成假通过。应在参数服务握手和原链发现后追加有界持续观察，反复确认禁用端点未出现（如1–2秒观察窗口）；这是测试发现宽限，不是产品性能或验收数值门。默认true的正向对照继续保留。测试仅证明端点/参数隔离，不能冒充注入帧后原决策行为或完整静态绕障通过。主记录同时应核get_package_prefix实际落在本轮安装目录，避免误用其他overlay。


## 失败重规划状态保留：专项修复设计审查

只读范围：plan_global_path、request_path、reconfigure_path、publish_global_path、run_control_cycle，以及新replan_state_test.cpp。未运行测试；以下是当前候选语义缺陷的源码证据，不将代码修复建议写成已修复。

根因在plan_global_path请求前先做新路径初始化：清global_path_、current_index_=0；currentcurve_=0、lastcurve_=-1；ctx.updatelocalplan=false、ctx.setcontrolplan=true。route请求虽先用tmp_path保护ctx.global_path，失败保留支路却把lastcurve设为已经被归零的currentcurve，因此旧执行段被重置为第0段且has_curve=false，下游仍可能使用上一段。current_index还参与get_limit按ori_route选择NavLimit，不是纯显示状态；它被清零会错用首段约束。

建议最小根因修复：

1. 去掉请求前清空global_path_及重置current_index；新路径publish_global_path成功替换global_path_时在同一route_mutex临界区重置current_index。不要备份后回写并发pub_state_thread已经推进的旧索引。
2. currentcurve=0、lastcurve=-1、setcontrolplan=true与updatelocalplan=false推迟到真正新路径成功后。失败保留旧任务分支直接返回，保留原currentcurve、lastcurve、ctx.curvenum、ctx.global_path及待控制计划状态；禁止用lastcurve=currentcurve猜测已发送状态。
3. 取消、isreset及same_mode处理仍在失败保留分支之前，沿原终态处理，不被回滚恢复活跃任务。近目标成功原路径仍保持。
4. execute_cb现把所有true返回都当重规划成功清isobs/wait并写成功日志，但true也包含失败保留任务。把“新路径成功”的清理/日志放进真正提交新路径的位置，避免失败路径误报成功；失败分支原先明确的重试策略改动应独立说明，不借索引修复随意重写。

缓存边界：reconfigure_path空回复、curve生成失败或空points/orientations的false出口都在ori_route/ori索引写入前。其后会写ori_route_/ori_route_index_/ori_curve_index_，publish_global_path更新global_path_，还修改locate_points_、cross_point_index_/cross_check_points_/cross_check_visit_并可能发布定位切换；最后才过滤空curve并return !empty。当前正常转换首点保留，但本审阅没有对并发图变化/所有路径证明末尾永不false，因此不能只修plan_global_path索引就声称reconfigure全副作用原子事务。针对本缺陷保留有限验证范围，不扩大无关重构。

最小有效回归：实际ROS失败服务返回空路径、返回非空但curve生成失败、成功替换新路径；失败前用3段旧路径且currentcurve=1,lastcurve=1（另有lastcurve!=currentcurve时不能吞待发送）；检查旧ctx路径/curvenum、currentcurve/lastcurve、setcontrolplan、global_path_及current_index保持，action仍active；成功时新路径/索引0/last=-1使下一帧has_curve=true；取消/same_mode终态不被恢复。已有测试的真实服务和真实action结构适合验证，不以单独复制的纯函数代替生产方法。


## replan-fix.diff 实际修复与回归夹具复核

已只读核对 `runs/extra-task-8/20261104/implementation-01/replan-fix.diff` 与 `ws/src/move_base/test/replan_state_test.cpp`，未运行或查看新构建/测试结果。

静态结论：实际修改移除了plan_global_path请求前清global_path/current_index及curve/last/flags重置；真正成功的公共尾部才重置currentcurve=0、lastcurve=-1、setcontrolplan并清旧障碍标记。失败保留支路没有伪造lastcurve。publish_global_path锁内替换cache并reset index；execute_cb去掉了把返回true一律当新路径成功的清理。取消/same_mode终态顺序保持。未发现本补丁新增的阻塞语义回归。

夹具使用真实ROS action句柄和真实/callroutepath服务，调用实际plan_global_path。空路径与非空非法curve两种失败检查原ctx路径/curvenum/current/last、cache/index、setcontrolplan和障碍状态；mode2提供20点有效路径验证成功替换及索引/发送状态；真实cancel与same_mode通过client结果核对CANCELED和SUCCEEDED+finsh终态。没有用替代纯函数或手工写“成功”结果绕过缺陷。这里未构造真实完整车辆行驶，cache哨兵只用于生产方法的定点状态保持验证；不将它外推为get_limit/run_control_cycle完整链路、所有reconfigure后半副作用的事务性或实车安全证明。last!=current的待发送状态由本次没有写last的代码路径直接保留，当前测试主要覆盖已发送current=last=1，报告不宣称已运行额外用例。

本轮review的结论是实现/夹具结构可进入针对性验证；build-replan-03及最终测试结果由主代理记录。
