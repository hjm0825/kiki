# R1-IMPL-20261112-01：GP 3.0.3 本机验证完成

2026-11-12用户授权本地Git提交，push由用户执行；[本批提交状态与范围](git-commit-record.md)。下文未提交描述保留为验证时点。

2026-11-12，planning_sim。当前结论：**GP_LOCAL_R1_VERIFIED_ARM_PENDING**。在活动ws的route_planner_sim_feature实现起终点接入、逐次新图重规划、中文故障事件发布；GP package.xml=3.0.3，CHANGELOG恰列三项。用户补充要求的关键glog摘要已实现并由实际日志核验。

权威修改/授权/方案/失败：[实施记录](../../../../docs/内环/阶段/R/R1-全局规划优化/实施与验证.md)；[需求](../../../../docs/内环/阶段/R/R1-全局规划优化/需求与决定.md)。来源GP 41aea40/messages b103d07上的本批未提交差异，详细文件与SHA256见global_path_planner-final-files.json、messages-final-files.json及两份-final.diff；旧-working.diff为中间阶段，保留不当作最终代码。

## 最终证据

- [结构化结果](summary.json)、[JUnit实际用例计数](unit-counts.json)：OFF 56例、ON 82例，全部通过；不把colcon的62/89（含CTest封装）当实际用例数。
- 最终构建/制品仅使用`off-release-03/`、`on-release-03/`，构建日志为off-release-03.log/on-release-03.log。两套真实DEB各8/9个，GP单包包含route_planner+planning_fault；ld_logger_msgs是单独依赖。制品文件、JSON哈希、消息依赖及与活动源码一致性：[OFF检查](off-inspection-03.json)、[ON检查](on-inspection-03.json)。本机amd64，不用于ARM直接安装。
- 真实DEB解包运行：[OFF 25项](off-deb-node-03/result.json)、[ON 25项](on-deb-node-03/result.json)。涵盖界内/外、有限端部、采样/圆弧连续接入、整图无效宽度、Route/TSP、连续重规划、永久禁行、失败恢复、单事件日志、不随心跳重复、初始化错误、诊断开关及心跳。三个自有进程均退出0；没有CARLA车辆运行。
- 两模式解包SDK真实C++日志消费者构建通过：off-consumer-03.log/on-consumer-03.log。原字段`from`是Python关键字，Humble生成的Python消息模块有语法错误；本轮保持指定消息格式，只声明C++消费验证通过，不宣称Python/ros2 topic echo可用。
- 实际glog：[代表性原文摘录](glog-examples.txt)，原始日志位于两节点批次glog/及invalid-glog/；逐请求输入/实际响应与点云在requests-results.jsonl，logger.log为真实订阅内容。glog中publish_returned表示发布调用返回，接收由logger.log独立验证。
- [源码包恢复输入哈希](restored-03/inputs.json)：在新flat工作空间解包后，不设诊断变量直接make.sh，实际生成OFF GP 3.0.3-r1.1.off DEB（restored-build-03.log）。未屏蔽原工程，不宣称原工程不可访问或异机恢复已验。

## 复现

从工程根执行`bash runs/r1/20261112/implementation-01/build-release.sh OFF <新的批次标识>`（ON同理），沿真实源码打包；脚本不覆盖旧批次。verify-release.sh接受对应数字批次，执行隔离单测、解包SDK及节点验证，单次节点上限180秒。需要本机ROS工具链和DDS权限；不运行系统安装或CARLA。

[可加载ROS地图输入](off-deb-node-03/map-input.json)是GeometryGraph的标准消息字段JSON；`probe_r1.py --map-input <该文件>`通过set_message_fields加载并由真实/map/get_route_map服务提供。ON最终测试已实际读取OFF交付的该文件。请求和点云工况由同一探针明确重放并逐项保存；此为GP服务级复现输入，不冒称RViz/CARLA SceneDocument。运行方式及环境见verify-release.sh；消费端日志QoS为reliable+transient_local，depth=10。

## 范围、已知问题与保留

活动ws/build/install未覆盖，无Git提交/推送；pending未修改，ARM、实际APT安装/版本回退、车端真实输入联调待验。3.0.3按用户要求设置，版本排序低于旧3.0.21；现场须明确选择版本并保留回退方案。

off-node-01/02/03及off-build-01/off-consumer.log等原失败保留，原因见实施记录。旧TSP缺少id数组时存在越界缺陷，非法输入未修复；合法TSP及其既有失败工况回归通过。本轮不把合法输入补齐当修复旧缺陷。on-release-01及OFF/ON release-02为阶段试制，不部署。

批次当前约752MiB，低于20GiB预算。方案、JSON摘要、JUnit结果、源差异、脚本、必要地图/输入和glog摘录随有效版本保留；独立build/install/DEB/源码包和试制快照是本机可重建过程数据，本任务及回退期结束后审查，不自动归档/删除；原失败证据保持。__pycache__为测试脚本派生产物，不入Git、不迁移。无资产迁移或删除。
