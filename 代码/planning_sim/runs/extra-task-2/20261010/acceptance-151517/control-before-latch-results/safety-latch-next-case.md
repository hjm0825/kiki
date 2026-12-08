# ET2 后端安全锁存剩余验收方案

日期：2026-10-10（Asia/Shanghai）  
状态：DESIGN_READY；尚未执行，不作为通过证据。

目标：真实 GP 成功清除诊断展示后，原 runtime 的故障锁仍保持，实际 AppliedControl 仍为原 ControlGate 的 reason="fault" / throttle=0 / brake=1 / accepted=false。不能用当前无任务授权的空闲制动替代故障锁证据。

已有只读事实：原 runtime `_on_collision()` 设置 `_faulted=True`；`ControlGate.output(faulted=...)` 处理制动；runtime 不订阅 GlobalPlannerFault；UI 只更新展示，不写安全锁。当前联机验证只证明空闲控制门保持关闭和 runtime 故障回读为 0，尚未触发锁存。

推荐用独立、可清理的验收会话：先保存当前 RViz 布局，再通过现有停止入口结束当前自有仿真；启动自有 CARLA 与原 runtime 的唯一 tick owner、原 GP/map_server 和实际安装面板。仅在测试进程内向原碰撞回调注入明确标识的事件输入，以原代码建立故障锁；不改生产源码、不新增生产故障注入服务、不发控制命令、不制造物理碰撞。事件注入只证明锁存/恢复逻辑，不算真实碰撞检测或 S8 障碍停车能力。

验收顺序：观测原故障锁成立与实际制动；用原服务触发 GP 故障；原服务非空成功清除 GP 展示；再次观测原故障锁和实际制动仍保持，至少三个独立锁存实例。保存 GP 快照、runtime fault 回读、AppliedControl、真实面板标签、事件输入与全部失败日志。任意断言失败保留 FAILED，不绕过控制门。

清理：结束全部自有测试进程；按正常入口恢复双流原地图、原安装版本和正常 RViz。当前运行的 GUI 有未保存布局标记，不能假定关闭不会丢失用户现场布局；执行时间和布局处理需要用户决定。

非目标：修改安全门、算法、当前故障清除语义、TaskContext、公用服务或 CARLA tick 规则；关闭 S8；满载长稳；为制造通过而补偿原能力。
