# ET8 静态采集与候选专项独立审查

2026-11-04；reviewer et8_static_probe_review，只读，不连接运行中仿真。

采集修正已复核：CARLA八顶点xy凸包；必需障碍消失即失败；禁用链实际注入帧留存并要求非零。不能由采集成功直接宣布阶段通过。

剩余必要专项：MB现有服务预算测试不进入plan_global_path，需从非首曲线状态调用真实失败重规划，核旧路径/currentcurve/lastcurve/has_curve/任务状态，再验证成功恢复与取消。候选代码请求前重置currentcurve=0，失败lastcurve=currentcurve，存在需定点验证的状态风险。LP现注册两项为诊断helper，不覆盖手动自动状态机/空云恢复；可复用input-contract-38/probe-installed-lp-v2.py的安装节点隔离框架。前向物理场景承担前向/到点，GP reverse probe仅为道路规划字段，不能代替LP倒车；偏心栅格用实际XY2map核对。已证明不可达的1点offset不再扩大。

static-02原始bag租约审查：seq101最后接收tracker=11760.407774861、runtime=11760.429586757；首次UNAVAILABLE=11760.915439521/11760.976691476，0.507665/0.547105s越过原0.5s墙钟门。runtime_frame_window seq270/frame16047/sim29.1794685807总498.744ms，其中TRUTH_LEFT_WHEEL_RPC=495.671ms，线程CPU仅0.089ms；前seq269允许，后seq271已control_not_allowed。tracker失效在RPC期间。后续enabled=true无法解除单任务closed，符合现有规则。

原始bag未录control_lease，scene健康无逐包发布信息，因此不能声称已完整重建发布时序，也不能归因writer stall。服务端为何延迟未证实。下一步仅核对static-03同窗慢tick与租约；此证据证明运行时安全门锁闭导致停车，未证明原生绕障完成。
