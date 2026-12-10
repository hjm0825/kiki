#include <module_diagnostics/diagnostic_source.hpp>
#include <module_diagnostics/msg/module_health.hpp>
#include <atomic>
#include <condition_variable>
#include <cstdlib>
#include <cmath>
#include <deque>
#include <exception>
#include <fstream>
#include <iomanip>
#include <map>
#include <mutex>
#include <sstream>
#include <thread>
#include <unistd.h>

namespace et7_diagnostics {
using Health = module_diagnostics::msg::ModuleHealth;
using Issue = module_diagnostics::msg::DiagnosticIssue;
static uint64_t now_ns() {
  return std::chrono::duration_cast<std::chrono::nanoseconds>(
    std::chrono::steady_clock::now().time_since_epoch()).count();
}
static std::string env(const char * key) {const char * s = std::getenv(key); return s ? s : "";}
static std::string line(const char * path) {std::ifstream file(path); std::string s; std::getline(file,s); return s;}
struct Flight {
  std::string phase;
  uint64_t started, budget;
  bool input;
  uint64_t progressed, progress_sequence = 1;
  uint64_t whole_budget = 0;
};
struct CompletedObservation {
  uint64_t token, completed, duration, stage_duration;
  std::string result;
  Evidence evidence;
  uint64_t whole_budget = 0;
};
struct Module {
  Health value;
  std::map<uint64_t, Flight> flights;
  std::map<std::string, Issue> active;
  std::deque<Issue> history;
  // Latest actual completion for each original phase, not additional work or
  // an event history. A fast different phase must not erase this observation.
  std::map<std::string, CompletedObservation> completed_phases;
  uint64_t completed_evidence_losses = 0;
  uint64_t losses = 0, cyclic_budget = 0, recovery_since = 0, good_snapshots = 0, last_snapshot = 0;
  std::string candidate = "UNKNOWN";
};
struct Source::State {
  std::mutex mutex;
  std::condition_variable wake, done;
  std::atomic<bool> broken{false};
  bool stop = false, finished = false;
  std::map<std::string, Module> modules;
  rclcpp::Publisher<Health>::SharedPtr publisher;
  std::thread worker;
  uint64_t sequence = 0, event_sequence = 0;
  std::string instance;
};
static void retain(Module & module, Issue issue) {
  if (module.history.size() == 256) {module.history.pop_front(); ++module.losses;}
  module.history.push_back(std::move(issue));
}
static void completed_event(Source::State & state, Module & module, uint64_t token,
                            const std::string & phase, const std::string & space,
                            const std::string & code, const std::string & reason,
                            const std::string & result, uint64_t stamp, uint64_t duration,
                            uint8_t severity, const Evidence & evidence = {}) {
  Issue issue;
  issue.event_id = state.instance + ":" + std::to_string(++state.event_sequence);
  issue.scope = module.value.module_id + "/" + phase + "/" + std::to_string(token);
  issue.code_namespace = space; issue.code = code; issue.reason = reason;
  issue.active = false; issue.severity = severity; issue.detected_monotonic_ns = stamp;
  issue.safety_action = "仅观测；保留原请求结果";
  issue.recovery_condition = "独立调用结果不由其他请求恢复";
  issue.evidence_keys = {"event_kind", "request_result", "call_token", "work_duration_ns"};
  issue.evidence_values = {"COMPLETED_CALL", result, std::to_string(token), std::to_string(duration)};
  // Snapshot the completing call's evidence, never a later successful call.
  // Prefix avoids colliding with the event's own token/result/duration keys.
  for (const auto & item : evidence) {
    issue.evidence_keys.push_back("source/" + item.first);
    issue.evidence_values.push_back(item.second);
  }
  retain(module, std::move(issue));
}
static void set_issue(Source::State & state, Module & module, const std::string & key,
                      const std::string & space, const std::string & code,
                      const std::string & reason, uint64_t stamp, uint8_t severity = 2) {
  auto found = module.active.find(key);
  if (code.empty()) {
    if (found != module.active.end()) {
      auto recovered = found->second;
      recovered.active = false;
      recovered.evidence_keys.push_back("recovered_monotonic_ns");
      recovered.evidence_values.push_back(std::to_string(stamp));
      retain(module, std::move(recovered));
      module.active.erase(found);
    }
    return;
  }
  if (found != module.active.end() && found->second.code == code &&
      found->second.code_namespace == space && found->second.severity == severity) {return;}
  if (found != module.active.end()) {
    // Replaced evidence is historical, not proof the original request succeeded.
    auto old = found->second; old.active = false;
    old.evidence_keys.push_back("superseded_monotonic_ns");
    old.evidence_values.push_back(std::to_string(stamp));
    retain(module, std::move(old));
  }
  Issue issue;
  issue.event_id = state.instance + ":" + std::to_string(++state.event_sequence);
  issue.code_namespace = space; issue.code = code; issue.reason = reason;
  issue.scope = module.value.module_id + "/" + key; issue.severity = severity;
  issue.active = true; issue.detected_monotonic_ns = stamp;
  issue.safety_action = "仅观测；不改变原控制/任务/异常处理";
  issue.recovery_condition = "对应原工作入口产生有效证据，连续2秒且4份快照；后端安全锁独立";
  module.active[key] = issue;
}
static std::vector<Health> snapshots(Source::State & state) {
  std::vector<Health> result;
  std::lock_guard<std::mutex> lock(state.mutex);
  // Timestamp the state we actually hold. A timestamp taken before waiting
  // for this lock can predate a concurrent begin/finish and underflow ages.
  const uint64_t now = now_ns();
  ++state.sequence;
  for (auto & entry : state.modules) {
    auto & m = entry.second;
    auto health = m.candidate;
    std::string phase = m.value.work_phase;
    for (const auto & f : m.flights) {
      phase = f.second.phase;
      if (!f.second.budget && !f.second.whole_budget) {health = "UNKNOWN";}
      if (f.second.budget && now - f.second.progressed > f.second.budget) {
        set_issue(state, m, "call/" + std::to_string(f.first), "HEALTH", "WORK_PROGRESS_STALE",
                  "真实调用超过处理预算", now);
      }
      if (f.second.whole_budget && now - f.second.started > f.second.whole_budget) {
        set_issue(state, m, "whole_call/" + std::to_string(f.first), "HEALTH", "WORK_PROGRESS_STALE",
                  "整次真实调用超过不可由分段推进重置的预算", now);
      }
    }
    const bool timeout = m.cyclic_budget && m.value.work_completed_sequence &&
        now - m.value.work_completed_monotonic_ns > m.cyclic_budget;
    set_issue(state, m, "progress", "HEALTH", timeout ? "WORK_PROGRESS_STALE" : "",
              "真实调用/周期工作超过声明预算；心跳不证明计算进展", now);
    if (timeout) {health = "FAULT";}
    bool input_unassessed = false;
    for (const auto & issue : m.active) {
      input_unassessed = input_unassessed ||
        (issue.second.code_namespace == "HEALTH" &&
         issue.second.code == "INPUT_OBSERVATION_UNAVAILABLE");
      if (issue.second.severity >= 2) {health = "FAULT";}
      else if (health == "OK") {health = "DEGRADED";}
    }
    // Persistent per-stream coverage cannot be overwritten by another stream's
    // successful completion. Known active faults retain precedence.
    if (input_unassessed && health != "FAULT") {health = "UNKNOWN";}
    if (state.broken || m.losses || m.completed_evidence_losses) {health = "UNKNOWN";}
    if (health != "OK" || (m.last_snapshot && now - m.last_snapshot > 1500000000ULL)) {
      m.recovery_since = 0; m.good_snapshots = 0;
    }
    m.last_snapshot = now;
    if (health == "OK") {
      if (!m.recovery_since) {m.recovery_since = now;}
      ++m.good_snapshots;
      if (now - m.recovery_since < 2000000000ULL || m.good_snapshots < 4) {health = "UNKNOWN";}
    }
    auto message = m.value;
    message.health = health; message.work_phase = phase;
    message.snapshot_sequence = state.sequence; message.published_monotonic_ns = now;
    for (const auto & issue : m.active) {message.issues.push_back(issue.second);}
    for (const auto & issue : m.history) {message.issues.push_back(issue);}
    message.evidence_keys.push_back("diagnostic_history_dropped");
    message.evidence_values.push_back(std::to_string(m.losses));
    message.evidence_keys.push_back("in_flight_calls");
    message.evidence_values.push_back(std::to_string(m.flights.size()));
    message.evidence_keys.push_back("completed_phase_evidence_dropped");
    message.evidence_values.push_back(std::to_string(m.completed_evidence_losses));
    for (const auto & entry : m.completed_phases) {
      const auto prefix = "completed_phase/" + entry.first + "/";
      const auto & last = entry.second;
      for (const auto & item : Evidence{{"call_token", std::to_string(last.token)},
          {"completed_monotonic_ns", std::to_string(last.completed)},
          {"work_duration_ns", std::to_string(last.duration)},
          {"stage_duration_ns", std::to_string(last.stage_duration)},
          {"request_result", last.result},
          {"whole_budget_ns", std::to_string(last.whole_budget)}}) {
        message.evidence_keys.push_back(prefix + item.first);
        message.evidence_values.push_back(item.second);
      }
      for (const auto & item : last.evidence) {
        message.evidence_keys.push_back(prefix + "source/" + item.first);
        message.evidence_values.push_back(item.second);
      }
    }
    for (const auto & call : m.flights) {
      const auto prefix = "call/" + std::to_string(call.first) + "/";
      for (const auto & item : Evidence{{"phase", call.second.phase},
          {"task_started_ns", std::to_string(call.second.started)},
          {"stage_progressed_ns", std::to_string(call.second.progressed)},
          {"progress_sequence", std::to_string(call.second.progress_sequence)},
          {"stage_budget_ns", std::to_string(call.second.budget)},
          {"whole_budget_ns", std::to_string(call.second.whole_budget)}}) {
        message.evidence_keys.push_back(prefix + item.first);
        message.evidence_values.push_back(item.second);
      }
    }
    if (state.broken) {message.limitations.push_back("诊断内部异常；重启前UNKNOWN");}
    if (m.losses) {message.limitations.push_back("诊断历史已丢弃；完整性不可确认");}
    if (m.completed_evidence_losses) {
      message.limitations.push_back("分阶段完成证据超过观测容量；保留的旧完成记录不能代替缺失记录");
    }
    result.push_back(std::move(message));
  }
  return result;
}
Source::Source(std::shared_ptr<State> state): state_(std::move(state)) {}
std::shared_ptr<Source> Source::create(rclcpp::Node & node, const std::string & process,
                                     const std::vector<ModuleSpec> & specs) noexcept {
  try {
    auto state = std::make_shared<State>();
    state->instance = line("/proc/sys/kernel/random/uuid");
    if (state->instance.empty()) {return nullptr;}
    const auto boot = line("/proc/sys/kernel/random/boot_id");
    const auto stat = line("/proc/self/stat");
    const auto end = stat.rfind(')');
    if (boot.empty() || end == std::string::npos) {return nullptr;}
    std::istringstream fields(stat.substr(end+2)); std::string token;
    for (int i=0; i<20; ++i) {if (!(fields >> token)) {return nullptr;}}
    const uint64_t started = std::stoull(token);
    const auto epoch_raw = env("ET7_SOURCE_SCENE_EPOCH");
    const uint64_t epoch = epoch_raw.empty() ? 0 : std::stoull(epoch_raw);
    for (const auto & spec : specs) {
      if (!std::isfinite(spec.cyclic_timeout_seconds) || spec.cyclic_timeout_seconds < 0 ||
          spec.cyclic_timeout_seconds > 86400 || state->modules.count(spec.id)) {return nullptr;}
      Module m;
      auto & h = m.value;
      h.schema_version = 1; h.session_id = env("ET7_SOURCE_SESSION_ID");
      h.authority_instance = env("ET7_SOURCE_AUTHORITY_INSTANCE");
      h.operation_id = env("ET7_SOURCE_OPERATION_ID"); h.launch_id = env("ET7_SOURCE_LAUNCH_ID");
      h.scene_epoch = epoch; h.process_id = getpid(); h.process_start_ticks = started;
      h.host_boot_id = boot; h.source_instance_id = state->instance;
      h.process_module = process; h.module_id = spec.id;
      h.health = "UNKNOWN"; h.work_phase = "WAITING_SOURCE_WORK";
      h.threshold_version = "ET7-20261027-APPROVED-CPP-WORK-1";
      h.capabilities = {"actual_callback_entry_exit", "independent_heartbeat", "processing_progress"};
      h.limitations = {"业务请求精确配对能力未扩展；启动epoch来自实际launch配置"};
      if (!spec.cyclic_timeout_seconds) {
        h.limitations.push_back("事件驱动模块仅观测已进入回调的进展；未进入调用的服务响应需消费者超时证据");
      }
      m.cyclic_budget = static_cast<uint64_t>(spec.cyclic_timeout_seconds * 1e9);
      state->modules.emplace(spec.id, std::move(m));
    }
    state->publisher = node.create_publisher<Health>("/diagnostics/module_health", rclcpp::QoS(100).reliable());
    auto source = std::shared_ptr<Source>(new Source(state));
    state->worker = std::thread([state]() {
      while (true) {
        {std::unique_lock<std::mutex> lock(state->mutex);
         if (state->wake.wait_for(lock, std::chrono::milliseconds(500), [&]{return state->stop;})) {break;}}
        try {for (const auto & message : snapshots(*state)) {state->publisher->publish(message);}}
        catch (...) {state->broken = true;}
      }
      {std::lock_guard<std::mutex> lock(state->mutex); state->finished = true;}
      state->done.notify_all();
    });
    return source;
  } catch (...) {return nullptr;}
}
Source::~Source() {
  auto state = state_;
  bool finished = false;
  {std::unique_lock<std::mutex> lock(state->mutex);
   state->stop = true; state->wake.notify_all();
   finished = state->done.wait_for(lock, std::chrono::milliseconds(300), [&]{return state->finished;});}
  if (state->worker.joinable()) {
    if (finished) {state->worker.join();} else {state->worker.detach();}
  }
}
uint64_t Source::begin(const std::string & id, const std::string & phase, double budget, bool input) noexcept {
  return begin(id, phase, budget, input, 0.0);
}
uint64_t Source::begin(const std::string & id, const std::string & phase, double budget, bool input,
                       double whole_budget) noexcept {
  try {
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!std::isfinite(budget) || budget < 0 || budget > 86400) {state_->broken = true; return 0;}
    if (!std::isfinite(whole_budget) || whole_budget < 0 || whole_budget > 86400) {state_->broken = true; return 0;}
    auto & m = state_->modules.at(id); const auto now = now_ns();
    if (m.flights.size() >= 256) {state_->broken = true; return 0;}
    const auto token = ++m.value.work_started_sequence;
    m.value.work_started_monotonic_ns = now;
    if (input) {++m.value.input_sequence;}
    m.flights.emplace(token, Flight{phase, now, static_cast<uint64_t>(budget * 1e9), input, now,
                                   1, static_cast<uint64_t>(whole_budget * 1e9)});
    return token;
  } catch (...) {state_->broken = true; return 0;}
}
void Source::phase(const std::string & id, uint64_t token, const std::string & phase,
                   double budget) noexcept {
  try {
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!std::isfinite(budget) || budget < 0 || budget > 86400) {state_->broken = true; return;}
    auto & m = state_->modules.at(id);
    auto & call = m.flights.at(token);
    const auto now = now_ns();
    const auto elapsed = now - call.progressed;
    if (call.budget && elapsed > call.budget) {
      completed_event(*state_, m, token, call.phase, "HEALTH", "WORK_BUDGET_EXCEEDED",
        "真实执行线程推进时确认上一阶段超过预算", "STAGE_PROGRESSED", now, elapsed, 2);
      m.recovery_since = 0; m.good_snapshots = 0;
    }
    set_issue(*state_, m, "call/" + std::to_string(token), "HEALTH", "", "", now);
    call.phase = phase;
    call.progressed = now;
    call.budget = static_cast<uint64_t>(budget * 1e9);
    ++call.progress_sequence;
  } catch (...) {state_->broken = true;}
}
void Source::observation_failed() noexcept {state_->broken = true;}

static void update_condition(Source::State & state, Module & m, const std::string & key,
                             bool valid, const std::string & space, const std::string & code,
                             const std::string & reason, const Evidence & evidence, uint8_t severity) {
    const auto & condition_key = key;
    const bool was_active = m.active.count(condition_key);
    const auto stamp = now_ns();
    set_issue(state, m, condition_key, space, valid ? "" : code, reason, stamp, severity);
    if (!valid || was_active) {m.recovery_since = 0; m.good_snapshots = 0;}
    if (!valid) {
      auto & issue = m.active.at(condition_key);
      issue.evidence_keys = {"last_rechecked_monotonic_ns"};
      issue.evidence_values = {std::to_string(stamp)};
      for (const auto & item : evidence) {
        issue.evidence_keys.push_back(item.first); issue.evidence_values.push_back(item.second);
      }
    }
}
void Source::condition(const std::string & id, const std::string & key, bool valid,
                       const std::string & space, const std::string & code,
                       const std::string & reason, const Evidence & evidence,
                       uint8_t severity) noexcept {
  try {
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (key.empty() || space.empty() || code.empty() || (severity != 1 && severity != 2)) {
      state_->broken = true; return;
    }
    auto & m = state_->modules.at(id);
    update_condition(*state_, m, "recheck/" + key, valid, space, code, reason, evidence, severity);
  } catch (...) {state_->broken = true;}
}
void Source::call_condition(const std::string & id, uint64_t token, const std::string & key,
                            bool valid, const std::string & space, const std::string & code,
                            const std::string & reason, const Evidence & evidence, uint8_t severity) noexcept {
  try {
    std::lock_guard<std::mutex> lock(state_->mutex);
    auto & m = state_->modules.at(id);
    if (!m.flights.count(token) || key.empty() || space.empty() || code.empty() ||
        (severity != 1 && severity != 2)) {state_->broken = true; return;}
    update_condition(*state_, m, "call_recheck/" + std::to_string(token) + "/" + key,
                     valid, space, code, reason, evidence, severity);
  } catch (...) {state_->broken = true;}
}
void Source::finish(const std::string & id, uint64_t token, const std::string & health,
                    const std::string & result, const std::string & space, const std::string & code,
                    const std::string & reason, const Evidence & evidence, bool output,
                    const std::string & condition) noexcept {
  try {
    std::lock_guard<std::mutex> lock(state_->mutex);
    auto & m = state_->modules.at(id); auto found = m.flights.find(token);
    if (found == m.flights.end()) {state_->broken = true; return;}
    const auto now = now_ns(); const auto phase = found->second.phase;
    const auto duration = now - found->second.started;
    const auto stage_duration = now - found->second.progressed;
    const bool overrun = found->second.budget && stage_duration > found->second.budget;
    const bool whole_overrun = found->second.whole_budget && duration > found->second.whole_budget;
    if (overrun || whole_overrun || health != "OK" || (m.cyclic_budget && m.value.work_completed_sequence &&
        now - m.value.work_completed_monotonic_ns > m.cyclic_budget)) {
      m.recovery_since = 0; m.good_snapshots = 0;
    }
    m.value.evidence_keys = {"last_work_duration_ns", "last_stage_duration_ns", "stage_progress_sequence"};
    m.value.evidence_values = {std::to_string(duration), std::to_string(stage_duration),
                              std::to_string(found->second.progress_sequence)};
    for (const auto & item : evidence) {m.value.evidence_keys.push_back(item.first); m.value.evidence_values.push_back(item.second);}
    // Bound only this diagnostic cache. Overflow does not change original work
    // or its result; it makes observation incompleteness explicit until restart.
    size_t evidence_bytes = 0;
    bool fits = phase.size() <= 128 && result.size() <= 128 && evidence.size() <= 32 &&
        (m.completed_phases.count(phase) || m.completed_phases.size() < 16);
    if (fits) {
      for (const auto & item : evidence) {
        if (item.first.size() > 8192 - evidence_bytes) {fits = false; break;}
        evidence_bytes += item.first.size();
        if (item.second.size() > 8192 - evidence_bytes) {fits = false; break;}
        evidence_bytes += item.second.size();
      }
    }
    if (fits) {
      m.completed_phases.insert_or_assign(phase,
        CompletedObservation{token, now, duration, stage_duration, result, evidence, found->second.whole_budget});
    } else {++m.completed_evidence_losses;}
    if (!code.empty() && found->second.input) {
      completed_event(*state_, m, token, phase, space, code, reason, result, now, duration,
                      health == "FAULT" ? 2 : 1, evidence);
    }
    if (overrun) {
      completed_event(*state_, m, token, phase, "HEALTH", "WORK_BUDGET_EXCEEDED",
                      "结束点确认本次真实阶段超过预算", result, now, stage_duration, 2, evidence);
    }
    if (whole_overrun) {
      completed_event(*state_, m, token, "WHOLE_WORK/" + phase, "HEALTH", "WORK_BUDGET_EXCEEDED",
                      "结束点确认整次调用超过不可重置预算", result, now, duration, 2,
                      {{"whole_budget_ns", std::to_string(found->second.whole_budget)}});
    }
    // Completion ends only this call's progress fault; request failure remains history.
    set_issue(*state_, m, "call/" + std::to_string(token), "HEALTH", "", "", now);
    set_issue(*state_, m, "whole_call/" + std::to_string(token), "HEALTH", "", "", now);
    const auto condition_prefix = "call_recheck/" + std::to_string(token) + "/";
    for (auto it = m.active.begin(); it != m.active.end();) {
      if (it->first.compare(0, condition_prefix.size(), condition_prefix) != 0) {++it; continue;}
      auto ended = it->second; ended.active = false;
      ended.evidence_keys.push_back("work_ended_monotonic_ns");
      ended.evidence_values.push_back(std::to_string(now));
      ended.recovery_condition = "原调用已结束，该调用输入不再需要；不证明依赖恢复";
      retain(m, std::move(ended));
      it = m.active.erase(it);
    }
    m.flights.erase(found); m.value.work_phase = "IDLE";
    ++m.value.work_completed_sequence; m.value.work_completed_monotonic_ns = now;
    if (output) {++m.value.output_sequence;}
    m.value.request_result = result;
    m.candidate = (health == "FAULT" && code.empty()) ? "UNKNOWN" : health;
    if (health != "OK" && health != "DEGRADED" && health != "FAULT" && health != "UNKNOWN") {
      m.candidate = "UNKNOWN";
    }
    // Only explicit, actually rechecked conditions may clear persistent faults.
    if (!condition.empty() && (health == "OK" || !code.empty())) {
      set_issue(*state_, m, condition, space, health == "OK" ? "" : code,
                reason, now, health == "FAULT" ? 2 : 1);
    }
  } catch (...) {state_->broken = true;}
}
void Source::related_gid(const rmw_gid_t & gid) noexcept {
  try {
    std::ostringstream out; out << std::hex << std::setfill('0');
    for (auto c : gid.data) {out << std::setw(2) << static_cast<unsigned>(c);}
    std::lock_guard<std::mutex> lock(state_->mutex);
    for (auto & entry : state_->modules) {entry.second.value.related_publisher_gid = out.str();}
  } catch (...) {state_->broken = true;}
}
Work::Work(std::shared_ptr<Source> source, const std::string & module,
           const std::string & phase, double budget, bool input) noexcept
  : Work(std::move(source), module, phase, budget, input, 0.0) {}
Work::Work(std::shared_ptr<Source> source, const std::string & module,
           const std::string & phase, double budget, bool input, double whole_budget) noexcept : source_(std::move(source)) {
  try {exceptions_at_start_ = std::uncaught_exceptions(); module_ = module; if (source_) {token_ = source_->begin(module, phase, budget, input, whole_budget);}}
  catch (...) {source_.reset();}
}
Work::~Work() noexcept {
  if (!completed_ && source_ && token_) {
    const bool exception = std::uncaught_exceptions() > exceptions_at_start_;
    source_->finish(module_, token_, exception ? "FAULT" : "UNKNOWN",
                    exception ? "EXCEPTION_PROPAGATING" : "UNCLASSIFIED_RETURN",
                    "HEALTH", exception ? "SOURCE_EXCEPTION" : "",
                    exception ? "原工作异常继续传播；诊断不吞异常" : "返回分支尚未建立判定");
  }
}
void Work::observation_failed() noexcept {
  if (source_) {source_->observation_failed();}
}
void Work::phase(const std::string & phase, double budget) noexcept {
  if (!completed_ && source_ && token_) {source_->phase(module_, token_, phase, budget);}
}
void Work::condition(const std::string & key, bool valid, const std::string & space,
                     const std::string & code, const std::string & reason,
                     const Evidence & evidence, uint8_t severity) noexcept {
  if (!completed_ && source_ && token_) {
    source_->condition(module_, key, valid, space, code, reason, evidence, severity);
  }
}
void Work::call_condition(const std::string & key, bool valid, const std::string & space,
                          const std::string & code, const std::string & reason,
                          const Evidence & evidence, uint8_t severity) noexcept {
  if (!completed_ && source_ && token_) {
    source_->call_condition(module_, token_, key, valid, space, code, reason, evidence, severity);
  }
}
void Work::complete(const std::string & health, const std::string & result, const std::string & space,
                    const std::string & code, const std::string & reason, const Evidence & evidence,
                    bool output, const std::string & condition) noexcept {
  if (!completed_ && source_ && token_) {source_->finish(module_, token_, health, result, space, code, reason, evidence, output, condition);}
  completed_ = true;
}
}
