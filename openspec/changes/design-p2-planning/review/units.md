# 5.1　生产编译单元复核

2026-12-15，按[固定构建步骤](../../baseline-p1-planning/evidence/dec15-build/README.md)的 release/build 检查。逐一比较依赖文件指向的相对路径在工作区和 Git 对象 `81c17086:算法/P1/src/…` 中的主源码，54 份相同。按目标目录与编译单元计数，同名源文件勿合并。[工程核验](engineering.md)说明如何解释这些证据。

复查时递归取 `*.cpp.o.d`，排除 rosidl、local_decision_simulation 和 narrow_channel_closed_loop_test。ROS 表示依赖含 `/opt/ros/`，消息表示出现 `/(msg|srv|action)/detail/`。对两者皆无的对象用 `nm -uC` 复核 google、printf/puts、chrono/time、rand/srand、GOMP_/omp_ 引用，并查主文件 M_PI。符号筛选只定位复核对象，无命中不证明纯函数或平台独立。其余单元末栏为拆分检查方向。

| 构建目标 | 相对 P1/src 的源码 | 依赖命中 | 复核结果或处理 |
|---|---|---|---|
| decider | [decider/src/common_decider.cpp](../../../../算法/P1/src/decider/src/common_decider.cpp) | ROS、消息 | 分离场景规则和 ROS 数据 |
| decider | [decider/src/decider.cpp](../../../../算法/P1/src/decider/src/decider.cpp) | ROS、消息 | 分离场景规则和 ROS 数据 |
| decider | [decider/src/decision_manager.cpp](../../../../算法/P1/src/decider/src/decision_manager.cpp) | ROS、消息 | 分离场景规则和 ROS 数据 |
| decider | [decider/src/general_scene_handler.cpp](../../../../算法/P1/src/decider/src/general_scene_handler.cpp) | ROS、消息 | 分离场景规则和 ROS 数据 |
| decider | [decider/src/intersection_scene_handler.cpp](../../../../算法/P1/src/decider/src/intersection_scene_handler.cpp) | ROS、消息 | 分离场景规则和 ROS 数据 |
| decider | [decider/src/narrow_scene_handler.cpp](../../../../算法/P1/src/decider/src/narrow_scene_handler.cpp) | ROS、消息 | 分离场景规则和 ROS 数据 |
| decider | [decider/src/obstacle_scene_handler.cpp](../../../../算法/P1/src/decider/src/obstacle_scene_handler.cpp) | ROS、消息 | 分离场景规则和 ROS 数据 |
| decider | [decider/src/platform_scene_handler.cpp](../../../../算法/P1/src/decider/src/platform_scene_handler.cpp) | ROS、消息 | 分离场景规则和 ROS 数据 |
| geo_lib | [geo_lib/src/geo_ulti.cpp](../../../../算法/P1/src/geo_lib/src/geo_ulti.cpp) | 未命中 | 标准输出或格式化，核数学常量 |
| local_decision_core | [local_decision/src/behavior_selector.cpp](../../../../算法/P1/src/local_decision/src/behavior_selector.cpp) | 未命中 | 日志 |
| local_decision_core | [local_decision/src/constraint_builder.cpp](../../../../算法/P1/src/local_decision/src/constraint_builder.cpp) | 未命中 | 日志 |
| local_decision_core | [local_decision/src/dynamic_decision.cpp](../../../../算法/P1/src/local_decision/src/dynamic_decision.cpp) | 未命中 | 未见所查符号 |
| local_decision_core | [local_decision/src/dynamic_decision_interface.cpp](../../../../算法/P1/src/local_decision/src/dynamic_decision_interface.cpp) | 未命中 | 未见所查符号 |
| local_decision_core | [local_decision/src/failure_monitor.cpp](../../../../算法/P1/src/local_decision/src/failure_monitor.cpp) | 未命中 | 日志 |
| local_decision_core | [local_decision/src/lane_change_scene_recognizer.cpp](../../../../算法/P1/src/local_decision/src/lane_change_scene_recognizer.cpp) | 未命中 | 未见所查符号 |
| local_decision_core | [local_decision/src/local_decision_engine.cpp](../../../../算法/P1/src/local_decision/src/local_decision_engine.cpp) | 未命中 | 日志 |
| local_decision_core | [local_decision/src/narrow_passage_detector.cpp](../../../../算法/P1/src/local_decision/src/narrow_passage_detector.cpp) | 未命中 | 日志、标准输出或格式化 |
| local_decision_core | [local_decision/src/obstacle_analyzer.cpp](../../../../算法/P1/src/local_decision/src/obstacle_analyzer.cpp) | 未命中 | 日志 |
| local_decision_core | [local_decision/src/obstacle_decider.cpp](../../../../算法/P1/src/local_decision/src/obstacle_decider.cpp) | 未命中 | 日志 |
| local_decision_core | [local_decision/src/ros_msg_converter.cpp](../../../../算法/P1/src/local_decision/src/ros_msg_converter.cpp) | ROS、消息 | 节点或消息转换留适配层 |
| local_decision_core | [local_decision/src/route_matcher.cpp](../../../../算法/P1/src/local_decision/src/route_matcher.cpp) | 未命中 | 未见所查符号，核数学常量 |
| local_decision_core | [local_decision/src/scene_fusion_policy.cpp](../../../../算法/P1/src/local_decision/src/scene_fusion_policy.cpp) | 未命中 | 日志 |
| local_decision_core | [local_decision/src/scene_recognizer.cpp](../../../../算法/P1/src/local_decision/src/scene_recognizer.cpp) | 未命中 | 日志 |
| local_decision_dynamic_ros_adapter | [local_decision/src/dynamic_decision_ros_adapter.cpp](../../../../算法/P1/src/local_decision/src/dynamic_decision_ros_adapter.cpp) | ROS、消息 | 节点或消息转换留适配层 |
| local_decision_node | [local_decision/src/local_decision_node.cpp](../../../../算法/P1/src/local_decision/src/local_decision_node.cpp) | ROS、消息 | 节点或消息转换留适配层 |
| local_path_planner | [local_path_planner/src/debug.cpp](../../../../算法/P1/src/local_path_planner/src/debug.cpp) | ROS、消息 | 分离轨迹算法和节点 |
| local_path_planner | [local_path_planner/src/hermite_curve.cpp](../../../../算法/P1/src/local_path_planner/src/hermite_curve.cpp) | ROS、消息 | 分离轨迹算法和节点 |
| local_path_planner | [local_path_planner/src/local_path_planner.cpp](../../../../算法/P1/src/local_path_planner/src/local_path_planner.cpp) | ROS、消息 | 分离轨迹算法和节点 |
| local_path_planner | [local_path_planner/src/main.cpp](../../../../算法/P1/src/local_path_planner/src/main.cpp) | ROS、消息 | 分离轨迹算法和节点 |
| local_path_planner | [local_path_planner/src/object_collision.cpp](../../../../算法/P1/src/local_path_planner/src/object_collision.cpp) | ROS、消息 | 分离轨迹算法和节点 |
| local_path_planner | [local_path_planner/src/rolling_log.cpp](../../../../算法/P1/src/local_path_planner/src/rolling_log.cpp) | ROS、消息 | 分离轨迹算法和节点 |
| local_path_planner | [local_path_planner/src/strategy.cpp](../../../../算法/P1/src/local_path_planner/src/strategy.cpp) | 未命中 | 未见所查符号，核数学常量 |
| local_path_planner | [local_path_planner/src/transform_global_plan.cpp](../../../../算法/P1/src/local_path_planner/src/transform_global_plan.cpp) | ROS、消息 | 分离轨迹算法和节点 |
| local_path_planner | [local_path_planner/src/velocity_set.cpp](../../../../算法/P1/src/local_path_planner/src/velocity_set.cpp) | ROS、消息 | 分离轨迹算法和节点 |
| et7_diagnostic_source | [module_diagnostics/diagnostic_source.cpp](../../../../算法/P1/src/module_diagnostics/diagnostic_source.cpp) | ROS、消息 | 进程身份、线程及发布留宿主 |
| move_base_core | [move_base/src/move_base.cpp](../../../../算法/P1/src/move_base/src/move_base.cpp) | ROS、消息 | 拆出阶段与路线加工 |
| move_base_node | [move_base/src/move_base_node.cpp](../../../../算法/P1/src/move_base/src/move_base_node.cpp) | ROS、消息 | 节点或消息转换留适配层 |
| planning_fault | [planning_fault/src/plan_fault.cpp](../../../../算法/P1/src/planning_fault/src/plan_fault.cpp) | 未命中 | 未见所查符号 |
| route_map_server | [route_map_server/src/main.cpp](../../../../算法/P1/src/route_map_server/src/main.cpp) | ROS、消息 | 分离内容解析和文件监视 |
| route_map_server | [route_map_server/src/map_parser.cpp](../../../../算法/P1/src/route_map_server/src/map_parser.cpp) | ROS、消息 | 分离内容解析和文件监视 |
| route_map_server | [route_map_server/src/map_server.cpp](../../../../算法/P1/src/route_map_server/src/map_server.cpp) | ROS、消息 | 分离内容解析和文件监视 |
| route_map_server | [route_map_server/src/route_map.cpp](../../../../算法/P1/src/route_map_server/src/route_map.cpp) | ROS、消息 | 分离内容解析和文件监视 |
| route_planner | [route_planner/src/dji.cpp](../../../../算法/P1/src/route_planner/src/dji.cpp) | ROS、消息 | 对照 core 剥离消息转换 |
| route_planner | [route_planner/src/plan_validation.cpp](../../../../算法/P1/src/route_planner/src/plan_validation.cpp) | ROS、消息 | 对照 core 剥离消息转换 |
| route_planner | [route_planner/src/road_geometry.cpp](../../../../算法/P1/src/route_planner/src/road_geometry.cpp) | ROS、消息 | 对照 core 剥离消息转换 |
| route_planner | [route_planner/src/route_planner.cpp](../../../../算法/P1/src/route_planner/src/route_planner.cpp) | ROS、消息 | 对照 core 剥离消息转换 |
| route_planner | [route_planner/src/route_planner_config.cpp](../../../../算法/P1/src/route_planner/src/route_planner_config.cpp) | ROS、消息 | 对照 core 剥离消息转换 |
| route_planner | [route_planner/src/tsp.cpp](../../../../算法/P1/src/route_planner/src/tsp.cpp) | ROS、消息 | 对照 core 剥离消息转换 |
| route_planner_node | [route_planner/src/route_planner_node.cpp](../../../../算法/P1/src/route_planner/src/route_planner_node.cpp) | ROS、消息 | 节点或消息转换留适配层 |
| route_planner_core | [route_planner/core/src/dji.cpp](../../../../算法/P1/src/route_planner/core/src/dji.cpp) | 未命中 | 日志，核数学常量 |
| route_planner_core | [route_planner/core/src/plan_validation.cpp](../../../../算法/P1/src/route_planner/core/src/plan_validation.cpp) | 未命中 | 未见所查符号 |
| route_planner_core | [route_planner/core/src/planner.cpp](../../../../算法/P1/src/route_planner/core/src/planner.cpp) | 未命中 | 日志、标准输出或格式化、时钟、全局随机，核数学常量 |
| route_planner_core | [route_planner/core/src/road_geometry.cpp](../../../../算法/P1/src/route_planner/core/src/road_geometry.cpp) | 未命中 | 未见所查符号，核数学常量 |
| route_planner_core | [route_planner/core/src/tsp.cpp](../../../../算法/P1/src/route_planner/core/src/tsp.cpp) | 未命中 | 时钟、全局随机、并行 |
