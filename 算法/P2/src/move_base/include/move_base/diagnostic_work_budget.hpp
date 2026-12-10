#ifndef MOVE_BASE_DIAGNOSTIC_WORK_BUDGET_HPP
#define MOVE_BASE_DIAGNOSTIC_WORK_BUDGET_HPP
#include <carla_sim_msgs/diagnostic_source.hpp>

namespace move_base_diagnostics {
// Approved 2026-10-27 diagnostic watchdogs, never business wait/safety limits.
constexpr double local_seconds = 2.0;
constexpr double discovery_seconds = 2.5;
constexpr double response_seconds = 10.5;
constexpr double loop_seconds = 0.5;
constexpr double cycle_seconds = 1.5;

inline void phase(et7_diagnostics::Work * work, const char * name, double budget) noexcept {
  if (work) work->observe([&] { work->phase(name, budget); });
}

// Restore a local-processing budget on all original returns/exceptions. The
// original operation executes once; exceptions keep propagating unchanged.
template<class Operation>
auto wait(et7_diagnostics::Work * work, const char * name, double budget, Operation && operation)
  -> decltype(operation()) {
  phase(work, name, budget);
  struct Resume {
    et7_diagnostics::Work * work;
    ~Resume() noexcept { phase(work, "LOCAL_PROCESSING", local_seconds); }
  } resume{work};
  return operation();
}
}
#endif
