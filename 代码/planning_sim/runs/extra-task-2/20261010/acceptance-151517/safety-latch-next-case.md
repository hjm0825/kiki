# ET2 后端安全锁存剩余验收方案

日期：2026-10-10（Asia/Shanghai）  
状态：EXECUTED_SCOPE_LIMITED；唯一采用 latch-cases-3，见 result.json 和 review.json。

目标：真实 GP 成功清除诊断展示后，原 runtime 的故障锁仍保持，实际 AppliedControl 仍为原 ControlGate 的 reason="fault" / throttle=0 / brake=1 / accepted=false。不能用当前无任务授权的空闲制动替代故障锁证据。

已有只读事实：原 runtime `_on_collision()` 设置 `_faulted=True`；`ControlGate.output(faulted=...)` 处理制动；runtime 不订阅 GlobalPlannerFault；UI 只更新展示，不写安全锁。当前联机验证只证明空闲控制门保持关闭和 runtime 故障回读为 0，尚未触发锁存。

推荐用独立、可清理的验收会话：先保存当前 RViz 布局，再通过现有停止入口结束当前自有仿真；启动自有 CARLA 与原 runtime 的唯一 tick owner、原 GP/map_server 和实际安装面板。仅在测试进程内向原碰撞回调注入明确标识的事件输入，以原代码建立故障锁；不改生产源码、不新增生产故障注入服务、不发控制命令、不制造物理碰撞。事件注入只证明锁存/恢复逻辑，不算真实碰撞检测或 S8 障碍停车能力。

验收顺序：观测原故障锁成立与实际制动；用原服务触发 GP 故障；原服务非空成功清除 GP 展示；再次观测原故障锁和实际制动仍保持，至少三个独立锁存实例。保存 GP 快照、runtime fault 回读、AppliedControl、真实面板标签、事件输入与全部失败日志。任意断言失败保留 FAILED，不绕过控制门。

清理：结束全部自有测试进程；按正常入口恢复双流原地图、原安装版本和正常 RViz。用户明确授权由助手保存；已用 RViz Save Config As 保存实际布局到 rviz-user-layout.rviz，hash 留证后停止原会话。独立测试全部清理，正常入口恢复后用 RViz Open Config 加载该文件，实际窗口标题/截图确认。

非目标：修改安全门、算法、当前故障清除语义、TaskContext、公用服务或 CARLA tick 规则；关闭 S8；满载长稳；为制造通过而补偿原能力。

执行结果：三次正帧屏障 963/1683/2482，后续真实控制帧 980–982/1700–1702/2500–2502 均为 reason=fault、throttle=0/brake=1/accepted=false，原 _faulted 只读确认 true。第一轮仅接收时间判据不足，第二轮新连接初始缓存 frame=0，均保留而不采用；第三轮用 wait_for_tick() 接收原 tick owner 的快照，强制正帧屏障，不新增 tick。消费者为实际安装面板 offscreen。

复现：在工程根目录准备现有 ROS Humble、ws/install/setup.bash 与 venv；先保存 RViz 当前配置、用 stop_simulation.sh 结束仅自有旧会话，并确认 CARLA 端口关闭及隔离域 187 为空。将 latch_cases.py 与 latch_runtime_worker.py 放到一个新的 runs/extra-task-2/<日期>/replay-latch-<时间>/ 目录，使用 ROS_DOMAIN_ID=187 ROS_LOCALHOST_ONLY=1，venv/bin/python <新目录>/latch_cases.py。预计 1–2 分钟，输出新目录/latch-cases-3/result.json；成功为 PASS_BACKEND_LATCH_CALLBACK_INPUT_SCOPE_LIMITED 且 exclusive_cleanup 无残留/端口关闭。失败保留全部日志，停止扩大操作。结束后用 start_simulation.sh 恢复正常会话并加载保存配置。仅原回调输入的锁存验证，不可复用于物理碰撞或 S8 结论。
