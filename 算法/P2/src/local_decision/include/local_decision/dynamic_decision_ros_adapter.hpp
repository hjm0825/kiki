#pragma once
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>

#include <chrono>
#include <ld_planning_msgs/msg/trajectory_infos.hpp>
#include <memory>
#include <mutex>
#include <perception_fuse_msgs/msg/detected_object_array.hpp>
#include <rclcpp/rclcpp.hpp>
#include <set>
#include <visualization_msgs/msg/marker_array.hpp>

#include "local_decision/dynamic_decision_interface.hpp"

// 二维显示几何类型及函数声明。
namespace local_decision::visual_geometry {
using dynamic_decision::Point2;
using Polygon = std::vector<Point2>;
// base_link <- map的二维刚体变换。
struct MapToBaseTransform2D {
  double tx = 0.0, ty = 0.0, yaw = 0.0;
};
bool Finite(Point2 point);
Point2 TransformPointToBase(Point2 point,
                            const MapToBaseTransform2D& transform);
Polygon BuildRectangle(Point2 center, double yaw, double length, double width);
Polygon ConvexHull(Polygon points);
std::vector<Polygon> BuildTargetSweep(
    const std::vector<dynamic_decision::PredictionDisplaySample>& samples,
    double length, double width);
// s 区间按原折线累计弧长；首尾超出部分沿端点切向延伸，仅用于画包络。
std::vector<Polygon> BuildArcBand(const std::vector<Point2>& path,
                                  double begin_s, double end_s, double lower_l,
                                  double upper_l);
std::vector<Polygon> BuildPathCorridor(const std::vector<Point2>& path,
                                       double half_left, double half_right,
                                       double length);
double PathLength(const std::vector<Point2>& path);
Point2 PointAtArc(const std::vector<Point2>& path, double s);
std::vector<Point2> ThinPoints(const std::vector<Point2>& points,
                               std::size_t maximum);
}  // namespace local_decision::visual_geometry

namespace local_decision {
struct DynamicDecisionVisualizationConfig {
  bool enabled = false;
  bool force_all_scenes = false;
  std::string test_label;
  std::string topic = "/local_decision/dynamic_decision_markers";
  double publish_rate = 5.0, tf_time_tolerance = 0.05, marker_lifetime = 0.6;
  double line_width = 0.05, text_height = 0.25, corridor_alpha = 0.18;
  int max_objects = 200, max_points_per_object = 128, max_path_points = 1000;
  int max_total_vertices = 120000;
};
// 同次计算的map输入、Trace、原始结论及调用方最终行为。
struct DynamicDecisionVisualizationFrame {
  std::int64_t snapshot_stamp_ns = 0;
  std::uint64_t decision_sequence = 0;
  DynamicDecisionRawInput raw;
  dynamic_decision::DynamicDecisionTrace trace;
  dynamic_decision::DynamicDecisionOutput dynamic_output;
  BehaviorDecision baseline, behavior;
};
struct DisplayTransformResult {
  bool valid = false;
  std::int64_t query_stamp_ns = 0;
  visual_geometry::MapToBaseTransform2D transform;
  std::string error;
};
std::vector<std::int64_t> MakeDisplayTransformQueryTimes(std::int64_t stamp_ns,
                                                         double tolerance);

// TF变换、Marker构建及显示发布；失败时清理图形。
class DynamicDecisionVisualizer {
 public:
  DynamicDecisionVisualizer(rclcpp::Node& node,
                            DynamicDecisionVisualizationConfig config,
                            double decision_rate);
  bool enabled() const { return config_.enabled; }
  const DynamicDecisionVisualizationConfig& config() const { return config_; }
  bool ShouldCapture(std::chrono::steady_clock::time_point now);
  DisplayTransformResult LookupDisplayTransform(std::int64_t snapshot_stamp_ns);
  visualization_msgs::msg::MarkerArray BuildMarkers(
      const DynamicDecisionVisualizationFrame& frame,
      const DisplayTransformResult& transform) const;
  // 比较Marker标识，组装删除旧对象及新增当前对象的消息。
  visualization_msgs::msg::MarkerArray PreparePublication(
      visualization_msgs::msg::MarkerArray markers);
  void Publish(const DynamicDecisionVisualizationFrame& frame) noexcept;
  void PublishFailure(std::uint64_t sequence,
                      const std::string& reason) noexcept;

 private:
  void ResetTf();
  rclcpp::Node& node_;
  DynamicDecisionVisualizationConfig config_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr publisher_;
  std::shared_ptr<tf2_ros::Buffer> buffer_;
  std::shared_ptr<tf2_ros::TransformListener> listener_;
  std::chrono::steady_clock::time_point last_capture_{};
  std::int64_t last_snapshot_ns_ = 0;
  std::string last_failure_reason_;
  std::chrono::steady_clock::time_point last_failure_time_{};
  std::set<std::pair<std::string, int>> previous_ids_;
};

// ROS输入缓存及显式执行接口；InitializeInputs创建订阅和可选显示资源。
class DynamicDecisionRosAdapter {
 public:
  DynamicDecisionRosAdapter(rclcpp::Node& node,
                            DynamicDecisionInterfaceConfig config,
                            DynamicDecisionVisualizationConfig visual_config,
                            double decision_rate);
  bool InitializeInputs();

  // 缓存自车状态及其原接收时间。
  void UpdateVehicleState(const VehicleState& state,
                          const rclcpp::Time& received_at);
  void OnDynamicTrajectory(
      const ld_planning_msgs::msg::TrajectoryInfos::ConstSharedPtr msg);
  void OnDynamicPerception(
      const perception_fuse_msgs::msg::DetectedObjectArray::ConstSharedPtr msg);
  DynamicDecisionRawInput BuildSnapshot(
      std::int64_t* snapshot_stamp_ns = nullptr) const;

  // 使用缓存输入和本周期基础行为，返回候选及动态诊断；sequence为调用序号。
  bool Run(std::uint64_t sequence, const BehaviorDecision& baseline,
           BehaviorDecision* candidate,
           dynamic_decision::DynamicDecisionOutput* output, std::string* error);
  // 使用调用方最终行为，发布并消费最近一次采集的图形快照。
  void PublishVisualization(const BehaviorDecision& final_behavior);
  const DynamicDecisionInterface& interface() const { return interface_; }

 private:
  rclcpp::Node& node_;
  DynamicDecisionInterface interface_;
  DynamicDecisionVisualizationConfig visual_config_;
  double decision_rate_;
  mutable std::mutex input_mutex_;
  std::mutex execution_mutex_;
  DynamicDecisionRawInput cached_;
  rclcpp::Time vehicle_received_at_, trajectory_received_at_,
      perception_received_at_;
  rclcpp::Subscription<ld_planning_msgs::msg::TrajectoryInfos>::SharedPtr
      trajectory_sub_;
  rclcpp::Subscription<perception_fuse_msgs::msg::DetectedObjectArray>::
      SharedPtr perception_sub_;
  std::unique_ptr<DynamicDecisionVisualizer> visualizer_;
  std::unique_ptr<DynamicDecisionVisualizationFrame> pending_visual_;
  bool inputs_initialized_ = false;
};
}  // namespace local_decision
