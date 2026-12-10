#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "local_decision/dynamic_decision.hpp"
#include "local_decision/local_decision_types.hpp"

namespace local_decision {

// ROS无关的输入快照及算法适配接口，执行map契约校验和输入组装。

struct DynamicDecisionTrajectoryPoint {
  double x = 0.0;
  double y = 0.0;
  double longitudinal_velocity_mps = 0.0;
};

struct DynamicDecisionTrajectoryInput {
  std::uint64_t stamp_ns = 0;      // 轨迹源时间戳，输出原样带回。
  std::string frame_id = "map";   // 当前契约只接受 map。
  dynamic_decision::RunDirection run_direction =
      dynamic_decision::RunDirection::UNKNOWN;
  // 轨迹点按实际行驶方向排列，包含倒车场景。
  std::vector<DynamicDecisionTrajectoryPoint> points;
  bool fresh = false;              // 时效由拥有时钟的上层判定。
};

struct DynamicDecisionPredictionPoint {
  double x = 0.0;
  double y = 0.0;
};

struct DynamicDecisionObjectInput {
  std::string id;
  double x = 0.0;
  double y = 0.0;
  double length = 0.0;  // DetectedObject.dimensions.x，物理长度 [m]。
  double width = 0.0;   // DetectedObject.dimensions.y，物理宽度 [m]。
  // 目标速度和方向由预测点序列拟合。
  std::vector<DynamicDecisionPredictionPoint> predicted_trajectory;
};

struct DynamicDecisionPerceptionInput {
  std::uint64_t stamp_ns = 0;  // 保留 DetectedObjectArray.header.stamp，零/非法时间拒绝。
  std::string frame_id = "map";  // 感知已统一当前位置和预测点；直接使用，无需 TF。
  std::vector<DynamicDecisionObjectInput> objects;
  bool fresh = false;
};

struct DynamicDecisionRawInput {
  VehicleState vehicle_state;  // 局部决策提供的自车状态。
  bool vehicle_state_fresh = false;
  bool vehicle_state_received = false;  // 仅用于区分未收到与超时的日志诊断。
  double vehicle_state_age_s = -1.0;    // 接收年龄；未收到时为 -1。
  DynamicDecisionTrajectoryInput trajectory;
  bool trajectory_received = false;
  double trajectory_age_s = -1.0;
  DynamicDecisionPerceptionInput perception;
  bool perception_received = false;
  double perception_age_s = -1.0;
};

struct DynamicDecisionInterfaceConfig {
  bool enabled = false;
  std::string perception_topic = "/perception/prediction/objects";
  std::string trajectory_topic =
      "/local_planner/dynamic_decision_trajectory";
  double vehicle_state_timeout = 0.2;
  double trajectory_timeout = 0.5;
  double perception_timeout = 0.5;
  dynamic_decision::DynamicDecisionConfig algorithm;
};

class DynamicDecisionInterface {
 public:
  explicit DynamicDecisionInterface(DynamicDecisionInterfaceConfig config);

  const DynamicDecisionInterfaceConfig& config() const { return config_; }

  // 校验map输入契约并组装核心输入；保留各源时间戳，时效使用传入的fresh。
  bool BuildInput(
      const DynamicDecisionRawInput& raw,
      dynamic_decision::DynamicDecisionInput* input,
      std::string* error) const;

  // 执行核心计算，返回原始动态结论及可选诊断。
  dynamic_decision::DynamicDecisionOutput Evaluate(
      const dynamic_decision::DynamicDecisionInput& input,
      dynamic_decision::Polyline::Counter* counter = nullptr,
      const dynamic_decision::DecisionLogSink& log = {},
      dynamic_decision::DynamicDecisionTrace* trace = nullptr) const;

  // 写入行为、规划模式及动态诊断字段；速度、加速度、前瞻和停车距离保持原值。
  // local_baseline为本周期未叠加动态结果的基础行为；所有候选保留其停车约束，KEEP不覆盖基础行为，超车服从绕障许可。
  bool ApplyOutput(
      const dynamic_decision::DynamicDecisionOutput& output,
      std::uint64_t decision_sequence,
      BehaviorDecision* behavior,
      std::string* error,
      const BehaviorDecision* local_baseline = nullptr) const;

  // 依次执行BuildInput、Evaluate和ApplyOutput；失败返回false及原因码。
  bool Run(
      const DynamicDecisionRawInput& raw,
      std::uint64_t decision_sequence,
      BehaviorDecision* behavior,
      dynamic_decision::DynamicDecisionOutput* output,
      std::string* error,
      dynamic_decision::Polyline::Counter* counter = nullptr,
      const dynamic_decision::DecisionLogSink& log = {},
      const BehaviorDecision* local_baseline = nullptr,
      dynamic_decision::DynamicDecisionTrace* trace = nullptr) const;

 private:
  DynamicDecisionInterfaceConfig config_;
};

}  // namespace local_decision
