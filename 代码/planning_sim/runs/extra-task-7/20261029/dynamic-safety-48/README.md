# ET7 检查点48：2车2人全场安全故障与明确恢复

所属planning_sim，分支fearture，版本96f17bb＋45地图引用修复。状态PREDECLARED_NOT_RUN。前序[47](../rollback-retry-47/README.md)。复用已批准独立动态公开接口及19场景失联原故障门；不改生产算法、安全锁、输入输出或验收阈值。

唯一A空闲会话公开配置2车2人，位置沿既有验证直线路径20/40/60/80米、路线向前30米、车0.5m/s人0.8m/s，保存完整v5配置。四对象实际运动且身份/记录器新鲜后，按boot/PID/start_ticks/入口/祖先链及pidfd打开后二次核验短暂停止自有scene进程，触发原1.5秒失联。finally恢复同pidfd；原runtime应对四对象全场FAULT停车，真实速度<0.05、同actor/motion身份、每对象SCENE_AUTHORITY_LOST事件及后端锁。恢复通信后连续新鲜样本保持FAULT/锁存，实际Panel可见来源和故障；禁止请求start/reset不应解除锁。正常stop结束故障会话。

明确恢复沿既有实现：全场锁存需整套正常重启，不能由诊断变绿解除。新会话公开加载本批v5配置，确认旧actor/motion/task/路径不复活；新对象初始停稳，明确start产生新motion，观察物理运动再明确stop，原/新motion归档分别完整。独立原需求核对已确认未要求FAULT下直接reset；本批仅把该reset的SCENE_NOT_EDITABLE作为操作门负向，不计同进程故障恢复通过。到点后独立运动另按原生任务验证，不把取消当到点。

每次会话总预算≤10分钟（启动100秒、探针275秒、异常恢复/观察器退出40秒、正常停止130秒、入口退出20秒均有界）；每探针总计≤240秒，raw≤128MiB；独立观察器≤480秒/512MiB。原始失败和成功分开，报告及脚本随工程，运行日志/原始DDS/UI/任务motion证据保留至ET7验收回退争议结束，2026-11-29复查。不删除/归档、不修改其他工程。生成运行日志相对路径登记runtime-evidence-bindings.json。仅公开业务API生成测试对象，无自建tick或控制发布者。

恢复对比完整ROS配置、实际初始位置<0.1m、全新session/launch与空motion；CARLA actor数字ID只在当前server/world内唯一，不用跨重启数字不等伪造身份要求。通信恢复后自车和四对象实际速度<0.05连续观察5秒；GP成功不解锁不由本例外推。

运行外层run-owned-case.py无论探针成功/失败/超时，均先恢复已登记暂停、关闭观察器，然后调用原stop入口；异常退出时父任务再次按原PID/start/boot/入口核验后恢复scene。不会因探针失败留下运动对象继续运行。原始motion完整性最终还需实际frame/身份/停稳尾段/故障码及manifest计数比对，complete字段不是单独完成判据。

只读资产核对：Git新增显示map3.txt修改标记，但45/46/47/48明文SHA256完全一致（363b9fae…），HEAD仍为此前登记的8192字节%TSD加密封装。未写入/还原/规范化该文件；known-map3-representation.json留身份比较，不能把Git表示差异当作本批源码功能修改。

## 首轮实际失败（2026-10-29）

fault-01在4对象实际运行→SCENE_AUTHORITY_LOST→4对象FAULT/制动停稳之后，持续锁存观察未通过。源内第287帧tick0.553256秒，BEFORE_TRUTH0.519618秒；与前帧的观测墙钟间隔0.599097秒，触发原MotionProgress 0.5秒连续证据门，虽速度近0/控制持续制动，stopped标志回落。这是生产真实时序失败，不是观察器延迟；observer在停止前未拿到最后慢帧，真实authority journal补齐。证据fault-01/stall-authority-findings.json。判据不放宽、不改stopped标志，未进入recovery。GPU启动第1样本另有热Active后恢复，原始保留，不视为已唯一归因。

暂停scene已恢复；外层无论失败正常stop0、launcher130、observer0，852源码无变更，9已登记进程均退出/registry空（fault-01/exit-audit.json）。四motion原始归档存在且manifest complete/outcome FAULT，仍待原始frame审计；未执行后续拒绝/UI/完整恢复检查，不算48通过。

另确认记录器跨根缺陷：s7 launch仅传session_dir，TaskRecorderNode仍默认旧root。四归档vehicle_spec_path读取旧工程，源码manifest哈希全部对应旧root；其中scene_manager_node与A实际版本不同（fault-01/recorder-source-binding-defect.json）。原始manifest不改写，不能用它证明A源码。当前实际A源版本另由source-before与启动身份记录支撑。后续49显式传当前root及当前包车辆配置，保持配置内容/格式/安全逻辑不变；该修复不豁免本次运行时停顿。
