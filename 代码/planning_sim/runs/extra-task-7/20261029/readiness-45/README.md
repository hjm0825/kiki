# ET7 续推检查点45（2026-10-29）

所属工程 planning_sim；分支 fearture；起始版本和精确输入见 [Preflight](preflight.json)。本目录相对工程根为 runs/extra-task-7/20261029/readiness-45，当前状态 OPEN_NOT_ACCEPTED。历史43已完成有限方法测试，44仅预声明未执行。本轮用户已授权继续到可验收。

资料库位置已再次确认，两份工程/库内清单与LOCATION校验一致；未重新校验全部包，不把索引一致当原始证据完整性复验。代码暂存区结构完整且忽略。宿主GPU可用，沙箱查询失败不归因驱动。源码初始clean，环境目录存在，实际安装导入/测试待本轮核验。

## 运行阻塞及可审查修正方案

A的活动指针及其manifest引用原工作区。A本地六个资产存在，内容hash与声明对应。建议统一相对引用解析：active_map.manifest_path相对工程根；manifest.files相对manifest目录；绝对旧引用继续按原义读取以保持兼容，禁止猜测旧根自动重映射。保存/加载/校验/道路编辑/可视化/运行时/场景记录共享解析；新增包写相对引用，保留原schema与内容身份，路径不属于bundle identity。不批量转换历史包。

本次仅转换当前活动指针与其manifest的运行定位字段，候选为 [活动指针](proposed-active_map.json) 和 [manifest](proposed-map_manifest.json)。几何、source、effective、道路配置、xodr、audit原字节与全部内容校验值保持。历史source.original_path保持出处意义。两份生产文件写入前另存原始备份；当前候选仅供审查，未应用。

受影响代码预计 map_bundle、road_bundle、runtime_node、route_visualization、scene_manager_node；所有直接manifest读取点须检查；launch默认根/解释器消除原工作区硬编码，根启动入口保持。验证包括旧绝对路径兼容、相对路径从不同cwd加载、换目录后原位置存在和不存在、损坏/缺失拒绝、道路编辑往返、安装态真实消费者。范围依据PROJECT_CONTRACT第4/7/10节及AGENTS第2.2节需确认地图保护边界/持久引用变更后实施。

## 资料分类与下一步

报告、Preflight和候选随本任务保留；候选不是已实现能力。小型测试摘要随工程；原始测试证据至少保留至ET7验收、回退及争议关闭，2026-11-29复查，日期不授权删除。无本轮迁移/归档。地图范围确认期间继续安装态诊断回归与隔离身份验证；完成44、剩余真实矩阵、最终冻结回归/30分钟且≥600秒活动和用户现场验收后才可关闭。

2026-10-29 用户已明确确认上述范围，开始实施。修改前恢复点 `before-map-portability/`；53项安装环境方法/身份/异常隔离复验通过（unit.xml、unit.log），不覆盖真实DDS/物理验收。

独立源码审查未发现遗漏的manifest.files生产读取点；已有旧绝对引用包仍按旧义解析，未批量转换，后续联机不得静默使用其他worktree资源。39项地图/道路/辅助承载与换目录消费者验证通过（portability.xml），不代替完整回归和CARLA验证。Git进程读源码时可能见加密封装；本次8个修改文件均通过宿主Python明文与HEAD对比，审查差异source-incremental.patch、指纹source-readback.json。未修改的__init__.py和route_map_server/test/map3.txt在HEAD中为封装字节，保留原状；不纳入本次修复或伪造其diff。

原GID探针 `probe-original-gid.py` 已独立运行前审查并修正失败清理/证据门。使用隔离DDS域187，两个真实安装tracker正常launch，旧源保留原GID、新轮同epoch更换身份；生产authority journal须证明旧源拒绝、新源接受、旧launch退出后新源继续被接受、旧通道事件被忽略。只按采样验证无control_cmd消费者与额外health源，不声称任意瞬间全覆盖，不启动CARLA。单次上限约90秒，原始日志上限由2Hz源与有界时长约束（预算20MiB，异常超量由操作者停止自有探针）；输出每次新目录，不覆盖历史结果。

28包完整构建通过（build-workspace.log），810项完整适配器回归通过（regression.xml）；原生诊断/GP/UI共14个CTest目标通过（*-ctest.xml，内部gtest数量另按XML），不是完整lint全测试。安装态从/tmp加载当前活动地图全部路径属于A且六资产哈希保持（installed-map.json）。原发布者GID隔离实际验证及独立复核通过限定范围，见original-gid-01/result.json和review-original-gid.json。

44恢复方案及判据细化见process-exit-44-resumed-plan.json。当前首次真实会话live-launcher-01.json，原始运行事实由runs/.simulation-session/run_dir定位（完成后结果记录session），独立只读采集live-observation-01与实际Panel live-ui-01。联合退出只测此声明范围；使用原停止入口，退出和重启后审查。

首次observer v1到180秒退出时报告一次closed-file回调错误（live-observation-01/result.json），保留为失败，不宣称该次完整采集通过；v2的44注入前后100.58秒采集无错误。查本机Humble MultiThreadedExecutor发现其shutdown等待活动work但未显式drain线程池队列；本任务只读探针v3在关闭证据流前等待自身线程池队列结束，不改生产rclpy/仿真代码。v1/v2脚本和原结果保持。

44独立终审有限通过：review-process-exit-44.json。原始02/03计数/字节与摘要一致、各11源身份与GID匹配、两轮各16个启动/退出事件连续且全部accepted、22记录进程实例退出、852源hash保持。process-exit-44-audit.json为修正定位后的主审；运行原件通过runtime-evidence-bindings.json按工程根相对路径定位，旧session绝对路径仅作出处。两次会话分别log/startup-20261029-111311与log/startup-20261029-111958。

本批约198MiB（2026-10-29当次快照，不含两会话log）；包含可重建pytest夹具、关键原始DDS/UI/失败观察以及小型源码/报告。pytest输入/派生副本在验收/回退/争议关闭后进入清理审查，重建入口为本批日志中的pytest命令与对应版本源码；关键原始02/03、退出/重启和失败01证据至少保持完整最小集合。报告/脚本/必要小型摘要随工程；大jsonl与运行log沿既有Git忽略边界留本机，迁移须明确携带并核验，未执行归档或删除。
