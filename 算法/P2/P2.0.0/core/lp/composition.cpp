#include <p2/composition.hpp>
#include "path_detail.hpp"
#include <algorithm>
#include <cmath>
#include <limits>

namespace p2::product {
namespace {
Check no(std::string why) { return {false,std::move(why)}; }
bool same_config(const MotionConfig& a,const MotionConfig& b) {
    const auto fields=[](const MotionConfig& c) {
        return std::tie(c.step_m,c.cruise_mps,c.max_accel,c.lateral_accel,c.response_s,
            c.max_jerk,c.goal_tolerance_m,c.lateral_moderate,c.lateral_severe,c.heading_moderate,
            c.heading_severe,c.pass,c.style,c.slow_ns,c.efficient_slow_ns,c.standstill_ns,
            c.speed_advantage_mps,c.slow_mps,c.lane_change_m,c.weights,c.max_points,c.max_candidates,
            c.protection.side,c.protection.front,c.protection.rear,c.protection.exit_ns);
    };
    const auto& x=a.protection.additional;
    const auto& y=b.protection.additional;
    return fields(a)==fields(b) && std::equal(x.begin(),x.end(),y.begin(),y.end(),
        [](const ProtectionShape& p,const ProtectionShape& q) {
            return p.section==q.section && p.kind==q.kind && p.zone==q.zone && p.cap==q.cap &&
                std::equal(p.polygon.begin(),p.polygon.end(),q.polygon.begin(),q.polygon.end(),
                    [](const Pose& g,const Pose& h) {return g.x==h.x && g.y==h.y && g.yaw==h.yaw;});
        });
}
bool digest(const std::string& s) {
    return s.size()==64 && std::all_of(s.begin(),s.end(),[](char c) {
        return (c>='0' && c<='9') || (c>='a' && c<='f');
    });
}
Check package(const PackageIdentity& expected,const PackageIdentity& found,
              const std::string& registration,const std::string& version) {
    if (expected.registration!=registration || found.registration!=registration)
        return no("registration_mismatch/"+registration);
    if (expected.version!=version || found.version!=version) return no("release_mismatch/"+registration);
    if (!digest(found.build_sha256) || expected.build_sha256!=found.build_sha256)
        return no("build_mismatch/"+registration);
    if (!digest(found.parameters_sha256) || expected.parameters_sha256!=found.parameters_sha256)
        return no("parameters_mismatch/"+registration);
    return {true,{}};
}
Check plugin(const PluginIdentity& expected,const PluginIdentity& found,const std::string& api) {
    if (found.id.empty() || expected.id!=found.id) return no("plugin_id_mismatch/"+api);
    if (expected.api!=api || found.api!=api) return no("plugin_interface_mismatch/"+api);
    if (found.version.empty() || expected.version!=found.version) return no("plugin_version_mismatch/"+api);
    if (!digest(found.build_sha256) || expected.build_sha256!=found.build_sha256)
        return no("plugin_build_mismatch/"+api);
    if (found.parameters.empty() || expected.parameters!=found.parameters ||
        !digest(found.parameters_sha256) || expected.parameters_sha256!=found.parameters_sha256)
        return no("plugin_parameters_mismatch/"+api);
    return {true,{}};
}
Check base(const Composition& expected,const Composition& actual) {
    if (auto ok=package(expected.planner,actual.planner,"P2Product_Planning","P2.0.0");!ok.ok) return ok;
    if (auto ok=package(expected.controller,actual.controller,"C1_Control","C1.0.0");!ok.ok) return ok;
    // Only the native behavior and path are linked into this host.
    if (actual.behavior.id!="p2.motion.v1" || actual.path.id!="offset.v1" ||
        actual.speed.id!="envelope.v1") return no("native_pipeline_mismatch");
    if (auto ok=plugin(expected.behavior,actual.behavior,"p2.behavior/1");!ok.ok) return ok;
    return plugin(expected.path,actual.path,"p2.path/1");
}
Check speed(const PluginIdentity& expected,const PluginIdentity& native,const SpeedPlugin* loaded) {
    if (loaded && (loaded->identity()!=expected.id || expected.id==native.id))
        return no("speed_instance_mismatch");
    return plugin(expected,loaded?loaded->resolved():native,"p2.speed/1");
}
Check open(const Composition& wanted,const RuntimeBinding& live,const MotionRuntime& runtime,
           std::unique_ptr<SpeedPlugin>& loaded) {
    if (auto ok=base(wanted,live.installed);!ok.ok) return ok;
    if (wanted.speed.id!=live.installed.speed.id) {
        if (wanted.speed.id.empty()) return no("missing_speed_identity");
        loaded=runtime.open_speed(wanted.speed.id);
        if (!loaded) return no("speed_not_installed");
    }
    return speed(wanted.speed,live.installed.speed,loaded.get());
}
bool same_deployment(const RunningComposition& b,const RuntimeBinding& live) {
    return b.planner_instance==live.planner_instance &&
           b.controller_instance==live.controller_instance && base(b.actual,live.installed).ok;
}
bool next_scope(const Context& c,const Context& target) {
    if (!valid(target) || c.ego!=target.ego || c.task!=target.task || c.epoch!=target.epoch ||
        target.composition!=c.composition+1 || target.vehicle!=c.vehicle) return false;
    auto next=c; ++next.composition;
    return next==target || target.stage==c.stage+1;
}
Check stopped(const World& w,const RuntimeBinding& live,const std::string& id,const StopProof* proof) {
    if (!proof || !space::measured_stop(w) || w.ego.speed>.005 ||
        proof->abs_speed!=w.ego.speed || !live.control.stopped ||
        proof->origin.instance!=w.control->header.instance || proof->origin.sequence!=w.control->header.sequence ||
        proof->origin.source_ns!=space::nanos(w.control->header.stamp_ms) ||
        proof->origin.deadline_ns>space::nanos(w.control->header.expires_ms) ||
        w.control->header.source!="c1") return no("stopped_handover_required");
    return stop_verified(*proof,w.permission.context,w.now_ns,w.permission.grant,id,scene_second,.005);
}
MotionSelection select(const SpeedPlugin* plugin,ComputeBudget budget) {
    MotionSelection selection;
    selection.speed=plugin;
    selection.monotonic_ns=budget.monotonic_ns;
    selection.deadline_ns=budget.deadline_ns;
    return selection;
}
}
namespace {
class Capped final : public SpeedPlugin {
    PluginIdentity identity_;
    bool initialized_{};
public:
    explicit Capped(PluginIdentity p):identity_(std::move(p)) {}
    PluginIdentity resolved() const override {return identity_;}
    std::string identity() const override {return "envelope.capped.v1";}
    Check supports(const World& w,const Constraints& ld) const override {
        if (w.direction!=1 || !w.profile || !c1_capability(*w.profile,false,false,false).ok ||
            w.route.samples.empty() || !w.observations.objects.empty() || !ld.objects.empty() ||
            !w.tracks.empty() || !w.zones.empty() || w.occlusion || w.grid || w.negotiation ||
            !ld.passages.empty() || w.allow_overtake || w.allow_opposing ||
            std::any_of(w.route.samples.begin(),w.route.samples.end(),[&](const auto& q) {
                return std::abs(wrap(q.pose.yaw-w.route.samples.front().pose.yaw))>1.e-6;
            }))
            return no("capped_speed_requires_clear_straight_approach");
        return {true,{}};
    }
    Check initialize(const World& w,const Constraints& ld) override {
        auto status=supports(w,ld);
        initialized_=status.ok;
        return status;
    }
    Check solve(const MotionProblem& problem,const std::vector<Pose>& path,
                std::vector<TimedPoint>& points) const override {
        if (!initialized_ || path.empty() || problem.intent!=Intent::Keep ||
            !supports(problem.world,problem.constraints).ok ||
            std::any_of(path.begin(),path.end(),[&](const Pose& p) {
                return std::abs(wrap(p.yaw-path.front().yaw))>1.e-6;
            })) return no("capped_speed_out_of_domain");
        auto limited=problem;
        limited.cap=std::min(problem.cap,capped_speed_mps);
        return motion_detail::speed_profile(limited,{},path,points);
    }
};
}
std::unique_ptr<SpeedPlugin> make_capped_speed(const PluginIdentity& identity) {
    if (identity.id!="envelope.capped.v1" || identity.api!="p2.speed/1" || identity.version!="1" ||
        !digest(identity.build_sha256) || !digest(identity.parameters_sha256) ||
        identity.parameters.empty()) return {};
    return std::make_unique<Capped>(identity);
}

Check reproduction(const CompositionTrace& archived,const MotionRuntime& runtime) {
    if (!archived.status.ok || !archived.active || archived.trial ||
        (archived.state!=SwitchState::Activated && archived.state!=SwitchState::Continued))
        return no("no_executed_composition");
    const auto& recorded=*archived.active;
    if (!valid(archived.context) || recorded.context!=archived.context || !recorded.instance ||
        recorded.planner_instance.empty() || recorded.controller_instance.empty() ||
        !archived.grant || !archived.cycle || !archived.observation || archived.stamp_ns<0 ||
        ((!archived.path_used.empty() || !archived.speed_used.empty() ||
          archived.state==SwitchState::Activated) &&
         (archived.path_used!=recorded.actual.path.id || archived.speed_used!=recorded.actual.speed.id)))
        return no("inconsistent_recording");
    try {
        std::unique_ptr<SpeedPlugin> speed;
        const auto live=runtime.observe();
        if (!same_config(recorded.motion,live.motion)) return no("resolved_motion_parameters_changed");
        return open(recorded.actual,live,runtime,speed);
    } catch (...) { return no("installation_unavailable"); }
}

MotionHost::MotionHost(const MotionRuntime& runtime,const Orders& orders,MotionConfig config,
                       MotionEndpoint* endpoint,Revision generation)
    :runtime_(runtime),orders_(orders),config_(std::move(config)),motion_(config_),
     endpoint_(endpoint),generation_(generation) {}

CompositionTrace MotionHost::begin(const World& w) const {
    CompositionTrace t;
    t.context=w.permission.context; t.grant=w.permission.grant;
    t.stamp_ns=w.now_ns; t.cycle=w.ego.header.sequence;
    t.observation=w.observations.header.sequence;
    if (w.profile) t.vehicle=w.profile->model;
    if (orders_.step()) t.action=orders_.step()->id;
    if (active_) t.previous=active_->binding;
    return t;
}
Check MotionHost::guard(const RuntimeBinding& live,const World& w,const Constraints& ld,ComputeBudget b) {
    const auto& c=w.permission.context;
    if (retired_) return no("retired_deployment");
    if (!authentic(live.authority,c,w.now_ns,"nav").ok || live.planner_instance.empty() ||
        live.controller_instance.empty() || live.grant!=w.permission.grant ||
        !live.grant || w.now_ns<last_time_ || live.grant<last_grant_ ||
        orders_.context()!=c) return no("authority_changed");
    // An observed process replacement is a new host. Restoring the old
    // label or flipping automatic mode back on cannot restore its authority.
    if (active_ && (!same_deployment(active_->binding,live) ||
        live.authority.instance!=active_->request.origin.instance)) {
        retired_=true;
        return no("deployment_changed");
    }
    // A committed route can be held closed while NAV awaits a user's
    // decision. This permits only a fresh, independently checked zero
    // trajectory under the existing grant, never a trial or new motion.
    const bool retained_stop=active_ && live.prior && live.control.stopped &&
        live.control.grant==live.grant && !live.control.at_goal &&
        w.ego.speed==0. && space::measured_stop(w);
    if (!live.automatic || !w.permission.move || w.permission.phase!=Phase::Running ||
        (w.stop_requested && !retained_stop) || orders_.paused()) {
        revoked_through_=std::max(revoked_through_,live.grant);
        return no("authority_revoked");
    }
    if (live.grant<=revoked_through_) return no("fresh_grant_required");
    const auto now=b.monotonic_ns ? b.monotonic_ns() : -1;
    if (now<0 || now>=b.deadline_ns) return no("budget_expired");
    if (!same_config(config_,live.motion)) return no("resolved_motion_parameters_changed");
    const auto& receipt=live.control;
    const auto& h=receipt.header;
    if (live.prior) {
        if (auto ok=control_link(w,receipt,*live.prior); !ok.ok) return ok;
    } else if (!w.control || !receipt.accepted || receipt.grant!=live.grant || h.source!="c1" ||
        !space::live(w,h) || !space::live(w,w.control->header) || !w.control->measured ||
        h.instance!=w.control->header.instance || w.control->header.source!=h.source ||
        h.sequence!=w.control->header.sequence || h.stamp_ms!=w.control->header.stamp_ms ||
        h.expires_ms!=w.control->header.expires_ms || receipt.grant!=w.control->grant ||
        receipt.stopped!=w.control->stopped || (receipt.stopped && w.ego.speed>.005))
        return no("unverified_control");
    if (!orders_.ready_for_motion() || orders_.step()->kind!=StepType::Navigate ||
        orders_.step()->reverse || orders_.current()->deadline_ns<=w.now_ns) return no("stage_not_authorized");
    if (!w.profile || !w.body) return no("body_evidence_required");
    if (auto ok=c1_capability(*w.profile,w.direction!=1,false,false);!ok.ok) return ok;
    if (auto ok=motion_detail::problem(w,ld,config_);!ok.ok) return ok;
    return {true,{}};
}
Check MotionHost::solved(const Slot& slot,const World& w,const Constraints& ld,
                        const MotionResult& result,bool required) const {
    if (!result.accepted || result.result!=PlanStatus::Success || result.request_stop ||
        result.safety==MotionSafety::EmergencyStop || result.safety==MotionSafety::MinimalRiskStop)
        return no(result.reason.empty()?"solver_failed":result.reason);
    if (w.stop_requested && (required || result.state!=MotionState::Holding ||
            result.trajectory.behavior!=Behavior::Stop || !result.path_algorithm.empty() ||
            !result.speed_algorithm.empty() || result.trajectory.points.empty() ||
            std::any_of(result.trajectory.points.begin(),result.trajectory.points.end(),
                        [](const Point& p){return p.speed!=0.;})))
        return no("nonstationary_during_hold");
    const auto& expected=slot.binding.actual;
    // A genuine stationary hold may bypass the path and speed solvers.
    // Never count that as a successful trial of either plugin.
    if (!required && result.state==MotionState::Holding &&
        result.path_algorithm.empty() && result.speed_algorithm.empty())
        return inspect(w,ld,result,config_);
    if (result.path_algorithm!=expected.path.id || result.speed_algorithm!=expected.speed.id ||
        result.solver!=SolverRoute::Separate || !result.solver_algorithm.empty())
        return no("solver_not_exercised_or_mismatched");
    return inspect(w,ld,result,config_);
}

CompositionTrace MotionHost::prepare(const World& w,const Constraints& ld,const SwitchRequest& req,
                                     ComputeBudget budget,const StopProof* proof) {
    return prepare_impl(w,ld,req,budget,proof,false);
}

CompositionTrace MotionHost::prepare_resume(const World& w,const Constraints& ld,const SwitchRequest& req,
                                            ComputeBudget budget) {
    return prepare_impl(w,ld,req,budget,nullptr,true);
}

Check MotionHost::resume_gate(const RuntimeBinding& live,const World& w,const SwitchRequest& req) const {
    // The immutable Context identifies the whole installed strategy. Only
    // LP's internal instance advances here. A multi-module change must use
    // the separate NEXT context and NAV commit path.
    const auto& auth=live.authority;
    if (!active_ || !live.prior || !same_deployment(active_->binding,live) ||
        active_->binding.context!=w.permission.context || req.target!=w.permission.context ||
        req.reason!="speed_on_resume" || req.stop_id!="supervisor:lp_speed_handover" ||
        req.requested.speed.id==active_->binding.actual.speed.id ||
        req.origin.sequence!=auth.sequence || req.origin.source_ns!=auth.source_ns ||
        req.origin.deadline_ns!=auth.deadline_ns || auth.source_ns!=w.now_ns ||
        auth.sequence!=w.ego.header.sequence || active_->grant>=live.control.grant ||
        live.prior->permission.phase!=Phase::Held || live.prior->permission.move ||
        live.prior->permission.reason!="pause_confirmed" ||
        w.permission.reason!="resumed" || w.permission.grant!=live.control.grant+1 ||
        !live.control.stopped || live.control.at_goal || live.prior->stationary_ns<scene_second ||
        w.ego.speed>.005 || w.stop_requested || !control_link(w,live.control,*live.prior).ok)
        return no("speed_handover_not_confirmed");
    return {true,{}};
}

CompositionTrace MotionHost::prepare_impl(const World& w,const Constraints& ld,const SwitchRequest& req,
                                           ComputeBudget budget,const StopProof* proof,bool resumed) {
    auto t=begin(w);
    t.request=req;
    const auto reject=[&](Check status) {
        t.status=std::move(status);
        return t;
    };
    try {
        const auto live=runtime_.observe();
        if (auto ok=guard(live,w,ld,budget);!ok.ok) return reject(ok);
        if (w.stop_requested) return reject(no("authority_revoked"));
        if (candidate_ && (w.now_ns>=candidate_->request.origin.deadline_ns ||
            candidate_->grant!=live.grant || !same_deployment(candidate_->binding,live))) candidate_.reset();
        if (candidate_) return reject(no("handover_pending"));
        if (!authentic(req.origin,t.context,w.now_ns,"nav").ok ||
            req.origin.instance!=live.authority.instance || req.reason.empty() ||
            req.origin.sequence<=request_sequence_) return reject(no("invalid_switch_request"));
        request_sequence_=req.origin.sequence;
        if (scope_ && *scope_!=t.context) return reject(no("uncommitted_context"));
        if (resumed) {
            if (ld.stop || w.ego.header.sequence<=last_sequence_ ||
                live.control.header.sequence<=last_control_) return reject(no("invalid_resume_input"));
            if (auto ok=resume_gate(live,w,req);!ok.ok) return reject(ok);
        } else if (active_) {
            if (!same_deployment(active_->binding,live) || !next_scope(t.context,req.target))
                return reject(no("wrong_switch_scope"));
            if (auto ok=stopped(w,live,req.stop_id,proof);!ok.ok) return reject(ok);
        } else if (req.target!=t.context || (!live.control.stopped &&
            !(live.prior && initial_dispatch(w,*live.prior)))) return reject(no("invalid_startup"));
        Slot slot;
        if (auto ok=open(req.requested,live,runtime_,slot.plugin);!ok.ok) return reject(ok);
        auto actual=live.installed;
        if (slot.plugin) actual.speed=slot.plugin->resolved();
        slot.binding={req.target,std::move(actual),live.planner_instance,live.controller_instance,++generation_,config_};
        slot.resumed=resumed;
        slot.request=req;
        slot.grant=live.grant;
        t.candidate=slot.binding;
        if (slot.plugin) {
            if (auto ok=slot.plugin->supports(w,ld);!ok.ok) return reject(ok);
            if (auto ok=slot.plugin->initialize(w,ld);!ok.ok) return reject(ok);
        }
        // Separate planner state, no publication port, no reuse of active solver state.
        Motion preview(config_);
        t.trial=true;
        const auto trial=endpoint_ ? endpoint_->compute(w,ld,slot.binding,budget,true)
                                   : preview.plan(w,ld,select(slot.plugin.get(),budget));
        t.path_used=trial.path_algorithm;
        t.speed_used=trial.speed_algorithm;
        if (auto ok=solved(slot,w,ld,trial,true);!ok.ok) return reject(ok);
        if (resumed && slot.plugin) {
            // Never promote mutable trial state. Even a valid trial can
            // fail while opening the execution instance; no revocation of
            // the previous instance has happened at this point.
            std::unique_ptr<SpeedPlugin> execution;
            if (auto ok=open(req.requested,live,runtime_,execution);!ok.ok) return reject(ok);
            if (!execution) return reject(no("candidate_execution_missing"));
            if (auto ok=execution->supports(w,ld);!ok.ok) return reject(ok);
            if (auto ok=runtime_.initialize_execution(*execution,w,ld);!ok.ok) return reject(ok);
            slot.plugin=std::move(execution);
        }
        const auto after=runtime_.observe();
        if (auto ok=guard(after,w,ld,budget);!ok.ok) return reject(ok);
        if (resumed) {
            if (auto ok=resume_gate(after,w,req);!ok.ok) return reject(ok);
        }
        if (!same_deployment(slot.binding,after) || after.authority.instance!=req.origin.instance)
            return reject(no("changed_during_trial"));
        if (auto ok=speed(req.requested.speed,after.installed.speed,slot.plugin.get());!ok.ok) return reject(ok);
        if (budget.monotonic_ns()>=budget.deadline_ns) return reject(no("budget_expired"));
        candidate_=std::move(slot);
        scope_=t.context;
        last_time_=w.now_ns;
        last_grant_=live.grant;
        t.state=SwitchState::Prepared;
        t.status={true,{}};
        return t;
    } catch (...) { return reject(no("preparation_exception")); }
}

CompositionTrace MotionHost::reassess(const World& w,const Constraints& ld,ComputeBudget budget,
                                       MotionResult& result) const {
    auto t=begin(w);
    const auto reject=[&](Check why) { t.status=std::move(why); return t; };
    try {
        const auto live=runtime_.observe();
        if (!active_ || retired_ || candidate_ || !live.prior ||
            active_->binding.context!=w.permission.context || !same_deployment(active_->binding,live) ||
            live.prior->permission.phase!=Phase::Held || !live.control.stopped ||
            !control_link(w,live.control,*live.prior).ok || w.stop_requested ||
            w.ego.speed>.005 || !w.body || !w.profile || !same_config(config_,live.motion) ||
            !budget.monotonic_ns || budget.monotonic_ns()>=budget.deadline_ns ||
            w.now_ns<=last_time_ || w.ego.header.sequence<=last_sequence_ ||
            live.control.header.sequence<=last_control_ || w.permission.grant<=last_grant_)
            return reject(no("reassessment_not_current"));
        std::unique_ptr<SpeedPlugin> temp;
        if (auto ok=open(active_->binding.actual,live,runtime_,temp); !ok.ok) return reject(ok);
        if (temp) {
            if (auto ok=temp->supports(w,ld); !ok.ok) return reject(ok);
            if (auto ok=temp->initialize(w,ld); !ok.ok) return reject(ok);
        }
        auto copy=motion_;
        t.trial=true;
        t.candidate=active_->binding;
        auto test=endpoint_ ? endpoint_->compute(w,ld,active_->binding,budget,true)
                            : copy.plan(w,ld,select(temp.get(),budget));
        t.path_used=test.path_algorithm;
        t.speed_used=test.speed_algorithm;
        if (auto ok=solved(*active_,w,ld,test,true); !ok.ok) return reject(ok);
        if (auto ok=speed(active_->binding.actual.speed,live.installed.speed,temp.get()); !ok.ok)
            return reject(ok);
        if (budget.monotonic_ns()>=budget.deadline_ns) return reject(no("budget_expired"));
        t.status={true,{}};
        t.state=SwitchState::Prepared;
        result=std::move(test);
        return t;
    } catch (...) {return reject(no("reassessment_exception"));}
}

PlannedCycle MotionHost::run(const World& w,const Constraints& ld,ComputeBudget budget,const StopProof* proof) {
    auto t=begin(w);
    const bool activate=candidate_ && candidate_->binding.context==t.context;
    const bool switching=activate && active_.has_value();
    const bool resumed=activate && candidate_->resumed;
    const auto stop=[&](Check why) {
        // After accepting the prepared resume, never resurrect its predecessor.
        if (resumed) retired_=true;
        t.state=SwitchState::Stopped;
        t.status=std::move(why);
        return PlannedCycle{std::move(t),{}, {}};
    };
    if (!activate && (!active_ || active_->binding.context!=t.context))
        return stop(no("uncommitted_context"));
    // A NAV commit consumes this candidate once. Resubmitting a stale world
    // cannot obtain the old generation after the commit, even on failure.
    std::optional<Slot> committing;
    if (activate) {
        committing=std::move(candidate_);
        candidate_.reset();
        t.request=committing->request;
        t.candidate=committing->binding;
    }
    try {
        const auto before=runtime_.observe();
        if (auto ok=guard(before,w,ld,budget);!ok.ok) {
            candidate_.reset();
            return stop(ok);
        }
        if (switching) {
            if (resumed) {
                if (before.grant!=committing->grant || ld.stop ||
                    t.cycle!=t.request->origin.sequence || t.stamp_ns!=t.request->origin.source_ns)
                    return stop(no("stale_speed_handover"));
                if (auto ok=resume_gate(before,w,*t.request);!ok.ok) return stop(ok);
            } else if (before.grant<=committing->grant) return stop(no("handover_grant_required"));
            active_.reset();
            scope_=t.context;
            last_grant_=before.grant;
            if (!resumed) {
                if (auto ok=stopped(w,before,t.request->stop_id,proof);!ok.ok) return stop(ok);
            }
        }
        if (activate && !before.control.stopped &&
            (switching || !before.prior || !initial_dispatch(w,*before.prior)))
            return stop(no("stopped_handover_required"));
        if (activate && (w.now_ns>=t.request->origin.deadline_ns ||
            (!switching && before.grant!=committing->grant))) return stop(no("expired_handover"));
        if (t.cycle<=last_sequence_ || before.control.header.sequence<=last_control_)
            return stop(no("replayed_cycle"));
        last_control_=before.control.header.sequence;
        last_sequence_=t.cycle;
        last_time_=w.now_ns;
        last_grant_=before.grant;
        auto& slot=activate ? *committing : *active_;
        const auto verify=[&](const RuntimeBinding& live) {
            if (!same_deployment(slot.binding,live) ||
                live.authority.instance!=slot.request.origin.instance)
                return no("deployment_changed");
            if (slot.plugin) {
                if (auto ok=slot.plugin->supports(w,ld);!ok.ok) return ok;
            }
            auto ok=speed(slot.binding.actual.speed,live.installed.speed,slot.plugin.get());
            if (!ok.ok && !activate) retired_=true;
            return ok;
        };
        if (auto ok=verify(before);!ok.ok) return stop(ok);
        // Compute on this cycle, including the fallback to an old instance.
        // A candidate never contributes its trial trajectory to the output.
        auto result=endpoint_ ? endpoint_->compute(w,ld,slot.binding,budget,false)
                              : motion_.plan(w,ld,select(slot.plugin.get(),budget));
        t.path_used=result.path_algorithm;
        t.speed_used=result.speed_algorithm;
        if (auto ok=solved(slot,w,ld,result,activate);!ok.ok) {
            auto failed=stop(ok);
            if (!result.accepted) failed.failure=std::move(result);
            return failed;
        }
        const auto after=runtime_.observe();
        if (auto ok=verify(after);!ok.ok) return stop(ok);
        const auto final=runtime_.observe();
        if (auto ok=guard(final,w,ld,budget);!ok.ok) return stop(ok);
        if (!same_deployment(slot.binding,final) || final.authority.instance!=slot.request.origin.instance ||
            final.authority.sequence<before.authority.sequence ||
            final.authority.source_ns<before.authority.source_ns)
            return stop(no("late_authority"));
        if (budget.monotonic_ns()>=budget.deadline_ns) return stop(no("budget_expired"));
        if (activate) active_=std::move(committing);
        t.active=active_->binding;
        t.state=activate ? SwitchState::Activated : SwitchState::Continued;
        t.status={true,{}};
        return {std::move(t),std::move(result),{}};
    } catch (...) {
        candidate_.reset();
        return stop(no("execution_exception"));
    }
}
} // namespace p2::product
