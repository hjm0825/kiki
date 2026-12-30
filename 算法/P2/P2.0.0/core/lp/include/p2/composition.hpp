#pragma once
#include <p2/feedback.hpp>
#include <p2/orders.hpp>
#include <memory>

namespace p2::product {
// Product registration is distinct from a display label or an archive name.
struct PackageIdentity {
    std::string registration, version, build_sha256, parameters_sha256;
};
struct PluginIdentity {
    std::string id, api, version, build_sha256, parameters, parameters_sha256;
};
struct Composition {
    PackageIdentity planner, controller;
    PluginIdentity behavior, path, speed;
};
struct RuntimeBinding {
    Composition installed; // actually loaded base P/C, behavior, path and native speed
    MotionConfig motion;
    std::string planner_instance, controller_instance;
    Origin authority;
    // Keep the observed control process generation separate from the
    // compatibility header's task-scoped instance.
    Receipt control;
    Revision grant{};
    bool automatic{};
    std::optional<PriorExecution> prior;
};

// An external solver must report its own resolved parameters, even if its
// public name is unchanged. Instances belong to exactly one candidate.
class SpeedPlugin : public SpeedAlgorithm {
public:
    virtual PluginIdentity resolved() const=0;
    virtual Check supports(const World&,const Constraints&) const=0;
    virtual Check initialize(const World&,const Constraints&)=0;
};
// Optional built-in speed-only alternative. The native solver remains the
// default. This version is intentionally limited to clear straight approaches.
inline constexpr double capped_speed_mps=.6;
std::unique_ptr<SpeedPlugin> make_capped_speed(const PluginIdentity&);
class MotionRuntime {
public:
    virtual ~MotionRuntime()=default;
    // The deployment adapter reads live registrations and execution authority,
    // not the saved request. Neither interface starts a process or grants motion.
    virtual RuntimeBinding observe() const=0;
    virtual std::unique_ptr<SpeedPlugin> open_speed(const std::string& id) const=0;
    // A successful disposable trial does not initialize an execution
    // instance. Deployments may impose additional activation conditions.
    virtual Check initialize_execution(SpeedPlugin& plugin,const World& w,const Constraints& ld) const {
        return plugin.initialize(w,ld);
    }
};

struct SwitchRequest {
    Origin origin;
    Context target;
    Composition requested;
    std::string reason, stop_id;
};
struct ComputeBudget {
    SceneTime (*monotonic_ns)(){};
    SceneTime deadline_ns{};
};
struct RunningComposition {
    Context context;
    Composition actual;
    std::string planner_instance, controller_instance;
    Revision instance{};
    MotionConfig motion;
};
enum class SwitchState { Rejected, Prepared, Activated, Continued, Stopped };
struct CompositionTrace {
    SwitchState state{SwitchState::Rejected};
    Check status;
    Context context;
    SceneTime stamp_ns{};
    Revision cycle{}, observation{}, grant{};
    std::string vehicle, action;
    std::optional<RunningComposition> previous, candidate, active;
    std::optional<SwitchRequest> request;
    std::string path_used, speed_used;
    bool trial{};
};
// The host retains the real Orders and sole publication gate. Implementations
// of this optional boundary must instantiate the same solver in their own
// process, using the resolved value identity. No plugin pointer crosses IPC.
struct MotionEndpoint {
    virtual ~MotionEndpoint()=default;
    virtual MotionResult compute(const World&,const Constraints&,const RunningComposition&,
                                 ComputeBudget,bool trial)=0;
};
struct PlannedCycle {
    CompositionTrace trace;
    std::optional<MotionResult> output;
    // Transport/solver failure evidence only. Never an executable trajectory.
    std::optional<MotionResult> failure;
};

// Compares the archived identity against installed code and its parameters.
// A failure leaves the archive viewable. No approximate version is selected.
Check reproduction(const CompositionTrace& archived,const MotionRuntime&);

class MotionHost {
public:
    MotionHost(const MotionRuntime& runtime,const Orders& orders,MotionConfig config={},
               MotionEndpoint* endpoint=nullptr,Revision generation=0);
    MotionHost(const MotionHost&)=delete;
    MotionHost& operator=(const MotionHost&)=delete;
    // Preparation never returns a trajectory. A switch of an active solver
    // needs the prior C1 stop and a new composition revision committed by NAV.
    CompositionTrace prepare(const World&,const Constraints&,const SwitchRequest&,
                             ComputeBudget,const StopProof* stopped=nullptr);
    // Local speed-only transition within the same installed P/C policy.
    // Valid exclusively on the fresh NAV resume after a measured C1 hold.
    // Any accepted candidate is single-use on this exact cycle and grant.
    CompositionTrace prepare_resume(const World&,const Constraints&,const SwitchRequest&,ComputeBudget);
    // Diagnostic only. This copies active history and uses a separate
    // plugin instance, revalidating the prospective post-hold permission.
    CompositionTrace reassess(const World&,const Constraints&,ComputeBudget,MotionResult& preview) const;
    PlannedCycle run(const World&,const Constraints&,ComputeBudget,const StopProof* stopped=nullptr);
private:
    struct Slot {
        RunningComposition binding;
        SwitchRequest request;
        std::unique_ptr<SpeedPlugin> plugin;
        Revision grant{};
        bool resumed{};
    };
    const MotionRuntime& runtime_;
    const Orders& orders_;
    MotionConfig config_;
    Motion motion_;
    MotionEndpoint* endpoint_{};
    std::optional<Slot> active_, candidate_;
    Revision generation_{}, request_sequence_{}, last_sequence_{}, last_grant_{}, last_control_{};
    SceneTime last_time_{-1};
    Revision revoked_through_{};
    bool retired_{};
    std::optional<Context> scope_;
    CompositionTrace begin(const World&) const;
    CompositionTrace prepare_impl(const World&,const Constraints&,const SwitchRequest&,
                                  ComputeBudget,const StopProof*,bool resumed);
    Check resume_gate(const RuntimeBinding&,const World&,const SwitchRequest&) const;
    Check guard(const RuntimeBinding&,const World&,const Constraints&,ComputeBudget);
    Check solved(const Slot&,const World&,const Constraints&,const MotionResult&,bool required) const;
};
} // namespace p2::product
