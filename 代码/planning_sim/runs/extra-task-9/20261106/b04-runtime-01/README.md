# ET9 D4：B04道路几何收窄

2026-11-09后续修复已完成：D4-R02在新批次修复schema1平地图出生越界，实际ImportMap/物理支撑/地图服务通过，并独立恢复B01、零任务停机。本批原失败未覆盖；原平地包因原生重导入仅created_at更新，完整旧包事前保存在新批次before-import/，旧源图/世界内容不变。[修复与旧包定位](../../20261109/flat-startup-01/README.md)。B04道路收窄任务仍未运行。

2026-11-09最终恢复状态：**原B01地图选择及真实LoadScene恢复已通过，正常停机；B04算法仍未运行。** R01补上有界客户端快照等待后，在0.041687秒内观察到frame0/空列表→唯一真实ego；LoadScene成功、恢复后ego存活/停稳、位置/航向/目标正确，零任务/控制授权/油门。R01用时57.489秒，连同R00累计93.837秒；384项来源保持，三端口释放、会话为空。GUI未验，R00及原B04失败原样保留。新增脚本[restore-b01-observe-02.py](restore-b01-observe-02.py)、[审查](recovery-script-review-02.json)、[命令](recovery-command-02.json)、[原结果](recovery-02/result.json)、[逐消息复核](recovery-02/review.json)。原会话log/startup-20261109-150727共6838869字节、观察478537字节、ROS日志recovery-observer-ros-02/仅引用；脚本/小型结果随本批保留，未决B04复核与恢复需求结束前不清理。下方为历史过程。

2026-11-09 R01已获明确批准：新增restore-b01-observe-02.py及recovery-02/证据，补上客户端快照等待/actor库存留证，再核验原B01加载；最多250秒且计入原5分钟预算。原R00失败脚本/结果保持，不重写当前已选B01指针、不改生产。以下为此前结果，R01完成状态以新结果及本报告后续更新为准。

2026-11-09 D4-R00结果：**原B01地图已选回并实际启动，LoadScene恢复验证尚未完成。** 新观察客户端未取得唯一ego即断言停止，遗漏前批已有的最多3秒快照可见等待和actor库存留证；首次具体actor数量未保存，不能断言车辆丢失。原世界/规格绑定及41帧三维停稳有证据，零任务；36.348秒后正常停机、三端口释放、384项冻结来源保持。[原结果](recovery-01/result.json)、[复核](recovery-01/review.json)、[程序审查](recovery-script-review.json)、[命令](recovery-command.json)。原失败保留，当前不再是B04平地图；D4-R01一次有界观察修正及加载核验待批准，具体见[模块方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。

2026-11-09 D4-R00已获用户明确批准，开始停机选择原B01包及原入口真实加载恢复验证。新增程序[restore-b01.py](restore-b01.py)，本轮证据放recovery-01/，不覆盖run-01及原失败。当前为执行中，尚不声明恢复成功；零任务，不修生产或重试B04。小型恢复指针副本/命令/摘要随本批保留，观察与ROS/启动日志仅引用，未决问题与回退需求结束后按原约定审查。下方2026-11-06状态保留为历史。

2026-11-06，planning_sim，ET9-B04-RUNTIME-20261106-01。**准备失败，B04算法未测试，原B01活动地图尚未恢复。** 用户已批准D4；本次未修改生产代码/算法，未提交推送、未处理MPC-main。D4-R00停机选择原包及恢复核验待批准。[批准范围、失败原因及恢复方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。

## 实际进度

新增[三段地图源](../../../../scenarios/ET9-B04/route-source.json)与[采集程序](probe-b04.py)。地图4点3边、30/20/30米，方向/连接核验、原生导入审计与静态道路几何生成通过；原车型/速度元数据2条警告保留，不修改属性或生产覆盖。静态物理宽19.5/4.5/19.5米、预期LD宽18/3/18米尚未在真实收窄世界验证。

一次原入口会话导入该源图成功，得到schema1平地包maps/imports/1f7cbd9d70866d0f；随后原30秒三维停稳等待超时。没有调用PreviewRoadConfiguration或ApplyRoadConfiguration，没有保存scene.json，也没有StartTask，不能把本次记为窄道算法失败或通过。仅有地图源不等于可加载典型场景交付。

确认的准备缺口：schema1平地高度40.27988米，CARLA横向边界约±20.13994米；runtime仍沿固定spawn.y=38.26966米，位于地面之外。原记录自车持续下落，z最低-10504.408米、垂向速度最大453.718m/s，三维停稳未通过。SimStatus水平速度0/组件就绪不能证明物理支持正常；末尾odom跳到零速度不能当恢复成功，actor存活未补证。详见[原始样本及源码依据](verification.json)。不得靠放宽停稳门、等待坠落后归零或采集端传送补偿该问题。

收尾LoadScene(B01)被SCENE_WORLD_MISMATCH拒绝：原入口要求已处于相同bundle/world，不能跨图选择。我在D4收尾方案对该能力核对不足，原失败原样保留。ImportMap旧effective.json会重新生成平地，亦不能冒充选择原道路包。

## 当前状态与恢复

所有自有进程已退出，stop=0、launcher=130，端口2000/2001/2002关闭、会话登记为空；384项冻结来源无差异，B01/B02/B03原件保持。**maps/active_map.json仍指向新平地图c946ed9f…，当前一键入口尚未恢复B01。** 原B01道路包bb4ef84e…完整性本次已核验，未丢失。

D4-R00提请批准：停机核验/备份当前指针后，用现有map_bundle函数选择原B01包，再原入口启动并真实LoadScene核验恢复，零任务，随后停机；不修生产、不重试B04。精确目标与旧指针恢复材料：[recovery-choice.json](recovery-choice.json)、[active-map-after-failure.json](active-map-after-failure.json)。仅改选择不算运行验证；未获批不实施。

## 证据与保留

[preflight.json](preflight.json)、[runtime-source.json](runtime-source.json)、[map-source-provenance.json](map-source-provenance.json)保留身份/基线；[map-source-audit.json](map-source-audit.json)、[geometry-static-review.json](geometry-static-review.json)仅静态范围。[collector-review.json](collector-review.json)、[run-command.json](run-command.json)、[run-01/result.json](run-01/result.json)、[run-01/requests.jsonl](run-01/requests.jsonl)、[verification.json](verification.json)列实际执行与两项失败。原采集程序不改写，禁止直接重跑覆盖同批。

会话log/startup-20261106-182020，累计106.625秒、27241625字节；观察7301368字节，低于原15分钟/10GiB/512MiB预算。零任务，因而无任务录包/metrics，不以空证据或缺任务目录冒充数据完整通过；关键准备事实在原逐消息观察、operation与启动日志。新平地包5个文件是失败复核依赖，不清理。源图、必要小型包、报告和程序随工程保留；原会话/逐消息大数据仅引用。未决失败保留至准备缺口与恢复闭环、结论确认且无争议/恢复需求后审查；无自动迁移删除。

交付自审：[link-review.json](link-review.json)核对384项来源及403个导航引用，均无异常；列出Git携带与仅引用集合。当前B04没有scene.json是明确未完成状态，未建占位。活动指针恢复仍待D4-R00批准。

2026-11-09恢复收尾自审：[恢复导航与资产检查](recovery-link-review.json)记录本轮链接、384项来源、父库.gitmodules及候选提交状态，并列小型Git携带与原始流/启动日志仅引用范围。当前恢复已完成，以本报告顶部及R01结果为准；本段不更改上文历史失败。恢复不会使B04成为已交付场景，也不代表ET9整体通过。
