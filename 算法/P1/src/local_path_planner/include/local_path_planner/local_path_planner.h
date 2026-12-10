#include "local_path_planner/strategy.h"
#ifndef AUTO_PURE_PURSUIT_PLANNER_H
#define AUTO_PURE_PURSUIT_PLANNER_H

#include <cstdint>
#include <carla_sim_msgs/diagnostic_source.hpp>
#include <builtin_interfaces/msg/time.hpp>

// ================================
// 第一部分：头文件替换
// 将ROS1头文件替换为ROS2头文件
// ================================

// 删除ROS1头文件：#include <ros/ros.h> 等
// 添加ROS2核心头文件
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <geometry_msgs/msg/twist_stamped.hpp>
#include <ld_planning_msgs/msg/trajectory_infos.hpp>
#include <ld_planning_msgs/msg/trajectory_point.hpp>
#include <ld_local_decision_output_msgs/msg/local_decision_frame_msg.hpp>
#include <ld_local_decision_output_msgs/msg/narrow_passage_info_msg.hpp>
#include <rclcpp/rclcpp.hpp>                    // ROS2核心头文件，替换ros/ros.h
#include <rclcpp_lifecycle/lifecycle_node.hpp>  // 生命周期节点支持
#include <ld_control_feedback_msgs/msg/control_feedback.hpp>
#include <ld_decider_msgs/msg/user_task_type.hpp>
#include <ld_planning_msgs/msg/task_type.hpp>
#include <communication_msgs/msg/heart_beat.hpp> 
// ROS2消息头文件，注意添加msg::命名空间
#include <nav_msgs/msg/occupancy_grid.hpp>
#include <nav_msgs/msg/odometry.hpp>  // 修改：添加msg::命名空间
#include <nav_msgs/msg/path.hpp>
#include <std_msgs/msg/bool.hpp>
#include <std_msgs/msg/float64.hpp>
#include <std_msgs/msg/float64_multi_array.hpp>
#include <std_msgs/msg/int16.hpp>
#include <std_msgs/msg/string.hpp>
#include <std_msgs/msg/u_int16.hpp>
#include <std_msgs/msg/u_int8.hpp>  // 修改：添加msg::命名空间
#include <std_msgs/msg/u_int8_multi_array.hpp>
#include "heart_beat_publisher.h"
// ROS2 tf2头文件替换ROS1 tf
#include <tf2/utils.h>       // 修改：添加tf2工具函数
#include <tf2_ros/buffer.h>  // 修改：替换tf::TransformListener
#include <tf2_ros/transform_listener.h>

#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>  // 修改：添加tf2几何转换支持

// 第三方库
#include <Eigen/Core>
#include <algorithm>

// dynamic_reconfigure在ROS2中不直接支持，可能需要使用参数服务器
// #include <dynamic_reconfigure/server.h>  //
// 删除：ROS2不使用dynamic_reconfigure 使用rclcpp的参数系统替代
#include <rcl_interfaces/msg/parameter_descriptor.hpp>

// 自定义头文件
// #include <local_path_planner/AutoPursuitPlannerConfig.h> //
// ROS2使用参数回调，不是dynamic_reconfigure

#include <local_path_planner/utils.h>

// 删除ROS1的导航接口，使用ROS2的导航接口
#include <geo_lib/geo_ulti.h>
#include <local_path_planner/hermite_curve.h>
#include <local_path_planner/object_collision.h>
#include <local_path_planner/rolling_log.h>
#include <local_path_planner/transform_global_plan.h>
#include <local_path_planner/velocity_set.h>

#include <memory>                    // 修改：添加智能指针支持
#include <mutex>                     // 新增：线程安全互斥锁
#include <deque>
#include <nav2_core/controller.hpp>  // 修改：替换nav_planner_core::BaseLocalPlanner
#include <nav2_costmap_2d/costmap_2d_ros.hpp>  // 修改：添加ROS2成本地图
#include <queue>
#include <vector>

// ROS2自定义消息头文件
#include <ld_sensor_msgs/msg/rain_guage.hpp>         // 修改：添加msg::命名空间
#include <location_msgs/msg/location.hpp>            // 修改：添加msg::命名空间
#include <sta_control_msgs/msg/vehicle_control.hpp>  // 修改：添加msg::命名空间
#include <sta_nav_msgs/msg/curve.hpp>
// #include <sta_nav_msgs/msg/nav_limit.hpp>
#include <sta_nav_msgs/msg/route_path.hpp>          // 修改：添加msg::命名空间
#include <vcu_msgs/msg/chassis_info.hpp>            // 修改：添加msg::命名空间
#include <visualization_msgs/msg/marker_array.hpp>  // 修改：添加msg::命名空间

#include "sta_common_msgs/msg/nav_limit.hpp"

// PCL相关
#include <pcl/point_cloud.h>
#include <pcl/point_types.h>
#include <pcl_conversions/pcl_conversions.h>  // 修改：pcl_conversions在ROS2中仍然可用

#include <sensor_msgs/msg/point_cloud2.hpp>  // 修改：添加msg::命名空间

// OpenCV
#include <opencv2/opencv.hpp>

// ROS2服务
#include <sta_nav_srvs/srv/get_free_path.hpp>  // 修改：添加srv::命名空间

// ========== move_base 接口消息 ==========
#include "ld_decider_msgs/msg/decider_output.hpp"
#include "ld_decider_msgs/msg/planning_input.hpp"
#include "ld_decider_msgs/msg/planning_result.hpp"
#include "rclcpp/clock.hpp"
#include "rclcpp/rclcpp.hpp"                        // ROS2核心功能
#include "tf2/utils.h"                              // 用于tf2数学计算
#include "tf2_geometry_msgs/tf2_geometry_msgs.hpp"  // 用于tf2转换
#include "visualization_msgs/msg/marker_array.hpp"  // 可视化消息

#define SPEED_FILTER_SIZE 2
#define CTE_FILTER_SIZE 6

namespace local_path_planner {

// ================================
// 第二部分：类声明修改
// 从ROS1的BaseLocalPlanner改为ROS2的Controller接口
// ================================

class LocalPathPlanner
    : public nav2_core::Controller {  // 修改：继承nav2_core::Controller
 public:
  // 修改：使用using别名简化指针类型
  using Odometry = nav_msgs::msg::Odometry;
  using Pose = geometry_msgs::msg::Pose;
  using PoseStamped = geometry_msgs::msg::PoseStamped;
  using Point = geometry_msgs::msg::Point;
  using VehicleControl = sta_control_msgs::msg::VehicleControl;
  using RoutePath = sta_nav_msgs::msg::RoutePath;
  using Curve = sta_nav_msgs::msg::Curve;
  using NavLimit =
      sta_common_msgs::msg::NavLimit;  // 注意：需要检查正确的命名空间

  // 修改：构造函数改为接受父节点和参数
  LocalPathPlanner()
      : logger_(rclcpp::get_logger("local_path_planner")),
        clock_(std::make_shared<rclcpp::Clock>(RCL_SYSTEM_TIME)) {}
  explicit LocalPathPlanner(const rclcpp::NodeOptions& options)
      : logger_(rclcpp::get_logger("local_path_planner")),
        clock_(std::make_shared<rclcpp::Clock>(RCL_SYSTEM_TIME)) {
    (void)options;
  }
  virtual ~LocalPathPlanner() = default;

  // ================================
  // 第三部分：ROS2 Controller接口实现
  // 必须实现的虚函数
  // ================================

  /**
   * @brief Configure the controller
   */
  void configure(
      const rclcpp_lifecycle::LifecycleNode::WeakPtr& parent, std::string name,
      std::shared_ptr<tf2_ros::Buffer> tf,  // 正确：无const&
      std::shared_ptr<nav2_costmap_2d::Costmap2DROS> costmap_ros) override;
  void setSpeedLimit(const double& speed_limit,
                     const bool& percentage) override;

  /**
   * @brief Cleanup the controller
   */
  void cleanup() override;

  /**
   * @brief Activate the controller
   */
  void activate() override;

  /**
   * @brief Deactivate the controller
   */
  void deactivate() override;

  /**
   * @brief Compute velocity commands - ROS2接口
   * @return geometry_msgs::msg::TwistStamped Velocity command to execute
   */
  geometry_msgs::msg::TwistStamped computeVelocityCommands(
      const geometry_msgs::msg::PoseStamped& pose,
      const geometry_msgs::msg::Twist& velocity,
      nav2_core::GoalChecker* goal_checker) override;

  /**
   * @brief Set the plan that the controller is following
   * @param path The plan to pass to the controller
   */
  void setPlan(const nav_msgs::msg::Path& path)
      override;  // 修改：使用nav_msgs::msg::Path

  // ================================
  // 第四部分：兼容原有接口
  // 保持与ROS1代码的兼容性
  // ================================

  /**
   * @brief  Given the current position, orientation, and velocity of the robot,
   * compute velocity commands to send to the base
   * @param control_cmd Will be filled with the velocity command to be passed to
   * the robot base
   * @param vehicle_pose Current vehicle pose
   * @return True if a valid velocity command was found, false otherwise
   */
  bool computeVelocityCommands(VehicleControl& control_cmd,
                               Pose vehicle_pose);  // 修改：使用类型别名

  bool computeVelocityCommands(VehicleControl& control_cmd, Pose vehicle_pose,
                               Pose target_pose, double target_speed,
                               bool is_stop);

  // 手动切自动后的安全接管门控。返回 true 表示本周期必须保持停车。
  bool holdForAutoTakeover(VehicleControl& control_cmd,
                           const char* control_entry);

  // 规划保持与外部 AEB/risk 信号分离，避免规划失败伪装成传感器风险。
  enum class PlanningHoldReason {
    NONE = 0,
    OBSTACLE_BLOCKED,
    PATH_TOO_SHORT,
    INVALID_PATH
  };
  static constexpr int kAvoidanceClear = 0;
  static constexpr int kAvoidanceBlocked = 1;
  static constexpr int kAvoidanceDelay = 2;
  static constexpr int kAvoidancePathTooShort = 3;

  void updateVehiclePoseState(const Pose& vehicle_pose);
  void resetAvoidanceState(bool restore_static_plan, const char* reason);

  /**
   * @brief  Check if the goal pose has been achieved by the local planner
   * @return True if achieved, false otherwise
   */
  bool isGoalReached();

  double decelerateWithSignal(const double& last_speed, const double& end_speed,
                              const double& deceleration);

  // 修改：使用geometry_msgs::msg::PoseStamped替换tf::Stamped<tf::Pose>
  bool getRobotPose(geometry_msgs::msg::PoseStamped& global_pose);

  /**
   * @brief  Set the plan that the local planner is following
   * @param orig_global_plan The plan to pass to the local planner
   * @return True if the plan was updated successfully, false otherwise
   */
  bool setPlan(const Curve& orig_global_plan);

  bool setPlan(const RoutePath& orig_global_plan, const int& ind);

  bool setLimit(const Curve& orig_global_plan);

  bool setGlobalLimit(const NavLimit& limit);

  // 修改：初始化函数接口更新
  void initialize(std::string name,
                  std::shared_ptr<tf2_ros::Buffer> tf);  // 修改：使用shared_ptr

  void initialize(std::string name, std::shared_ptr<tf2_ros::Buffer> tf,
                  std::shared_ptr<nav2_costmap_2d::Costmap2DROS>
                      costmap_ros);  // 修改：使用shared_ptr

  // 新增：接受外部传入 Node 指针的 initialize 重载（独立节点模式）
  void initialize(const std::string& name, rclcpp::Node::SharedPtr node,
                  std::shared_ptr<tf2_ros::Buffer> tf);

  bool getPointCost(double x, double y, unsigned int& cost);
  bool getPointDis(double x, double y, unsigned int& cost);

  // 修改：消息类型添加msg::命名空间
  void getTurnLight(std_msgs::msg::Int16& turn_light);
  void getTurnLightAvoid(const std::vector<double>& local_offset);
  void checkAvoid(const std::vector<double>& local_offset);
  int getError();
  int getRunState();

  void getBypassPlanStatusAndPath(bool& is_planning_success,
                                  Curve& local_bypass_path);
  void getAvoidancePoint(bool& has_avoid_point, Point& avoid_point);

  bool pathDecider();
  int pathDeciderAndPlanning(bool& is_bypass_status, bool& is_narrow_channel,
                             double& plan_speed, const Pose& vehicle_pose);

  void getLocalPath(std::vector<PoseStamped>& local_plan_path);
  void getObstacleInfo(int& vehicle_point_index, int& obstacle_index,
                       double& obstacle_distance);
  void speedPlanning(const Pose& target_pose, double& target_speed,
                     bool& is_stop);

  // mode: 1 out     2 back
  bool creatbeziercurve(int mode, Pose endpose, int pointsize,
                        std::vector<PoseStamped>& path);

  rclcpp::Logger get_logger() const { return logger_; }  // 获取日志记录器
  rclcpp::Time now() const { return clock_->now(); }
  communication_msgs::NodeStatus getHeartbeatStatus() const;
 private:
  std::shared_ptr<et7_diagnostics::Source> module_diagnostics_;
  // ================================
  // 第五部分：私有函数声明
  // 修改消息类型和回调函数签名
  // ================================

  // 添加成员变量声明
  rclcpp::Logger logger_;  // 添加日志记录器成员
  std::shared_ptr<rclcpp::Clock> clock_;
  rclcpp::Node::SharedPtr node_;  // 修改：改为rclcpp::Node用于独立节点模式
  rclcpp_lifecycle::LifecycleNode::WeakPtr parent_;
  std::shared_ptr<tf2_ros::Buffer> tf_;
  void trajectoryToMarkers(const std::vector<std::vector<PoseStamped>>& paths,
                           const std::string& frame_id,
                           visualization_msgs::msg::MarkerArray& markerArray);

  void smoothPath(std::vector<PoseStamped>& path, double weight_data,
                  double weight_smooth, double tolerance);

  // 修改：ROS2使用参数回调，不是dynamic_reconfigure
  // void reconfigureCB(AutoPursuitPlannerConfig &config, uint32_t level);
  void parametersCallback(
      const std::vector<rclcpp::Parameter>& parameters);  // 新增：参数回调

  int searchObstacleInPath(Pose vehicle_pose);
  unsigned int searchObstacleInGlobalPath();
  unsigned int searchObstacleInGlobalPath(double left_width, double right_width,
                                          double chassis_length);
  double getCollisionWidth(const double& robot_speed, const double& ratio);
  bool searchObstacleInRotatePath(const double& sign);

  // ================================
  // 第六部分：回调函数声明
  // 修改为ROS2的SharedPtr回调
  // ================================

  // 修改：使用SharedPtr替换ConstPtr
  void chassisCallback(const vcu_msgs::msg::ChassisInfo::SharedPtr msg);
  void contourCallback(const std_msgs::msg::Float64MultiArray::SharedPtr msg);
  void stopDistanceCallback(const std_msgs::msg::Float64::SharedPtr msg);
  void cteStopCallback(const std_msgs::msg::Float64::SharedPtr msg);
  void odomCallback(const Odometry::SharedPtr msg);
  void locateTypeCallback(const std_msgs::msg::UInt8::SharedPtr msg);
  void lidarPoseCallback(const location_msgs::msg::Location::SharedPtr msg);
  void gridmapCallback(const nav_msgs::msg::OccupancyGrid::SharedPtr msg);
  void eStopCallback(const std_msgs::msg::UInt16::SharedPtr msg);
  void riskCallback(const std_msgs::msg::UInt8::SharedPtr msg);
  void riskAllCallback(const std_msgs::msg::UInt8::SharedPtr msg);
  void rainGradeCallback(const ld_sensor_msgs::msg::RainGuage::SharedPtr msg);
  void cloudCB(const sensor_msgs::msg::PointCloud2::SharedPtr msg);
  void changeobsCB(const geometry_msgs::msg::PointStamped::SharedPtr msg);
  void tele_typeCB(const std_msgs::msg::UInt8MultiArray::SharedPtr goal);

  // 新增：控制反馈回调函数
  void controlFeedbackCallback(
      const ld_control_feedback_msgs::msg::ControlFeedback::SharedPtr msg);

  // ========== move_base 接口回调函数 ==========
  // PlanningInput 话题回调
  void onPlanningInput(
      const ld_decider_msgs::msg::PlanningInput::SharedPtr msg);

  // DeciderOutput 话题回调
  void onDeciderOutput(
      const ld_decider_msgs::msg::DeciderOutput::SharedPtr msg);

  enum class NarrowReferenceState {
    NORMAL = 0,
    ENTERING,
    ACTIVE,
    EXITING,
    HOLD_STOP
  };

  struct NarrowFusionRange {
    size_t begin{0};
    size_t center_end{0};
    size_t end{0};
  };

  void narrowPassageCallback(
      const ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg::SharedPtr msg);
  enum class DynamicDecisionGateState {
    DISABLED = 0,
    NORMAL,
    HOLD_NO_DECISION,
    HOLD_STOP,
    HOLD_FOLLOW,
    ALLOW_ORIGINAL_PLANNING
  };
  struct DynamicTrajectoryRecord {
    uint64_t stamp_ns{0};
    uint64_t path_revision{0};
    rclcpp::Time publish_time{0, 0, RCL_ROS_TIME};
  };
  struct DynamicDecisionSnapshot {
    bool valid{false};
    int32_t action{0};
    uint64_t sequence{0};
    uint64_t source_stamp_ns{0};
    uint64_t path_revision{0};
    double target_speed{0.0};
    bool need_stop{false};
    bool allow_avoidance{false};
    std::string target_id;
    std::string reason;
    rclcpp::Time receive_time{0, 0, RCL_ROS_TIME};
  };
  void updateDynamicDecisionCache(
      const ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg& msg);
  void dynamicDecisionCallback(
      const ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg::SharedPtr msg);
  DynamicDecisionSnapshot getDynamicDecisionSnapshot(const rclcpp::Time& now);
  void resetDynamicDecisionState(const char* reason);
  void setDynamicDecisionGateState(DynamicDecisionGateState state,
                                   const char* reason);
  static const char* dynamicDecisionGateStateName(
      DynamicDecisionGateState state);
  int runPlanningWithoutPathMutation(bool& is_bypass_status,
                                     bool& is_narrow_channel,
                                     double& plan_speed,
                                     const Pose& vehicle_pose,
                                     bool& path_mutation_attempted);
  void publishDynamicDecisionTrajectory();
  void publishDynamicDecisionStatus();
  void computeDynamicDecisionTrajWindow(size_t& start_index,
                                        size_t& point_count) const;
  bool updateNarrowPassageReference(const rclcpp::Time& now,
                                    const Pose& vehicle_pose);
  bool buildFusedNarrowPlan(
      const ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg& narrow,
      std::vector<PoseStamped>* fused, NarrowFusionRange* range) const;
  bool restoreRouteReferenceSmoothly();
  void recomputePathOrientation(std::vector<PoseStamped>* path,
                                const NarrowFusionRange& range) const;
  void recomputeNarrowCurvature(const NarrowFusionRange& range);
  void applyNarrowSpeedLimit(
      const ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg& narrow,
      const NarrowFusionRange& range);
  void resetNarrowReferenceState();
  void setNarrowReferenceState(NarrowReferenceState state,
                               const char* reason);
  static const char* narrowReferenceStateName(NarrowReferenceState state);
  void publishNarrowCenterline(
      const ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg& narrow);
  void publishNarrowEntryMarker(
      const ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg& narrow,
      const std::string& frame_id);
  void publishNarrowReferencePaths();
  void publishNarrowExitTransition(const NarrowFusionRange& range);

  // 发布 TrajectoryInfos 给 trajectory_controller
  void publishTrajectoryInfos();

  // 新增：发布全零速度的轨迹（停车或失败时使用）
  void publishZeroVelocityTrajectory();
  // 通过 PlanningResult 的 CONTROL_STAGE 上报本次控制计算结果。
  void publishControlResult(bool compute_success);

  // ===== 终点延长线（8m）过冲检测 + 轨迹窗口选择 =====
  // 在含延长段的 global_plan_ 上，查找离 veh 最近的点索引。
  // 仅用于过冲判定，绝不写 point_index_nearest（不干扰正常规划）。
  unsigned int findNearestIndexFull(const geometry_msgs::msg::Pose& veh) const;

  // 判断车辆当前最近全局路径点是否落在 8m 延长线上（即已越过原始终点）。
  bool isVehicleOnExtension(const geometry_msgs::msg::Pose& veh) const;

  // 计算本次发布轨迹的起点索引与点数：
  //   正常支：起点 = point_index_nearest，前进/倒车发布长度统一使用 cfg_obs_dist；
  //   过冲支：起点 = 距终点最近全局路径点，长度 = 固定 8m。
  void computeTrajWindow(const geometry_msgs::msg::Pose& veh,
                         size_t& start_index, size_t& point_count) const;

  // 按 [start_index, start_index+point_count) 填充轨迹点；
  // zero_velocity=true 时所有点速度置 0。
  void fillTrajectoryPoints(ld_planning_msgs::msg::TrajectoryInfos& traj_msg,
                            size_t start_index, size_t point_count,
                            bool zero_velocity,
                            bool honor_decider_stop = true);

  bool checkyaw(const double& yawrobot, const double& yawgoal);
  void checkLocation();
  double normalize2pi(const double& angle);
  void updateClosestWaypoint(const std::vector<PoseStamped>& current_path,
                             const Pose& pose, unsigned int& waypoint_min,
                             double& distance_min);

  double calcCurvature(const Point& target, const Pose& robot_pose);
  Point calcRelativeCoordinate(const Point& point_msg,
                               const Pose& current_pose);
  void generatePredictedTrajectory();
  void recordLog();
  void resetLog();
  void updateRiskLevel();

  // ================================
  // 第七部分：成员变量声明
  // 更新类型和指针类型
  // ================================

  int away_from_path_cnt;
  double version_ = 0.0;

  struct {
    float x;
    float y;
    float yaw;
  } robot_pose;

  struct {
    double version;
    unsigned int loop_id;
    double ego_x;
    double ego_y;
    double ego_yaw;
    double ego_steer;
    double ego_v;
    double ego_w;
    double goal_x;
    double goal_y;
    double goal_yaw;
    unsigned int near_index;
    double near_x;
    double near_y;
    unsigned int follow_index;
    double follow_x;
    double follow_y;
    double follow_y_relative;
    double follow_dis;
    double ref_yaw;
    int obstacle_index;
    double obstacle_x;
    double obstacle_y;
    double obstacle_dis;
    double stop_distance;
    double cte;
    double curvature;
    double cmd_vel;
    double cmd_angular;
    double cmd_throttle;
    double cmd_steer;
    int turn_light;
    int error_no;
    int risk_level;
    double left_width;
    double right_width;
    int avoid;
    int hold_brake;
  } control_log;

  // ================================
  // 第八部分：ROS2发布器和订阅器
  // 使用rclcpp::Publisher/Subscription模板
  // ================================

  // 修改：发布器改为SharedPtr类型
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr pub_localTrajectory_;
  // rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr
  // pub_footPrintRviz_;
  // rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pub_obstacle_;
  // rclcpp::Publisher<std_msgs::msg::UInt8>::SharedPtr pub_turn_light_;
  // rclcpp::Publisher<geometry_msgs::msg::PolygonStamped>::SharedPtr
  // pub_footprint_; rclcpp::Publisher<std_msgs::msg::String>::SharedPtr
  // pub_control_state_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr global_plan_pub_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr
      narrow_safe_centerline_pub_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr
      narrow_entry_marker_pub_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr
      narrow_fused_static_plan_pub_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr narrow_route_plan_pub_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr
      narrow_exit_transition_pub_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr best_path_tmp_pub1_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr best_path_tmp_pub2_;
  rclcpp::Publisher<std_msgs::msg::Bool>::SharedPtr nav_allow_;

  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr pub_control_state_;
  rclcpp::Publisher<geometry_msgs::msg::Point>::SharedPtr pub_obstacle_;
  rclcpp::Publisher<std_msgs::msg::Int16>::SharedPtr pub_turn_light_;
  rclcpp::Publisher<geometry_msgs::msg::PolygonStamped>::SharedPtr
      pub_footprint_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr
      pub_footPrintRviz_;

  // 新增：轨迹信息发布器（用于发送给控制节点）
  rclcpp::Publisher<ld_planning_msgs::msg::TrajectoryInfos>::SharedPtr
      trajectory_infos_pub_;
  rclcpp::Publisher<ld_planning_msgs::msg::TrajectoryInfos>::SharedPtr
      dynamic_decision_trajectory_pub_;
  rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr
      dynamic_decision_trajectory_viz_pub_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr
      dynamic_decision_status_viz_pub_;
  rclcpp::TimerBase::SharedPtr dynamic_decision_trajectory_timer_;

  // Strategy成员
  std::unique_ptr<Strategy> strategy_hd_;

  // 修改：订阅器改为SharedPtr类型
  rclcpp::Subscription<Odometry>::SharedPtr odom_sub_;
  rclcpp::Subscription<std_msgs::msg::UInt8>::SharedPtr locate_type_sub_;
  rclcpp::Subscription<nav_msgs::msg::OccupancyGrid>::SharedPtr gridmap_sub_;
  rclcpp::Subscription<std_msgs::msg::UInt8>::SharedPtr risk_sub_;
  rclcpp::Subscription<std_msgs::msg::UInt8>::SharedPtr risk_all_sub_;
  rclcpp::Subscription<ld_sensor_msgs::msg::RainGuage>::SharedPtr
      rain_grade_sub_;
  rclcpp::Subscription<std_msgs::msg::Float64MultiArray>::SharedPtr
      contour_sub_;
  rclcpp::Subscription<std_msgs::msg::Float64>::SharedPtr stop_distance_sub_;
  rclcpp::Subscription<std_msgs::msg::Float64>::SharedPtr cte_stop_sub_;
  rclcpp::Subscription<vcu_msgs::msg::ChassisInfo>::SharedPtr chassis_info_sub_;
  rclcpp::Subscription<std_msgs::msg::UInt16>::SharedPtr e_stop_sub_;
  rclcpp::Subscription<location_msgs::msg::Location>::SharedPtr lidar_pose_sub_;
  rclcpp::Subscription<sensor_msgs::msg::PointCloud2>::SharedPtr
      pointcloud_sub_;
  rclcpp::Subscription<geometry_msgs::msg::PointStamped>::SharedPtr
      up_control_sub_;
  rclcpp::Subscription<std_msgs::msg::UInt8MultiArray>::SharedPtr
      tele_type_sub_;

  // 新增：控制反馈订阅器（接收控制节点的反馈）
  rclcpp::Subscription<ld_control_feedback_msgs::msg::ControlFeedback>::SharedPtr
      control_feedback_sub_;

  // ========== move_base 接口通信成员 ==========
  // 订阅 move_base 发来的 PlanningInput
  rclcpp::Subscription<ld_decider_msgs::msg::PlanningInput>::SharedPtr
      planning_input_sub_;

  // 订阅 move_base 发来的 DeciderOutput
  rclcpp::Subscription<ld_decider_msgs::msg::DeciderOutput>::SharedPtr
      decider_output_sub_;

  rclcpp::Subscription<
      ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>::SharedPtr
      narrow_passage_sub_;
  rclcpp::Subscription<
      ld_local_decision_output_msgs::msg::LocalDecisionFrameMsg>::SharedPtr
      dynamic_decision_sub_;

  // Keep local-decision messages independent from the heavy planning/grid-map
  // callbacks.  Without an explicit callback group all entities belong to the
  // node's default MutuallyExclusive group, so a long planning callback can
  // make a healthy 10 Hz decision stream look stale.
  rclcpp::CallbackGroup::SharedPtr local_decision_callback_group_;

  // 发布 PlanningResult 给 move_base
  rclcpp::Publisher<ld_decider_msgs::msg::PlanningResult>::SharedPtr
      planning_result_pub_;
  ld_decider_msgs::msg::PlanningResult last_planning_result_;
  bool has_last_planning_result_{false};

  // 线程安全互斥锁（PlanningInput 和 DeciderOutput 回调可能并发）
  std::mutex movebase_interface_mutex_;

  // 保护 cv_map_ / cv_canvas_ / cv_check_map_ 的并发访问
  // 加锁顺序：movebase_interface_mutex_ → reached_flags_mutex_ → cv_mat_mutex_（避免死锁）
  std::mutex cv_mat_mutex_;

  // DeciderOutput 参数缓存（供 publishTrajectoryInfos 使用）
  double decider_target_speed_{0.0};
  bool decider_is_stop_{false};
  geometry_msgs::msg::Pose decider_target_pose_;

  // 修改：服务客户端改为SharedPtr类型
  rclcpp::Client<sta_nav_srvs::srv::GetFreePath>::SharedPtr route_path_client_;
  rclcpp::Client<sta_nav_srvs::srv::GetFreePath>::SharedPtr free_path_client_;

  std_msgs::msg::String control_state;

  // ================================
  // 第九部分：导航相关成员变量
  // 更新为ROS2类型
  // ================================

  // 修改：使用shared_ptr管理资源
  std::shared_ptr<nav2_costmap_2d::Costmap2DROS> costmap_ros_;
  nav_msgs::msg::OccupancyGrid gridmap_;

  // 修改：tf2相关
  std::shared_ptr<tf2_ros::Buffer> tf_buffer_;
  std::shared_ptr<tf2_ros::TransformListener> tf_listener_;

  // 节点相关
  std::shared_ptr<rclcpp_lifecycle::LifecycleNode> node_base_;
  std::string name_;

  // 状态标志
  bool goal_reached_;        // 聚合到达：仅在控制反馈 ARRIVE_DEST 时置 true，用于向 move_base 上报
  bool planning_reached_;    // 规划自身判定到达（车辆停稳）：减速停车，继续发零速 Topic，不上报 move_base
  bool control_reached_;     // 控制反馈到达：立即停止发布 Topic，等待 setPlan 新任务
  std::mutex reached_flags_mutex_;  // 保护 goal_reached_ / planning_reached_ / control_reached_
                                    // 加锁顺序：movebase_interface_mutex_ → reached_flags_mutex_ → cv_mat_mutex_
  bool e_stop_;
  bool e_stop_first_;
  bool hold_brake_;
  unsigned int risk_;
  unsigned int risk_first_;
  unsigned int risk_second_;
  unsigned int rain_grade_;
  unsigned int hold_brake_count_;
  unsigned int locate_type_;
  unsigned int lidar_locate_state_;
  unsigned int locate_state_;

  // 路径相关
  std::vector<PoseStamped> global_plan_;
  std::vector<PoseStamped> vertical_line;
  std::vector<PoseStamped> global_plan_left_neighbor;
  std::vector<PoseStamped> global_plan_right_neighbor;
  std::vector<PoseStamped> global_plan_real;
  std::vector<bool> global_plan_obstacle;
  std::vector<PoseStamped> static_global_plan_;
  std::vector<PoseStamped> route_global_plan_;
  std::vector<double> route_global_plan_s_;
  std::vector<double> global_plan_offset_dis_;

  // Cache only the fields used by narrow-passage planning. The complete
  // LocalDecisionFrameMsg contains a large obstacle grid, and copying the
  // whole frame can delay callbacks enough to cause a false timeout.
  ld_local_decision_output_msgs::msg::NarrowPassageInfoMsg latest_narrow_info_;
  std::string latest_narrow_frame_id_;
  rclcpp::Time latest_narrow_stamp_{0, 0, RCL_ROS_TIME};
  bool has_narrow_frame_{false};
  bool narrow_reference_active_{false};
  NarrowReferenceState narrow_reference_state_{NarrowReferenceState::NORMAL};
  int narrow_activation_count_{0};
  int narrow_exit_count_{0};
  double narrow_active_end_s_{0.0};
  bool narrow_active_range_valid_{false};
  size_t narrow_active_begin_index_{0};
  size_t narrow_active_end_index_{0};
  // Immutable velocity baselines captured before the first narrow speed cap.
  // Each subsequent frame is limited from these values, not from the previous
  // frame's already-limited values, so a raised limit can take effect.
  std::vector<double> narrow_base_prev_vels_;
  std::vector<double> narrow_base_raw_vels_;
  std::vector<double> narrow_base_new_vels_;
  bool narrow_speed_baseline_valid_{false};
  std::mutex narrow_mutex_;

  std::mutex dynamic_decision_mutex_;
  DynamicDecisionSnapshot latest_dynamic_decision_;
  std::deque<DynamicTrajectoryRecord> recent_dynamic_trajectories_;
  DynamicDecisionGateState dynamic_decision_gate_state_{
      DynamicDecisionGateState::DISABLED};
  bool dynamic_decision_adapter_enabled_{true};
  std::string dynamic_decision_trajectory_topic_{
      "/local_planner/dynamic_decision_trajectory"};
  std::string dynamic_decision_topic_{
      "/local_decision/local_decision_frame"};
  double dynamic_decision_preview_margin_{2.0};
  double dynamic_decision_history_distance_{2.0};
  double dynamic_decision_publish_rate_{20.0};
  double dynamic_decision_message_timeout_{0.5};
  size_t dynamic_decision_stamp_cache_size_{32};
  bool dynamic_decision_stop_without_decision_{true};
  bool dynamic_decision_stop_on_timeout_{true};
  bool dynamic_decision_follow_speed_required_{true};
  bool dynamic_allow_new_avoidance_path_{true};
  uint64_t dynamic_path_revision_{0};
  uint64_t dynamic_last_path_hash_{0};
  uint64_t dynamic_last_accepted_sequence_{0};

  bool narrow_adapter_enabled_{true};
  std::string narrow_topic_{"/local_decision/local_decision_frame"};
  double narrow_message_timeout_{0.5};
  double narrow_entry_blend_distance_{0.0};
  double narrow_exit_hold_distance_{0.0};
  double narrow_exit_blend_distance_{4.0};
  double narrow_min_exit_blend_distance_{1.0};
  double narrow_max_vehicle_to_fused_path_distance_{0.8};
  double narrow_max_exit_curvature_{0.5};
  double narrow_max_projection_distance_{5.0};
  double narrow_max_heading_error_{0.52};
  double narrow_max_lateral_offset_{5.0};
  double narrow_max_cycle_path_jump_{0.20};
  int narrow_activation_confirm_frames_{2};
  int narrow_exit_confirm_frames_{5};
  bool narrow_use_recommended_speed_{true};
  bool narrow_use_safe_speed_limit_{true};
  bool narrow_stop_on_invalid_passage_{true};
  bool narrow_stop_on_timeout_inside_{true};
  bool narrow_allow_reverse_{false};
  bool narrow_visualization_enabled_{true};

  Curve route_velocity_plan_;

  int obstacle_index_;
  double obstacle_distance_;
  VelocitySet global_velocity;
  std::vector<PoseStamped> global_lane_change_plan;
  std::vector<PoseStamped> globalPathSection;
  std::vector<PoseStamped> lane_change_plan;
  std::vector<PoseStamped> local_trajectory;
  std::vector<PoseStamped> transformed_global_plan_;

  int current_lane_index;
  unsigned int close_index;
  unsigned int endIndex;
  unsigned int smoothing_end_index;
  double left_lane_width;
  double right_lane_width;
  double distance_to_lane_threshold;
  double blind_distance;

  // 规划参数
  local_path_planner::PlanningParams plan_params;
  ObjectCollision check_collision;

  unsigned int point_index_nearest, point_index_follow;
  double near_point_distance_;

  // ================================
  // 终点延长线（8m）标记 + 过冲检测
  // setPlan 对全局路径段延长 8m；延长段对应索引区间
  // [extended_begin_index_, global_plan_.size())。
  // 仅用于"车辆是否过冲到延长线"的旁路判定与轨迹发布分支，
  // 不影响 point_index_nearest 等正常规划逻辑。
  // ================================
  unsigned int extended_begin_index_{0};   // 延长段起始索引（= 延长前的 global_plan_ 尺寸）
  bool         has_extended_segment_{false};  // 当前 global_plan_ 是否包含 8m 延长段
  static constexpr double kExtendDistance = 8.0;  // 延长距离（米），与 setPlan 中延长长度统一
  double path_yaw_, goal_yaw_, path_end_yaw_;
  bool is_first_fixed_, is_end_fixed_;
  bool do_first_fixed_, do_end_fixed_;
  bool xy_tolerance_latch_;
  bool is_start_rotate_direc_no_set_, is_goal_rotate_direc_no_set_;
  double path_resolution_;
  int error_code_;
  // 控制层错误码快照：onDeciderOutput 在 computeVelocityCommands 返回后锁存。
  // 规划层（onPlanningInput / PlanningResult）只读此快照，不写 error_code_。
  // 所有对 move_base 的错误码上报均通过 getError() 返回此快照。
  int ctrl_error_code_snapshot_{0};
  bool ctrl_compute_success_snapshot_{false};
  bool ctrl_compute_result_valid_{false};
  builtin_interfaces::msg::Time ctrl_compute_stamp_;
  uint64_t ctrl_compute_sequence_{0};

  // ================================
  // 第十部分：车辆和控制相关变量
  // ================================

  Odometry recevied_odom_;
  bool first_control_;
  int plan_type_;
  int control_type_;
  int direct_;
  int chassistype_;
  int obstype_;
  double maxthrottle_, minthrottle_, maxbrake_, minbrake_, maxsteer_, minsteer_;
  int maxgear_, mingear_;
  double maxspeed_, minspeed_, maxtheta_, mintheta_;
  double robot_real_speed_;
  double robot_raw_speed_;
  double robot_steer_angle_;
  int avoid_turn_light_;
  int saturated_count_;
  int sliding_back_count_;

  double speed_filter_arry[SPEED_FILTER_SIZE] = {0};
  unsigned int speed_filter_arry_index;
  Pose current_pose_, goal_pose_, last_robot_pose_;

  double rotatevel_;
  double theta_tolerance_, xy_tolerance_;

  std::vector<std::vector<double>> slow_by_dis_table;
  bool slow_by_dis_table_available;
  double slowdis_;
  double followdis_;

  double obstime_, replantime_, obscost_;
  rclcpp::Time last_valid_control_, delay_time_start_, gridmap_time_,
      avoid_delay_start_;  // 修改：使用rclcpp::Time
  double startdelay_, enddelay_, avoid_delay_;

  std::string pathfile_;
  Point global_goal_, local_goal_;
  Point obstacle_info;
  unsigned int global_path_size_;

  unsigned char keep_reverse_cnt;
  bool is_start_from_charge;
  bool is_with_trailer;
  bool is_with_trailer_static;

  double last_speed_set;
  double last_steer_set;

  double cte_filter_arry[CTE_FILTER_SIZE] = {0};
  unsigned int cte_filter_arry_index;

  // ================================
  // 第十一部分：配置参数
  // ================================

  // ========== 调试使能参数 ==========
  // 调试使能1：move_base 接口相关
  //   1 = 屏蔽与move_base相关的订阅/发布，用内部仿真数据替代
  //   0 = 启用与move_base相关的真实接口
  int debug_enable_1_;

  // 调试使能2：非move_base接口（odom/gridmap/pose/chassis/cloud等）
  //   1 = 屏蔽外部传感器接口，用内部仿真数据替代
  //   0 = 启用外部传感器真实接口
  int debug_enable_2_;

  // 仿真内部状态
  double sim_robot_x_;            // 仿真机器人X坐标（全局坐标系）
  double sim_robot_y_;            // 仿真机器人Y坐标（全局坐标系）
  double sim_robot_yaw_;          // 仿真机器人航向（弧度）
  double sim_elapsed_time_;       // 仿真累积时间（秒）
  rclcpp::TimerBase::SharedPtr sim_timer_1_;  // 调试使能1：move_base接口仿真定时器
  rclcpp::TimerBase::SharedPtr sim_timer_2_;  // 调试使能2：传感器接口仿真定时器

  // 仿真全局路径（20m直线）
  void buildSimGlobalPath();

  // 仿真定时器回调
  void simMovebaseTimer();    // 调试使能1：周期性模拟planning_input + decider_output
  void simSensorTimer();      // 调试使能2：周期性模拟odom/gridmap/pose/chassis/cloud

  double vehicle_length_;
  bool cfg_debug_enable;
  bool cfg_change_lane_enable;
  bool is_avoid_, is_avoid_wait_;
  unsigned int obstacle_static_global_type_;
  bool planning_hold_required_{false};
  PlanningHoldReason planning_hold_reason_{PlanningHoldReason::NONE};

  std::string cfg_odom_topic;
  std::string cfg_gridmap_topic;
  unsigned int loop_id_;
  std::unique_ptr<RollingLog> log_data;

  double cfg_obs_dist;
  double cfg_obs_dist_back;
  double cfg_hermite_ratio;
  double cfg_vector_length;
  double cfg_followdis_fast;
  double cfg_followdis_slow;
  double cfg_forward_followdis_max;
  double cfg_forward_followdis_min;
  double cfg_forward_followdis_ratio;
  double cfg_backward_followdis_min;
  double cfg_backward_followdis_ratio;
  double cfg_collision_width_ratio;
  double cfg_turn_light_distance;
  double cfg_turn_light_angle;
  double cfg_locate_dead_reckoning_speed_;
  double cfg_locate_dead_reckoning_deceleration_;
  double cfg_slow_cte_min;
  double cfg_slow_cte_max;
  double cfg_cte_stop;
  double set_cte_stop;
  double cfg_line_slow_cte_min;
  double cfg_line_slow_cte_max;
  double cfg_line_cte_stop;
  double cfg_agular_ratio_rotate;
  double cfg_rotate_ratio;
  double cfg_agular_ratio_drive;
  double cfg_yaw_tolerance_rotate;
  double cfg_no_spin_yaw_tolerance;
  double cfg_location_x_tolerance;
  double cfg_location_y_tolerance;
  double cfg_location_yaw_tolerance;
  double cfg_max_linear;
  double cfg_hold_brake_time;
  double cfg_max_linear_avoid;
  double cfg_avoid_off_distance;
  double cfg_max_linear_back;
  double cfg_max_acc;
  double cfg_max_deacc;
  double cfg_steer_rate;
  double cfg_steer_rate_line;
  double cfg_steer_deadzone;
  double cfg_boot_min_linear;
  double cfg_boot_distance;
  double cfg_end_min_linear;
  double cfg_end_distance;
  double cfg_boot_acc;
  double cfg_max_angular;
  double cfg_max_steering;
  double cfg_max_steering_line;
  double cfg_max_steering_with_trailer;
  double cfg_steering_angle_offset;
  double cfg_deceleration_range;
  double cfg_stop_distance_obstacle;
  bool cfg_ignore_stop_distance_topic_override{false};
  double cfg_buffer_distance;
  double cfg_decelerate_vel_min;
  double cfg_lateral_acceleration;
  double cfg_deceleration_decelerate;
  double cfg_deceleration_ratio;
  double cfg_restart_delay;
  double cfg_steer_delay;
  int cfg_keep_reversing_cnt;
  double cfg_location_shift_back;
  double cfg_location_shift_forward;
  double cfg_goal_location_shift;
  double cfg_avoid_distance_max;
  int cfg_max_log_files;
  double cfg_decelerate_stop_distance;

  // 修改：使用tf2::Vector3替换tf::Point
  tf2::Vector3 locationShift(double to_back, double to_left, Pose current_pose);

  // 平滑加速
  double acc_pre_time_;
  void smoothAccelerateInit();
  void smoothAccelerateReset();
  double smoothAccelerate(double expect_speed);

  // ================================
  // 第十二部分：PCL和感知相关
  // ================================

  double lidar_x_, lidar_y_, lidar_z_, lidar_yaw_;
  pcl::PointCloud<pcl::PointXYZ> obs_points_;
  std::vector<Geolib::Point> global_obs_points_;
  Point getClosedPoint(double x, double y);

  // 路径检查
  double lane_width_, offset_dis_;
  int left_lane_num_, right_lane_num_;
  bool check_line_ok(const std::vector<Geolib::Point>& points,
                     std::vector<PoseStamped>& path);
  bool check_line_ok(const std::vector<PoseStamped>& ori_path,
                     std::vector<double>& offset,
                     std::vector<PoseStamped>& path, int start_index,
                     int end_index);
  bool checkAvoidanceConnection(const std::vector<PoseStamped>& reference,
      const std::vector<double>& previous, double target, int preferred_start,
      int end, std::vector<double>& offset, std::vector<PoseStamped>& path);
  bool makeOffsetConnection(const std::vector<PoseStamped>& reference,
      const std::vector<double>& previous, int begin, int end, double target,
      std::vector<double>& offset) const;
  bool checkOffsetGeometry(const std::vector<PoseStamped>& reference,
      const std::vector<double>& offset) const;
  bool check_line_ok_new(const std::vector<PoseStamped>& ori_path,
                         std::vector<double>& offset,
                         std::vector<PoseStamped>& path, int start_index,
                         int end_index);
  double offset_x_, offset_y_, offset_yaw_;

  int creatBackLine(const std::vector<PoseStamped>& ori_path,
                    std::vector<double>& offset,
                    std::vector<PoseStamped>& path);
  int checkoffsetplan(
      const std::vector<geometry_msgs::msg::PoseStamped>& ori_path,
      std::vector<double>& offset,
      std::vector<geometry_msgs::msg::PoseStamped>& path);

  std::vector<double> lanewidth_;
  std::vector<uint8_t> llanenum_;
  std::vector<uint8_t> rlanenum_;

  // 记录相关
  std::string bag_name_;
  std::string bag_name_pose_;
  std::string bag_name_path_;
  std::string bag_name_map_;
  std::string bag_name_obs_;
  void record_plan_2_bag(nav_msgs::msg::Path gui_path);
  nav_msgs::msg::Path orig_global_plan_;
  std::queue<PoseStamped> record_pose_;
  std::queue<nav_msgs::msg::Path> record_path_;
  std::queue<nav_msgs::msg::OccupancyGrid> record_costmap_;
  std::queue<nav_msgs::msg::Path> record_curve_;

  unsigned int path_dis_threshold_;
  unsigned int obs_dis_threshold_;
  double path_dis_front_;
  double max_change_angle_;
  double min_change_angle_;
  double lane_keep_dis_;
  double new_line_dis_;
  bool back_line_keep_;

  std::vector<std::vector<uint8_t>> local_cost_map_;
  double up_b_, down_b_, left_b_, right_b_;
  double map_radius_;

  Geolib::Point global2map(const Geolib::Point& point);
  Geolib::Point map2global(const Geolib::Point& point);
  bool updatelocalmap(const pcl::PointCloud<pcl::PointXYZ>& obs_points);

  rclcpp::Time last_sleep_time_, start_delay_time_;
  double change_lane_delay_time_;
  bool need_time_delay_;

  bool is_handle_control_, allow_handle_control_;
  bool auto_takeover_pending_{false};
  unsigned int auto_takeover_stable_count_{0};
  unsigned int auto_takeover_wait_count_{0};
  double cfg_auto_takeover_cte_{0.4};
  double cfg_auto_takeover_yaw_{0.785};
  // <= 0 表示实际轮角只记录诊断，不作为接管硬条件。
  double cfg_auto_takeover_steer_deg_{0.0};
  double cfg_auto_takeover_speed_{0.05};
  unsigned int cfg_auto_takeover_stable_cycles_{5};

  double chassis_width_, chassis_length_, chassis_baselink2back_;
  double chassis_width_min_, chassis_length_min_, chassis_baselink2back_min_;
  double left_margin_, right_margin_, front_margin_, rear_margin_;
  double chassis_left_width_, chassis_right_width_;

  double originx_, originy_, resolution_, cv_height_, cv_width_;
  cv::Mat cv_map_, cv_canvas_, cv_check_map_;
  std::vector<cv::Point> chassis_bound_;

  void footPrintToMarker(const geometry_msgs::msg::PolygonStamped& local_print,
                         const std::string& frame_id,
                         visualization_msgs::msg::MarkerArray& markerArray);
  int cv_getPointObs(const std::vector<PoseStamped>& path_points,
                     double left_width, double right_width, double length,
                     double back_dis);
  /*void displayObstacleLocation(double left_width, double right_width,
                               double length, double back_dis);*/
  bool cv_checkPathObs(std::vector<PoseStamped> path_points, double left_width,
                       double right_width, double length, double back_dis);
  bool cv_checkPointObs(PoseStamped path_point, double left_width,
                        double right_width, double length, double back_dis);
  cv::Point XY2map(double robot_x, double robot_y, double robot_yaw, double tx,
                   double ty);
  geometry_msgs::msg::Point32 transformPoint(double robot_x, double robot_y,
                                             double robot_yaw, double tx,
                                             double ty);
  rclcpp::Time getNodeTime();

  int tmp_plan_count_, check_obs_start_index_;
  bool simple_change_lane_;
  int change_lane_failed_time_, obs_close_time_;
  int replan_failed_time_;
  double change_lane_check_speed_;
  double adjust_append_distance_param_;
  bool is_planning_success_ = false;
  Curve local_bypass_path_;
  bool has_avoid_point_ = false;
  Point avoid_point_;

  bool is_activated_ = false;
  double speed_limit_ = 0.0;
  bool speed_limit_percentage_ = false;
  geometry_msgs::msg::PoseStamped pose_stamped;

  // 新增：任务取消相关
  ld_decider_msgs::msg::UserTaskType current_user_task_type_;
  bool task_cancel_active_;              // 是否处于任务取消激活状态
  bool task_cancel_sent_to_control_;     // 是否已向控制发送过 CANCEL_TASK（只发一次）
  bool task_canceled_received_;          // 是否收到控制端的 TASK_CANCELED 反馈
  bool task_pause_active_;               // 是否处于任务暂停激活状态

};
};  // namespace local_path_planner

#endif  // AUTO_PURE_PURSUIT_PLANNER_H
