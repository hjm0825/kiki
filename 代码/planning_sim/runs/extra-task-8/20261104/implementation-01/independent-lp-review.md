# ET8 LP候选专项：真实方法测试设计

2026-11-04；只读设计，没有修改生产源码或运行测试。对象为 local_path_planner::LocalPathPlanner。

## 夹具入口与初始化

用真实 `initialize(name, rclcpp::Node::SharedPtr, std::shared_ptr<tf2_ros::Buffer>)`。不能用configure或Nav2 setPlan(nav_msgs::Path)/compute(PoseStamped,Twist,GoalChecker*)：这些当前是空实现。node使用隔离ROS域、debug_enable_1/2=0和ET8已确认dynamic_decision_adapter.enabled=false/narrow_adapter.enabled=false。保留候选接管阈值，尤其stable_cycles=5、cte=0.4、yaw=0.785、speed=0.05、steer_deg=0（轮角仅记录，不是接管硬条件）。默认构造函数本身没有完成所有POD初始化，不能仅构造然后任意调用compute。

用public `setPlan(const sta_nav_msgs::msg::Curve&)`建立真实非空路径：type=1、resolution=0.05，100个点(x=i*0.05,y=0)，orientation.w=1，curs=0、vels=0.5，以及同长度llanenum/rlanenum/lanewidth；limit.direct=3/maxspeed=0.5（NavLimit外部forward编码为3，setLimit映射到内部direct_=1）、起终点/限值保持有效，endnode.orientation.w=1。不要用name=respawn捷径，它跳过速度规划和部分正常状态初始化。确认setPlan返回true、global_path_size>0、static_global_plan非空。点路径会按原逻辑附加延长段，断言有效路径与延长段范围分别读取，不能假定static_global_plan.size()==100。

现有private member access模板可直接复用；public方法无需友元。不要复制实现到测试，也不要用空PlanningInput/DeciderOutput回调假装验证非空业务。

## 1. 手动→自动接管

实际触发使用private `tele_typeCB(const std_msgs::msg::UInt8MultiArray::SharedPtr)`：data={0}进入手动，再data={1}进入自动。不要直接将auto_takeover_pending置true代替模式切换。

建议流程：

- 初始化/非空setPlan后，通过chassisCallback输入真实轮角（real_angle，例如10度），通过updateVehiclePoseState设位姿。可把fixture的旧active路径/近点/速度/绕障状态设为有历史状态，明确这些是前置状态，不是生产修复。
- 手动调用两compute入口应保持linear.x/throttle为0，不得因给了非零target_speed而自动起步；使用非空计划。
- 0→1后断言pending=true、stable_count=0、last_speed_set=0、last_steer_set按当前真实轮角转弧度，global_plan恢复static_global_plan、is_avoid=false、旧近点清零。不要误要求真实轮角被清零。
- public `holdForAutoTakeover(VehicleControl&, const char*)`分别用pose=(2,1,yaw0)（CTE不满足）、pose=(2,0,yaw1.0)（朝向不满足）、真实滤波速度>0.05、locate_state非0验证仍hold。控制消息先填非零哨兵，每次返回true时应linear.x/y、angular.x/z、throttle为0，brake=1，steer=0，pending仍true，stable_count重置为0。定位状态的直接私有前置值只证明此gate条件，不冒充已验证全定位回调链。
- 满足pose=(2,0,yaw0)、speed=0、locate_state=0后，连续前4次true、第5次false，pending=false、nearest/follow重新定位到有效静态路径约index40、first_control=true、last_speed=0、last_steer仍源自实际轮角。可在连续满足中插入一次不满足，证明连续计数重置，不降低5周期阈值。
- 再自动→手动应取消pending并清计数。可以在等待期间按两compute真实入口验证0输出；合法恢复后的实际行驶仍由仿真链验证，helper门控通过不等于车辆已成功起步。

注意：cfg_auto_takeover_steer_deg=0表示轮角硬门禁用，不能把10度轮角仍允许合法恢复写成失败；改阈值使其通过也不允许。

## 2. 空云清障/恢复及两个compute入口

private `cloudCB(sensor_msgs::msg::PointCloud2::SharedPtr)`。用pcl::toROSMsg构造字段齐全的finite PointXYZ云：有限点→合法width0,height1空云→有限点→NaN-only云。NaN-only必须is_dense=false，否则PCL按dense标记可跳过NaN剔除。断言obs_points_由非空到空到非空再到空，有限点坐标应符合已配置lidar平移/yaw（可读成员算预期，或沿仿真已有零外参参数），不随意改点内容。

两个真实public重载：

- bool computeVelocityCommands(VehicleControl&, Pose)
- bool computeVelocityCommands(VehicleControl&, Pose, Pose target_pose, double target_speed, bool is_stop)

compute云转换位于manual/auto_takeover早退之后，因此必须在非空真实计划、非manual、非takeover等待下运行。先有限云并调用compute，确认global_obs_points_实际成为非空，再空云并调用同入口，断言global_obs_points_清空且未崩溃；恢复有限云再调用应重新非空。全局点过滤要求|x|、|y|≤10，选近原点合法测试位姿和点，避免因为正常范围过滤导致错误判断。

两个入口分别做上述循环；不能只调用cloudCB或以compute前global_obs_points本来为空当作transform分支清障证明。提供正常grid/定位/风险/速度输入，保留实际compute返回值及error_code，若后续控制阶段合法拒绝，不隐瞒或把它当完整控制通过。此专项只验证点云清缓存、两入口经过真实转换及恢复；完整绕障/行驶需仿真验收证据。

## 3. 偏心origin坐标

private `gridmapCallback(OccupancyGrid::SharedPtr)` 与 `cv::Point XY2map(double robot_x,double robot_y,double robot_yaw,double tx,double ty)`。

合法grid：base_link、width20、height12、resolution0.5、origin=(-3,-1)、orientation.w=1、data长度240，data[6*20+8]=100其余0。通过gridmapCallback设置状态（不直接改origin做假入口）。XY2map(1,1,pi/2,1,0)应返回(8,6)，cv_map_.at<uchar>(6,8)==255；这同时覆盖旋转、非中心origin和row-major写法。仅将origin.x改-2.5重新回调，同一点应变(7,6)，确认origin变化触发实际重建。可在本有效范围内加一个分数坐标验证floor，不扩非法分辨率或所有极端越界。

## 4. 原始微小里程计速度不归零

private `odomCallback(nav_msgs::msg::Odometry::SharedPtr)`。输入精确0、+5e-5、-5e-5，robot_raw_speed_应与输入双精度赋值一致。正向direct=1且旧real=0时+5e-5应更新real为0.7*raw（数值误差容差足够小）；正向收到负速度时，候选业务会保留raw但提前拒绝real滤波更新，不能错误要求real变负。另用正常reverse路径/状态direct=2验证负微速进入原0.3旧real+0.7raw滤波。此处不把signed-direction过滤删掉，也不将raw先归零。阈值/正反向语义保持候选。

## 所需成员类型

- obs_points_: pcl::PointCloud<pcl::PointXYZ>；global_obs_points_: std::vector<Geolib::Point>。
- global_plan_、static_global_plan_: std::vector<geometry_msgs::msg::PoseStamped>；global_path_size_、point_index_nearest/follow、extended_begin_index_: unsigned int；has_extended_segment_: bool。
- is_handle_control_、auto_takeover_pending_、hold_brake_、first_control_、is_first_fixed_、is_avoid_: bool；auto_takeover_stable_count_/wait_count_、hold_brake_count_、locate_state_: unsigned int。
- robot_raw_speed_、robot_real_speed_、robot_steer_angle_、last_speed_set、last_steer_set、lidar_x_/y_/z_/yaw_：double；direct_: int。
- originx_/originy_/resolution_/cv_width_/cv_height_: double（即使width/height赋值来自整数）；cv_map_: cv::Mat。
- robot_pose/control_log为匿名struct，不必定义成员指针完整type；优先用public updateVehiclePoseState和正常输入改变，必要读取以auto模板推导，不复制结构声明。

## 编译/运行边界

测试必须链接真实local_path_planner.cpp及其真实依赖实现（当前生产为executable，不能只包含header）。可复用同源列表建独立测试目标，或采用项目已有最小构建组织；不要为此展开架构重构。测试数据、参数与来源在检查点记录。单进程隔离域、短时执行，不开CARLA/仿真debug定时器、不控制其他会话。无本次运行证据，因此本报告只是设计，不宣称上述能力通过。


## 实际candidate_behavior_test.cpp只读复核与设计纠正

已核当前测试真实initialize、setPlan(Curve)、模式回调与两compute调用及CMake同生产源测试目标；未运行测试或改生产文件。

纠正原设计：此前本文误写curve.limit.direct=1。实际setLimit仅将NavLimit外部3映射内部forward=1，2映射reverse=2；不能把内部枚举当消息编码。当前夹具已改为3并断言实际内部direction==1，这属于测试输入纠正，不是算法改动。原失败应保留为夹具失败，不记候选算法失败。

当前覆盖：原始0/微小正负/正常正负里程计赋值与原低通；真实grid callback偏心origin、旋转、边界与格子清空；finite/raw-empty/NaN/finite云回调；真实0→1模式触发后两个控制入口在未静止时保持零速制动，离路径保持，沿原5次连续条件释放并恢复静态路径。测试并未覆盖所有yaw/定位/实际轮角门或完整车辆行驶，不据设计文档列项冒充这些都运行通过。

两compute的空云清缓存验证有效：非空真实setPlan且接管已合法释放，每次调用前将global_obs_points_放入非空哨兵；源码中该缓存只有两compute中的真实transform区会clear，manual/hold/planning_hold早退不会清它，因此不能靠早退产生假通过。它证明实际方法经过云转换清空段，不证明后续完整控制成功；调用返回值未作为成功证据，命令仅有限性核对。有限云恢复目前通过cloudCB验证，不应写成两个compute完整非空障碍恢复都通过。

需补一处小型覆盖缺口：当前NaN-only在raw-empty之后发送，缓存已空；若NaN分支忘记clear但直接return，仍可能通过。应在NaN-only前重新发有限云并断言缓存非空，再检验NaN清空。此建议已通知主代理，修订和实际结果以其最终源码/记录为准。
