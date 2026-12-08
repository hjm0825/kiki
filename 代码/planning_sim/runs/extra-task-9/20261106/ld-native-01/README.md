# ET9 B批：local_decision原生构建与测试

所属工程planning_sim，记录ID为ET9-LD-NATIVE-20261106-01，日期2026-11-06（Asia/Shanghai）。状态：B批原生构建与四目标测试通过；整车新链尚未接通。

修改、理由和授权权威入口：[LD-B01具体方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。用户明确批准B批；父库fearture@9d3d3017及已有改动保持，decision_planning_sim_feature@935f131ffbbef08ffb2b492d979755717eab6f01实施前干净。唯一模块变更为删除local_decision/COLCON_IGNORE空文件，保持mpc_planner-main/COLCON_IGNORE和所有原生算法/测试内容；不更新gitlink、不提交推送、不启动整车链。

路径基准：本目录相对工程根runs/extra-task-9/20261106/ld-native-01。build/install/log/tmp/ros-log为独立过程产物；依赖使用A当前ws/install及系统Humble，显式仅构建local_decision。沿默认构建类型、工程venv Python、最多4并发，累计构建/测试预算10分钟和2GiB，超限停止并记录。系统ROS在沙箱读取受限已由A批确认，本批直接申请宿主执行正常权限，不修改系统配置。

仅运行test_dynamic_decision_algorithm、test_dynamic_decision_gate、test_local_decision_engine、test_scenario_runner四个现有CTest目标。先核对源目录/二进制/依赖，再以未占用的ROS域189和localhost运行；失败不改判据、不补算法。结果只证明这些原生测试，不替代新链真实输入/消费者/车辆结果。

恢复方式：从上述模块提交恢复同路径空标记即可，不自动回退整库。来源指纹、差异、命令/结果、测试XML、失败原始日志和本报告为小型工程记录，随工程保留；生成树不进入Git、不外迁，保留至本批结论确认与回退需求结束后审查。当前忽略规则不覆盖本目录全部生成树，后续只按精确证据清单暂存，不整目录git add；未经授权不清理、不新增忽略配置。

## 实际结果

- 唯一模块差异为删除空COLCON_IGNORE，见[差异](module-change.diff)；[修改前清单](source-before.json)登记81个LD文件，收尾逐项SHA256核对其余80文件未变，仓库无额外未跟踪文件。没有改算法、测试预期或活动ws安装目录；父库gitlink未更新。
- [构建命令](build-command.txt)、[原始日志](build-01.log)、[结果](build-result.json)：成功，52.365秒。仅原`narrow_channel_simulation.cpp:78`的AddCell未使用警告；不影响构建及本次测试，无需超范围清理。初次清单命令对非ASCII文件名引用处理不当，在修改标记前失败，改用git ls-files -z后完成，经过见[过程说明](preflight-note.txt)，不是模块缺文件或产品修复。
- [来源核对](build-provenance.txt)证明构建源为当前LD、安装仅本批目录，消息依赖来自本工程ws/install。[测试命令](test-command.txt)、[原始日志](test-01.log)、[执行结果](test-result.json)：四目标全部通过，过程约4.08秒，未触发预算。
- 共有**111个用例**：动态算法9、动态门控13、engine/converter20、scenario/narrow69；0失败/错误。XML为[test_dynamic_decision_algorithm](test-results/test_dynamic_decision_algorithm.gtest.xml)、[test_dynamic_decision_gate](test-results/test_dynamic_decision_gate.gtest.xml)、[test_local_decision_engine](test-results/test_local_decision_engine.gtest.xml)、[test_scenario_runner](test-results/test_scenario_runner.gtest.xml)。用例名、哈希、源码核对和退出状态见[verification.json](verification.json)。
- 测试结束域189无残留进程；生成量187,160,953字节（核查时点，约178.5MiB）。构建/测试总约56.4秒，小于10分钟/2GiB预算。

在上述111个原生用例范围内未发现新增问题；这不证明现场动态输入、融合、失联恢复、窄道及整车执行已通过。结果是“原生单包基线已建立”，不是ET9完成。用户进一步明确“MPC-main不管，他本来就是不装到系统的”；该目录保持原样，不再作为本期检查或改造对象，说明不扩大ET9范围。

## 接续与交付边界

C批输入/启动/内部诊断/录制接线仍需具体方案批准；动态场景恢复启动和路径解析缺口仍未修复，第七地图子模块转换未实施。B批不生成CARLA场景文件，不以单测夹具冒充可加载整车场景。

本报告、source-before.json、module-change.diff、preflight-note.txt、两份command、两份result、两份顶层执行日志、build-provenance.txt、verification.json及test-results四XML为精确小型交付集合；当前未暂存提交。其余生成树沿上方保留条件待审查，失败/限制不因成功被覆盖或删除。
