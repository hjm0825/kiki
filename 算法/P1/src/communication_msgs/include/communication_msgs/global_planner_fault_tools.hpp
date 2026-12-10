#ifndef COMMUNICATION_MSGS__GLOBAL_PLANNER_FAULT_TOOLS_HPP_
#define COMMUNICATION_MSGS__GLOBAL_PLANNER_FAULT_TOOLS_HPP_

#include <cstdint>
#include <fstream>
#include <mutex>
#include <string>
#include <utility>
#include <time.h>

#include "communication_msgs/msg/global_planner_fault.hpp"

namespace communication_msgs
{
inline uint64_t diagnosticMonotonicNs()
{
  timespec value{};
  if (clock_gettime(CLOCK_MONOTONIC, &value) != 0) {return 0;}
  return static_cast<uint64_t>(value.tv_sec) * 1000000000ULL + value.tv_nsec;
}

inline std::string diagnosticBootId()
{
  std::ifstream input("/proc/sys/kernel/random/boot_id");
  std::string value;
  std::getline(input, value);
  return value;
}

inline bool sameGlobalPlannerFaultState(
  const msg::GlobalPlannerFault & a, const msg::GlobalPlannerFault & b)
{
  return a.has_fault == b.has_fault && a.fault_code == b.fault_code &&
         a.reason_cn == b.reason_cn && a.stage == b.stage &&
         a.fault_unix_ns == b.fault_unix_ns && a.fault_ros_ns == b.fault_ros_ns &&
         a.evidence_keys == b.evidence_keys && a.evidence_values == b.evidence_values;
}

inline std::string validateGlobalPlannerFault(const msg::GlobalPlannerFault & m)
{
  if (m.schema_version != 1) {return "不支持的诊断版本";}
  if (m.source_instance_id.empty() || m.snapshot_sequence == 0 ||
    m.source_started_monotonic_ns == 0 ||
    m.published_monotonic_ns < m.source_started_monotonic_ns)
  {return "诊断身份或时间非法";}
  if (m.evidence_keys.size() != m.evidence_values.size()) {return "证据数组长度不一致";}
  if (m.has_fault) {
    if (m.state_sequence == 0 || m.fault_code == 0 || m.reason_cn.empty() ||
      m.fault_unix_ns <= 0)
    {return "故障字段不完整";}
  } else if (m.fault_code != 0 || m.fault_unix_ns != 0 || m.fault_ros_ns != 0 ||
    !m.reason_cn.empty() || !m.stage.empty() || !m.evidence_keys.empty())
  {return "无故障快照包含旧故障内容";}
  return {};
}

// The GP owns this display projection; callbacks retain their business PlanFault.
// A timer only copies the committed state under the same lock.
class GlobalPlannerFaultStore
{
public:
  explicit GlobalPlannerFaultStore(msg::GlobalPlannerFault identity)
  : state_(std::move(identity)) {}

  void fail(const msg::GlobalPlannerFault & fault)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    ++state_.state_sequence;
    state_.has_fault = true;
    state_.fault_code = fault.fault_code;
    state_.reason_cn = fault.reason_cn;
    state_.stage = fault.stage;
    state_.fault_unix_ns = fault.fault_unix_ns;
    state_.fault_ros_ns = fault.fault_ros_ns;
    state_.evidence_keys = fault.evidence_keys;
    state_.evidence_values = fault.evidence_values;
  }

  bool clearOnSuccess()
  {
    std::lock_guard<std::mutex> lock(mutex_);
    // Zero means no observable planning result. Record the first real success,
    // even when no fault preceded it; heartbeats must never create this state.
    if (!state_.has_fault && state_.state_sequence != 0) {return false;}
    ++state_.state_sequence;
    state_.has_fault = false;
    state_.fault_code = 0;
    state_.reason_cn.clear();
    state_.stage.clear();
    state_.fault_unix_ns = 0;
    state_.fault_ros_ns = 0;
    state_.evidence_keys.clear();
    state_.evidence_values.clear();
    return true;
  }

  msg::GlobalPlannerFault snapshot(uint64_t now_ns)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    ++state_.snapshot_sequence;
    state_.published_monotonic_ns = now_ns;
    return state_;
  }

  msg::GlobalPlannerFault current()
  {
    std::lock_guard<std::mutex> lock(mutex_);
    return state_;
  }

private:
  std::mutex mutex_;
  msg::GlobalPlannerFault state_;
};
}  // namespace communication_msgs
#endif  // COMMUNICATION_MSGS__GLOBAL_PLANNER_FAULT_TOOLS_HPP_
