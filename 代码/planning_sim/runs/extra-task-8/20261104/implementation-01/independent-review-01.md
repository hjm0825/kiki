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
