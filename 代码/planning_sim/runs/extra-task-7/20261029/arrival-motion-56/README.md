# ET7 检查点56：原生到点后四对象独立运动

所属planning_sim，fearture，96f17bb＋45/49–53/55，生产源码不改。前序[54显式恢复](../explicit-recovery-54/README.md)及[55退出现场](../scene-exit-observation-55/README.md)。本批只证明T7-04有限场景，不替代150m代表任务/600秒活动/30分钟原门。旧时序失败和scene受控退出异常保持OPEN。

正常空会话，在原直路放置两车两人（前方20/40/60/80m，原车0.5、人0.8m/s），各90m直线路线；自车公共SetGoal前方10m、StartTask，最多90秒等原SUCCEEDED，并核原manifest/metrics验收，不注入轨迹/控制或改判据。到点后连续5秒核实际自车<0.05m/s且禁止控制、同四actor/motion/epoch保持RUNNING、实际速度>0.2m/s与位移、无故障/碰撞及当前身份；随后公共stop与实际停稳/归档/UI。最早motion开始至窗口末的真实时长/路线余量记原数据。原任务FAILED/CANCELED、对象提前结束或超时均失败，独立归因不改原结果。

最长前方170m仍在现有l_53直路内，左右各9.75m；route-preflight.json记录原图哈希、精确线段投影和余量。运行初期在未放对象前用只读CARLA cast_ray抽样路面和横向支撑，核world XML hash与本会话原图一致；不tick、不放置/改世界。该前置观察负载独立标时，不当最终长稳窗口。

探针沿48–55已审查身份/公共服务/Panel/归档框架，新增任务与到点后观察；外层沿55仅本批case/probe选择，仍严格自有会话正常停止及两秒尾采集。探针≤4分钟、单场≤10分钟、probe原始≤256MiB/observer≤512MiB，超限失败退出。输入/脚本/轻量报告随工程，原始失败与过程副本到ET7验收及回退/争议结束后复查，2026-11-29复查，无清理归档提交。

前置检查：实际依赖导入/参数帮助通过，安装CARLA客户端签名确认worker_threads；只读客户端限定1工作线程。磁盘可用751GiB，代码待整合区结构/隔离标记均在位且ignored；未复制/加入构建。探针去除未使用的失联暂停动作，新场景只调用公开任务/运动服务。

启动前判据修正（未运行）：原S8 evaluate_acceptance把任何obstacles_observed任务归为obstacle_stop并要求CANCELED，混合到点不能同时满足原aggregate PASS。保留原metrics/分类/失败，不改生产分类、不假造通用验收PASS。本T7-04行为用例要求原SUCCEEDED，原公共完整性/rosbag/碰撞/横向误差/停稳/时序检查均通过，并用原已有到点位置/朝向阈值核其原测量；5秒独立运动紧接终态，之后等档案。该独立行为审计不补齐/宣称原S8混合场景自动分类能力，原aggregate限制单列待处置。T7-01空障碍150m代表任务仍须原完整自动验收通过。

预审同时修正（身份细节以下段为准）：每个start登记接纳状态，只有异步终态确认的实际actor/motion/epoch用于清理，未知回执显式标记；业务≤240秒，失败公共清理独立≤20秒（随后Panel≤17秒），外层探针等待290秒并保留原终止/normalstop，总最坏预算仍小于10分钟。地图hash与路线预检绑定、等到点期间新鲜度/身份、位移积分同首末帧、最终精确4对象集合均核。Panel仅当前身份文字范围，不冒充现场视觉。

第二轮预审修正：公共ControlMotion接纳回执只有operation_id，actor/motion由匹配的OperationStatus.SUCCEEDED给出。现在先登记operation/object/epoch待身份，匹配终态核object/epoch与非空真实身份后才登记可清理对象；未知终态不猜身份，正常自有会话stop兜底。初版probe-boundary-checks.json因夹具误把内部runtime身份放入公共接纳回执而不采信；原文件保留，v2按真实公共回执0/空串+异步终态复核。

本轮采集已结束（arrival-01，log/startup-20261029-135157）：原SUCCEEDED，到点误差0.165622m/0.007142rad；随后5.0004秒四对象保持RUNNING，两车各约2.598m、两人各约4.000m，公共stop后物理停稳。原S8 acceptance.passed=false、scenario=obstacle_stop及五项失败完整保留；独立原始证据审计见[复核报告](independent-review.json)：45项核验无失败，结论为有限T7-04行为通过且保留开放限制。不能将此有限行为结果称为S8或完整T7-04通过。

生产847文件冻结未变；86份嵌套明细/858帧有效，本窗口无>100ms帧，不消除48–52失败。正常stop返回0，状态释放，已记录launch宿主均退出；tracker在SIGINT后take_message抛转换RuntimeError、exit1，scene本轮正常。详见shutdown-audit.json；相同异常文本不等于已证明共同根因，受控退出问题继续OPEN。

用户最新要求执行到下一阶段先停止；本次边界为56本轮实测/审计/登记结束，不启动57、道路综合或最终长稳。恢复工作时先读checkpoint-56.json及原剩余矩阵，保留时序/受控退出/S8混合分类限制，继续最小未覆盖组合与最终冻结门。资料总入口与实施记录已挂接；原始流/会话日志留本机（Git不携带完整数据），本批未移动、删除或归档。

阶段状态与续接入口：[checkpoint-56.json](checkpoint-56.json)；[证据位置与保留范围](evidence-manifest.json)。本阶段完成，按用户要求停止，ET7仍OPEN_NOT_ACCEPTED。
