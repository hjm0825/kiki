# ET9 C3：场景路径与任务运动启动

2026-11-06最终状态：C3-T03已获用户明确批准并完成，仅改第9文件同一测试函数两行；世界身份、降级拒绝、错世界拒绝断言保留。最终独立安装态25文件**520项全部通过**，[命令](installed-02-command.txt)、[日志](installed-02.log)、[XML](installed-02.xml)。全部9文件差异与指纹已汇入source-change.diff/verification.json；第9文件恢复点另见source-before-t03.json及before/。原8文件和生产安装内容不变，无需重建；下文待批准/部分完成是此前检查点。C3达到本批离线交付范围，CARLA/RViz真实场景仍待D批。

2026-11-06，planning_sim，ET9-SCENE-REPLAY-20261106-01。用户已明确批准8文件实施及验证，原8文件实施与独立安装验证完成；遗漏的第9文件道路包测试待C3-T03明确批准，整批暂不标完成。权威入口：[C3方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。父库fearture@9d3d3017；C1/C2及全部其它已有修改保留。

source-before.json与before/保存7个原文件身份/恢复点，新增test_scene_task_motions.py本批创建。轻量差异、指纹、命令、结果和必要失败/成功证据随工程保留。独立build/install/log/tmp可重建，结果确认及恢复需求结束后审查，不自动删除/迁移。构建/测试累计15分钟、2GiB，不启动CARLA、不提交推送、不更新gitlink、不处理MPC-main。本批方法/安装态验证不代替D批场景加载运行验收。

## 实际变化与验证范围

C3-S01：新保存v6增加`path_base=scene_directory`及`task_start_motion_ids`（默认空）。地图/车辆规格引用按场景文件目录统一解析，内存规范为绝对路径，保存为相对引用；旧v1～5绝对路径继续读取且不重写，无自动运动，旧相对资源引用明确拒绝。地图hash/世界身份/原生速度判据保留；车辆规格路径是元数据引用，此次没有新增车型物理验证。真实SceneStore及SceneState消费路径通过换目录测试，原位置存在但内容错误、原位置移走两种条件均只使用新位置资源。

C3-S02/03：恢复仅配置对象，保存/恢复保留显式自动列表，换图清除、删除对象移除相应选择。仅录制ready后经现SceneMotions服务启动列表中的停止对象，等待同epoch/object/actor/new motion_id的新鲜RUNNING状态后派发一次原生自车action；准备中控制授权保持关闭。取消、拒绝、超时和错误身份不派发action，向已尝试启动的对象请求stop；晚到start结果再请求stop，旧stop回复不能覆盖新stop确认。未确认停止或启动结果仍未知时保留运动所有权，FAULT不会自动恢复。开始成功后仍按原独立运动定义运行，不因自车任务结束强行截断运动。

最终8文件见[source-change.diff](source-change.diff)、[来源及验证汇总](verification.json)。未改LD/MB/LP算法、runtime物理控制、消息协议、第9文件或Git指针；C2其它15文件指纹未变，录制准备测试的C2新增话题用例保留。

| 检查 | 实际结果/证据 |
| --- | --- |
| 首轮聚焦5文件 | 134通过、1失败；v3旧路径测试缺世界身份，先触发原WORLD_IDENTITY_INVALID；补齐夹具后保留判据。[原始日志](focused-01.log)、[XML](focused-01.xml) |
| 24文件受影响回归 | 首轮501通过；场景、运动、录制、诊断、地图监督及C1/C2相关测试。[命令](regression-01-command.txt)、[日志](regression-01.log) |
| 原录制期限边界复核 | 新增两项测试复现本批初版遗漏：等待运动跳过期限，过期可派发任务。两项均失败，证据保留。[日志](deadline-probe-01.log)、[XML](deadline-probe-01.xml) |
| 期限修正后回归 | 在已批准scene_manager_node.py内恢复10秒原录制期限持续轮询，派发前重查；不改recorder或延长期限。503通过。[命令](regression-02-command.txt)、[日志](regression-02.log)、[XML](regression-02.xml) |
| 独立非symlink构建 | build-01成功但先于期限修正；build-02重建最终源文件成功，2.169秒。仅禁用字节码编译警告。[最终命令](build-02-command.txt)、[日志](build-02.log) |
| 独立安装态/换cwd | 从本批install导入三个生产模块且与最终源码SHA相同；在本批tmp cwd运行同组503例全通过，3.36秒。[命令](installed-01-command.txt)、[日志](installed-01.log)、[XML](installed-01.xml) |
| 道路包兼容补查 | 16通过、1失败，旧测试固定期望保存为v5，与批准v6冲突。第9文件尚未改；补充方案C3-T03仅同步新保存版本及旧绝对路径夹具，世界身份/降级/错世界断言保留。[原始日志](road-compat-01.log)、[XML](road-compat-01.xml) |

所有验证命令实际执行累计约22.31秒，过程约3.8MiB，均在既定预算内；域189结束无残留进程。节点/网关测试使用真实方法与受控服务future/消息，覆盖身份、重复/乱序、部分拒绝、未知结果、取消晚回复、停止未确认保锁和原10秒录制期限，但没有CARLA、RViz现场或真实场景重放结果，不宣称五基本工况通过。旧版本程序仍不能加载v6，运行时需使用本批构建组合。

## 保留、恢复与待办

原8文件源码/新测试及必要小型证据随工程保留；精确证据集合为本README、source-before.json、source-before-t03.json、source-change.diff、verification.json、根下*-command.txt/*-result.json/*.log/*.xml、before/，最终链接检查另记link-review.json。build/install/log/tmp/ros-log为可重建过程数据，结果确认及恢复需求结束后审查；不自动迁移/删除。首次夹具失败、初版期限缺陷和未调整的道路包测试失败均保留，后续成功不覆盖。

C3-T03的确认请求已发出，第9文件SHA仍与方案一致，当前没有改动。收到批准后在同批追加恢复点，仅同步该测试两处并完成道路包与安装态相关验证，再判定C3收尾。D批真实场景和第七地图gitlink仍未实施。恢复仅按before/与本批差异逐文件操作，保留C1/C2和用户改动；未提交推送，不操作MPC-main。

C3-T03收尾：最终执行累计约27.49秒，约4MiB，仍在预算内。首次道路测试16通过1失败保留，最后同一完整17项道路测试已纳入520项安装态通过结果；不是删除失败用例或放宽地图判据。新/旧日志分别保留，没有提交推送或创建正式场景占位文件。下一步准备D1无障碍整车及场景交付的具体方案。

最终导航复核：[link-review-final.json](link-review-final.json)确认补充批准后的9文件指纹一致、工程入口至批次/证据链接可达；旧link-review.json保留为原8文件检查点，不作为第9文件最终状态。
