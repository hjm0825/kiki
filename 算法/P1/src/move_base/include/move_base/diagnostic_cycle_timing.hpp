#ifndef MOVE_BASE_DIAGNOSTIC_CYCLE_TIMING_HPP
#define MOVE_BASE_DIAGNOSTIC_CYCLE_TIMING_HPP

#include <array>
#include <cstddef>
#include <cstdint>

namespace move_base_ros2 {
// Fixed storage, no allocation, locks, thresholds, or business side effects.
// Repeated visits accumulate; finish includes the last segment exactly once.
class CycleStageTiming {
public:
  enum Stage : std::size_t {
    PREPARE, RESET_RESULT_LOCK, PUBLISH_INPUT, WAIT_RESULT_LOCK, WAIT_RESULT,
    READ_GOAL_LOCK, CONSUME_GOAL, READ_RESULT_LOCK, CONSUME_RESULT,
    WAIT_DECIDER_LOCK, PREPARE_DECIDER, DECIDER_CALL, PUBLISH_OUTPUT, COUNT
  };
  inline static constexpr std::array<const char *, COUNT> names{{
    "PREPARE_PLANNING_INPUT", "WAIT_RESET_RESULT_MUTEX", "PUBLISH_PLANNING_INPUT",
    "WAIT_PLANNING_MUTEX", "WAIT_PLANNING_RESULT", "WAIT_GOAL_RESULT_MUTEX",
    "CONSUME_GOAL_RESULT", "WAIT_RESULT_COPY_MUTEX", "CONSUME_PLANNING_RESULT",
    "WAIT_DECIDER_MUTEX", "PREPARE_DECIDER_INPUT", "DECIDER_CALL", "PUBLISH_DECIDER_OUTPUT"
  }};
  explicit CycleStageTiming(uint64_t stamp) noexcept : started_(stamp), last_(stamp) {}
  void mark(Stage next, uint64_t stamp) noexcept {
    if (finished_) { valid_ = false; return; }
    if (next >= COUNT || stamp < last_) { valid_ = false; return; }
    elapsed_[stage_] += stamp - last_;
    last_ = stamp;
    stage_ = next;
  }
  void finish(uint64_t stamp) noexcept {
    if (finished_) return;
    if (stamp < last_) { valid_ = false; finished_ = true; return; }
    elapsed_[stage_] += stamp - last_;
    last_ = stamp;
    finished_ = true;
  }
  const std::array<uint64_t, COUNT> & elapsed() const noexcept { return elapsed_; }
  uint64_t total() const noexcept { return last_ - started_; }
  bool valid() const noexcept { return valid_ && finished_; }
private:
  std::array<uint64_t, COUNT> elapsed_{};
  uint64_t started_, last_;
  Stage stage_ = PREPARE;
  bool valid_ = true, finished_ = false;
};
}  // namespace move_base_ros2
#endif
