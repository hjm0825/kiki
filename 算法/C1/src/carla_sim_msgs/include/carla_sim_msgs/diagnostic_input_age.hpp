#ifndef CARLA_SIM_MSGS_DIAGNOSTIC_INPUT_AGE_HPP
#define CARLA_SIM_MSGS_DIAGNOSTIC_INPUT_AGE_HPP

#include <carla_sim_msgs/diagnostic_source.hpp>

namespace et7_diagnostics {

// Approved 2026-10-27 header-age observation. No wall-clock freshness claim,
// request matching, input repair, business gate, or persistent state here.
struct InputAge {
  bool stamp_valid = false;
  bool assessed = false;
  bool stale = false;
  bool future = false;
  int64_t stamp_ns = 0;
  int64_t receiver_ns = 0;
  const char * assessment = "UNASSESSED_METADATA";
};

inline InputAge assessInputAge(int32_t sec, uint32_t nanosec,
    int64_t receiver_ns, bool simulated, bool captured = true) noexcept {
  InputAge age;
  age.stamp_valid = nanosec < 1000000000u;
  age.stamp_ns = int64_t(sec) * 1000000000LL + nanosec;
  age.receiver_ns = receiver_ns;
  if (!captured) return age;
  if (!age.stamp_valid) {age.assessment = "UNASSESSED_INVALID_STAMP"; return age;}
  if (!simulated) {age.assessment = "UNASSESSED_INACTIVE_SIM_CLOCK"; return age;}
  if (receiver_ns <= 0) {age.assessment = "UNASSESSED_NONPOSITIVE_SIM_CLOCK"; return age;}
  age.assessed = true;
  age.assessment = "ASSESSED_ROS_HEADER_AGE";
  // Compare integer timestamps, not rounded seconds. Header.sec is int32,
  // so these additions cannot overflow int64 even at its field boundaries.
  // Subtracting an arbitrary int64 receiver from the header could overflow.
  age.stale = receiver_ns > age.stamp_ns + 250000000LL;
  age.future = receiver_ns < age.stamp_ns - 100000000LL;
  return age;
}

inline void appendInputAgeEvidence(Evidence & evidence, const InputAge & age) {
  evidence.emplace_back("input_ros_age_seconds", age.assessed ? std::to_string(
    static_cast<double>((static_cast<long double>(age.receiver_ns) - age.stamp_ns) / 1e9L)) : "UNASSESSED");
  evidence.emplace_back("input_freshness_assessment", age.assessment);
  evidence.emplace_back("input_age_limit_ns", "250000000; strict_greater_than");
  evidence.emplace_back("input_future_limit_ns", "100000000; strict_greater_than");
}

inline void observeInputAge(Work & work, const std::string & stream,
    const std::string & space, const InputAge & age, const Evidence & evidence) {
  // This persistent condition belongs to the existing Source, independently
  // keyed per actual input stream. Another callback cannot clear its UNKNOWN.
  work.condition(stream + "_age_assessment", age.assessed,
    "HEALTH", "INPUT_OBSERVATION_UNAVAILABLE",
    "当前实际输入缺少可比较的模拟时钟/合法时间戳/元数据；仅同流新消费可恢复", evidence);
  if (!age.assessed) return;
  work.condition(stream + "_age_stale", !age.stale, space, "INPUT_STALE",
    "实际消费header的ROS年龄严格超过0.25秒；仅观测，不修改或拒绝输入", evidence);
  work.condition(stream + "_age_future", !age.future, space, "INPUT_FUTURE_STAMP",
    "实际消费header超前接收ROS时间严格超过0.10秒；不推断唯一根因", evidence);
}
}  // namespace et7_diagnostics
#endif
