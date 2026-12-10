#ifndef LOCAL_PATH_PLANNER_DIAGNOSTIC_INPUT_HPP
#define LOCAL_PATH_PLANNER_DIAGNOSTIC_INPUT_HPP

#include <carla_sim_msgs/diagnostic_input_age.hpp>
#include <std_msgs/msg/header.hpp>
#include <chrono>

namespace local_path_planner_diagnostics {

// Per-callback observation only. No remembered payload, message repair, gate,
// extra business clock, or request pairing. Age gates are explicitly approved.
class InputObservation {
public:
  void capture(et7_diagnostics::Work & work, const std::string & stream,
      const std_msgs::msg::Header & header, const rclcpp::Clock::SharedPtr & clock) noexcept {
    try {
      const auto received = std::chrono::steady_clock::now().time_since_epoch();
      const auto ros_now_ns = clock ? clock->now().nanoseconds() : 0;
      const bool simulated = clock && clock->get_clock_type() == RCL_ROS_TIME && clock->ros_time_is_active();
      const bool stamp_valid = header.stamp.nanosec < 1000000000u;
      age_ = et7_diagnostics::assessInputAge(header.stamp.sec, header.stamp.nanosec,
        ros_now_ns, simulated);
      const bool frame_valid = header.frame_id.empty() || header.frame_id == "map";
      evidence_ = {
        {"input_stream", stream},
        {"input_frame_id", header.frame_id},
        {"input_frame_contract", "map; empty_is_existing_implicit_map"},
        {"input_units_contract", "positions_m; speed_m_per_s; pose_orientation_quaternion"},
        {"input_units_assessment", "producer_consumer_convention; numeric_values_cannot_prove_units"},
        {"input_stamp_sec", std::to_string(header.stamp.sec)},
        {"input_stamp_nanosec", std::to_string(header.stamp.nanosec)},
        {"input_observed_monotonic_ns", std::to_string(
          std::chrono::duration_cast<std::chrono::nanoseconds>(received).count())},
        {"input_receiver_ros_ns", std::to_string(ros_now_ns)},
        {"input_receiver_sim_clock_active", simulated ? "true" : "false"},
        {"input_order_assessment", "NO_SEQUENCE_OR_REQUEST_PAIRING; equal_stamp_can_be_legal"},
        {"input_scope", "actual_callback_entry; before_original_mutex; target_orientation_not_used_as_validity_gate"}};
      et7_diagnostics::appendInputAgeEvidence(evidence_, age_);
      et7_diagnostics::observeInputAge(work, stream, "LP", age_, evidence_);
      if (mayRecheck(frame_valid)) work.condition(stream + "_frame", frame_valid, "LP", "INPUT_FRAME_MISMATCH",
        "实际LP输入声明的坐标系与既有map消费约定不符；不变换或拒绝原输入", evidence_);
      if (mayRecheck(stamp_valid)) work.condition(stream + "_stamp", stamp_valid, "LP", "INPUT_STAMP_INVALID",
        "实际LP输入时间戳nanosec不在ROS字段范围；不修复原输入", evidence_);
    } catch (...) {
      // An unrecordable observation cannot be repaired by another callback.
      // Existing Source failure semantics retain UNKNOWN until restart.
      work.observation_failed();
    }
  }

  // Unknown age must not clear a prior input anomaly. New invalid evidence is
  // still recorded; output checks remain independent and always run.
  bool mayRecheck(bool valid) const noexcept {return age_.assessed || !valid;}

  et7_diagnostics::Evidence with(et7_diagnostics::Evidence tail = {}) const {
    auto result = evidence_;
    result.insert(result.end(), tail.begin(), tail.end());
    return result;
  }

private:
  et7_diagnostics::InputAge age_;
  et7_diagnostics::Evidence evidence_;
};
}  // namespace local_path_planner_diagnostics
#endif
