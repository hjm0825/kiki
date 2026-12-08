# ET7 检查点47：真实回滚、旧请求隔离及明确重试

所属planning_sim，分支fearture，版本96f17bb＋45获批地图引用修复＋46测试。状态PREDECLARED_NOT_RUN。前序[46](../panel-identity-46/README.md)。复用10真实候选启动退出与32公开配置往返测试范围，不改生产算法、阈值、原始地图内容或接口。

唯一A空闲无任务/无对象会话：公开读取原配置，对一个现有edge仅生成maxspeed增量0.013的测试候选（不可变新包）；预览后核验所有运行引用均位于A。提交候选，核验候选实际launch父进程的boot/PID/start_ticks/入口/归属/operation/epoch和pidfd二次身份后SIGINT一次，要求真实FAILED/MAP_SWITCH_ROLLED_BACK、同epoch但8宿主新启动号。原ApplyRoadConfiguration请求未经重新预览再次发送必须拒绝ROAD_CANDIDATE_STALE，不能启动新事务或改变当前绑定；随后明确重新预览并手动提交同一编辑，要求新operation、新launch、成功切换。最后公开预览原配置并要求candidate_id精确匹配原bundle后应用恢复，不直接覆盖活动指针。原六份资产与manifest哈希必须未变，活动指针只允许公开事务更新时间字段，最终语义与原图一致。

连续只读采集真实GID、clock/applied、状态与身份、0.2秒graph样本；逐代帧/时钟单调、旧发布源不能在新代恢复后复活，事务交接由实际launch退出/新启动与真值帧记录核查，不把graph采样宣称无间隙证明。期间控制禁止，晚Panel与Marker只读核验每个成功恢复点。不重做32全部几何矩阵；不将空闲试验外推动态驾驶和完整ET7。

边界：总会话≤15分钟，独立观察器≤900秒/512MiB，事务原始事件≤128MiB；超限终止新增操作，尽力通过公开入口恢复原图，若恢复失败保留现场状态并按原正常stop退出，不能声称恢复。源码/脚本/配置冻结；原始失败与成功证据分别保留至ET7验收、回退及争议结束，2026-11-29复查；本次不归档删除。测试派生新bundle留在maps/imports，按本批登记来源和恢复依赖，不自动清理。运行目录在runtime-evidence-bindings.json登记工程根相对路径。

运行前隔离生成已核验：b_147原maxspeed=0.5→0.513→0.5，候选5f6302b8…，回原bundle bb4ef84e…精确一致（offline-roundtrip.json）；派生临时包在offline-roundtrip，仅重建材料，不作为CARLA证据。选择原非整数属性是为了保留canonical JSON类型：首edge原整数1经ROS读取为1.0，写回可能改变bundle身份，生产未更改；此批不宣称整数/浮点表示归一化能力。原有六资产保持。

47审查补强：任务/运动/障碍状态也须1.5秒内新鲜；探针600秒停止新增操作、含恢复720秒硬截止，超时记录恢复未验证并交父任务正常stop，不无限延长cleanup。观察器900秒上限另行保留。

## 联机结果（2026-10-29）

live-01在88.568秒完成真实失败回滚、旧请求拒绝、显式重新预览重试成功、公开事务恢复原图四项。原Apply请求重发和重新预览后的Apply字段完全相同，后者有新operation_id；前者ROAD_CANDIDATE_STALE，期间无新事务/重启。四个检查点实际Panel各11源身份核验与晚Marker DELETEALL后完整替换均通过。原六资产及manifest哈希不变，活动指针语义回原bundle，仅公开提交的committed_at更新。

连续采集1372个clock、1371个applied、533个graph样本；4个实际发布代次按顺序交接，无旧GID返回，每代clock/frame单调，1482个去重源内frame连续且代次时间区间无重叠。失败候选实际启动/退出但未形成输出代次；真实launch日志5轮runtime均先退出再下一轮启动。所有实际applied全制动/禁止。此为收到的数据、源内窗口与生命周期组合证据，graph样本不证明任意未采样瞬间。主审audit-rollback-retry.json有限PASS，独立review-47.json另核。

正常stop返回0，入口130，journal登记及成功/失败候选共43个进程实例已确认退出，注册为空。源码852文件运行期间无变更。原始事件、观察器和运行日志独立保留；测试生成新包maps/imports/et3-5f6302b8bc619a01b47fef6dc0e0d696928d600eb4309efafc74936ba93c41d0已在runtime-evidence-bindings.json挂接，暂保留供失败/重试复核，不自动清理。完整ET7仍OPEN；业务旧请求仅覆盖ApplyRoadConfiguration，不外推任意任务/运动请求。
