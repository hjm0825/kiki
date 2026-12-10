#ifndef MODULE_DIAGNOSTICS_DIAGNOSTIC_SOURCE_HPP
#define MODULE_DIAGNOSTICS_DIAGNOSTIC_SOURCE_HPP

#include <rclcpp/rclcpp.hpp>
#include <memory>
#include <string>
#include <vector>
#include <utility>
#include <cstdint>

namespace et7_diagnostics {
using Evidence = std::vector<std::pair<std::string, std::string>>;
struct ModuleSpec {std::string id; double cyclic_timeout_seconds;};
class Source {
public:
  struct State;
  static std::shared_ptr<Source> create(rclcpp::Node & node, const std::string & process,
                                      const std::vector<ModuleSpec> & modules) noexcept;
  ~Source();
  uint64_t begin(const std::string & module, const std::string & phase,
                 double processing_budget_seconds, bool input = true) noexcept;
  // Explicit overload preserves the old binary entry point. A nonzero whole
  // budget is anchored at begin and is never renewed by stage progress.
  uint64_t begin(const std::string & module, const std::string & phase,
                 double processing_budget_seconds, bool input,
                 double whole_budget_seconds) noexcept;
  void phase(const std::string & module, uint64_t token, const std::string & phase,
             double processing_budget_seconds) noexcept;
  // Actual source recheck; does not fabricate callback/work/output progress.
  void condition(const std::string & module, const std::string & key, bool valid,
                 const std::string & code_namespace, const std::string & code,
                 const std::string & reason, const Evidence & evidence = {},
                 uint8_t severity = 1) noexcept;
  void finish(const std::string & module, uint64_t token, const std::string & health,
              const std::string & result, const std::string & code_namespace = "",
              const std::string & code = "", const std::string & reason = "",
              const Evidence & evidence = {}, bool output = false,
              const std::string & condition = "") noexcept;
  void related_gid(const rmw_gid_t & gid) noexcept;
  // For read-only observations that are not additional units of business work.
  // Argument construction belongs inside this boundary too.
  template<class Observation> void observe(Observation && observation) noexcept {
    try {observation();} catch (...) {observation_failed();}
  }
private:
  friend class Work;
  void call_condition(const std::string & module, uint64_t token, const std::string & key,
                      bool valid, const std::string & code_namespace, const std::string & code,
                      const std::string & reason, const Evidence & evidence, uint8_t severity) noexcept;
  void observation_failed() noexcept;
  explicit Source(std::shared_ptr<State> state);
  std::shared_ptr<State> state_;
};

// The original callback still owns all work/results/exceptions. An unannotated
// return is UNKNOWN; an exception is observed and continues unwinding unchanged.
class Work {
public:
  // Fail closed when input observation itself cannot be recorded. Does not
  // finish business work early or allocate on an exception path.
  void observation_failed() noexcept;
  Work(std::shared_ptr<Source> source, const std::string & module,
       const std::string & phase, double budget_seconds, bool input = true) noexcept;
  Work(std::shared_ptr<Source> source, const std::string & module,
       const std::string & phase, double budget_seconds, bool input,
       double whole_budget_seconds) noexcept;
  ~Work() noexcept;
  Work(const Work &) = delete;
  Work & operator=(const Work &) = delete;
  void phase(const std::string & phase, double processing_budget_seconds) noexcept;
  void condition(const std::string & key, bool valid,
                 const std::string & code_namespace, const std::string & code,
                 const std::string & reason, const Evidence & evidence = {},
                 uint8_t severity = 1) noexcept;
  // Condition required only by this call. Other tokens cannot recover it;
  // completion ends its relevance without claiming that the input recovered.
  void call_condition(const std::string & key, bool valid,
                      const std::string & code_namespace, const std::string & code,
                      const std::string & reason, const Evidence & evidence = {},
                      uint8_t severity = 1) noexcept;
  void complete(const std::string & health, const std::string & result,
                const std::string & code_namespace = "", const std::string & code = "",
                const std::string & reason = "", const Evidence & evidence = {},
                bool output = false, const std::string & condition = "") noexcept;
  // Include diagnostic argument construction inside the exception boundary.
  template<class Observation> void observe(Observation && observation) noexcept {
    try {observation();} catch (...) {
      complete("UNKNOWN", "DIAGNOSTIC_OBSERVATION_FAILED");
    }
  }
private:
  std::shared_ptr<Source> source_;
  std::string module_;
  uint64_t token_ = 0;
  bool completed_ = false;
  int exceptions_at_start_ = 0;
};
}
#endif
