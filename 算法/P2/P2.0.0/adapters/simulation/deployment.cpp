#include "deployment.hpp"
#include <openssl/evp.h>
#include <unistd.h>
#include <algorithm>
#include <array>
#include <fstream>
#include <memory>
#include <sstream>
#include <stdexcept>

namespace p2::simulation {
namespace {
using json=nlohmann::json;
void check(bool valid,const char* message) {
    if (!valid) throw std::invalid_argument(message);
}
class Sha256 {
    using Digest=std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)>;
    Digest state_{EVP_MD_CTX_new(),EVP_MD_CTX_free};
public:
    Sha256() {check(state_ && EVP_DigestInit_ex(state_.get(),EVP_sha256(),nullptr)==1,"sha_init");}
    void append(const char* s,std::size_t n) {
        check(EVP_DigestUpdate(state_.get(),s,n)==1,"sha_update");
    }
    std::string finish() {
        unsigned char sum[EVP_MAX_MD_SIZE]{};
        unsigned length{};
        check(EVP_DigestFinal_ex(state_.get(),sum,&length)==1 && length==32,"sha_final");
        std::string text;
        constexpr char digit[]="0123456789abcdef";
        for (unsigned i=0;i<length;++i) {
            text+=digit[sum[i]>>4]; text+=digit[sum[i]&15];
        }
        return text;
    }
};
std::string checksum(const std::string& text) {
    Sha256 h; h.append(text.data(),text.size()); return h.finish();
}
bool digest(const std::string& value) {
    return value.size()==64 && value.find_first_not_of("0123456789abcdef")==std::string::npos;
}
std::uint64_t ticks(int pid) {
    check(pid>1,"process_id_missing");
    std::ifstream input("/proc/"+std::to_string(pid)+"/stat");
    std::string stat,field;
    std::getline(input,stat);
    const auto end=stat.rfind(')');
    check(end!=std::string::npos && end+2<stat.size(),"process_missing");
    std::istringstream stream(stat.substr(end+2));
    for (int i=3;i<=22;++i) {
        check(bool(stream>>field),"process_stat");
        if (i==3) check(field!="Z" && field!="X" && field!="x","process_exited");
    }
    return std::stoull(field);
}
PackageIdentity package(const json& j,const char* name,const char* version) {
    PackageIdentity p{j.at("registration"),j.at("version"),j.at("build_sha256"),
                      j.at("parameters_sha256")};
    check(j.size()==4 && p.registration==name && p.version==version &&
          digest(p.build_sha256) && digest(p.parameters_sha256),"invalid_package_identity");
    return p;
}
json encode(const PackageIdentity& p) {
    return {{"registration",p.registration},{"version",p.version},{"build_sha256",p.build_sha256},
            {"parameters_sha256",p.parameters_sha256}};
}
json encode(const PluginIdentity& p) {
    return {{"id",p.id},{"api",p.api},{"version",p.version},{"build_sha256",p.build_sha256},
            {"parameters",p.parameters},{"parameters_sha256",p.parameters_sha256}};
}
json parameters(const MotionConfig& p) {
    const auto& q=p.protection;
    check(q.additional.empty(),"unexpected_nondefault_protection");
    return {{"step_m",p.step_m},{"cruise_mps",p.cruise_mps},{"max_accel",p.max_accel},
            {"lateral_accel",p.lateral_accel},{"response_s",p.response_s},{"max_jerk",p.max_jerk},
            {"goal_tolerance_m",p.goal_tolerance_m},{"lateral_moderate",p.lateral_moderate},
            {"lateral_severe",p.lateral_severe},{"heading_moderate",p.heading_moderate},
            {"heading_severe",p.heading_severe},{"pass",int(p.pass)},{"style",int(p.style)},
            {"slow_ns",p.slow_ns},{"efficient_slow_ns",p.efficient_slow_ns},
            {"standstill_ns",p.standstill_ns},{"speed_advantage_mps",p.speed_advantage_mps},
            {"slow_mps",p.slow_mps},{"lane_change_m",p.lane_change_m},{"weights",p.weights},
            {"max_points",p.max_points},{"max_candidates",p.max_candidates},
            {"protection",{{"side",q.side},{"front",q.front},{"rear",q.rear},
                {"exit_ns",q.exit_ns},{"additional",json::array()}}}};
}
}
std::string executable_sha256() {
    Sha256 hash;
    std::ifstream input("/proc/self/exe",std::ios::binary);
    check(bool(input),"missing_executable");
    std::array<char,65536> buffer{};
    while (input.read(buffer.data(),buffer.size()) || input.gcount()>0)
        hash.append(buffer.data(),static_cast<std::size_t>(input.gcount()));
    check(input.eof() && !input.bad(),"unreadable_executable");
    return hash.finish();
}
std::string instance(const std::string& token,int pid,std::uint64_t birth) {
    return token+"/"+std::to_string(pid)+"/"+std::to_string(birth);
}
void confirm_controller(const std::string& task,const std::string& id) {
    const auto start=task.size()+1;
    check(!task.empty() && id.compare(0,start,task+"/")==0,"controller_wrong_task");
    const auto end=id.find('/',start);
    check(end!=std::string::npos && end>start && end-start<=10,"controller_identity_format");
    const int pid=std::stoi(id.substr(start,end-start));
    check(pid!=::getpid() && id==instance(task,pid,ticks(pid)),"controller_instance_changed");
}
Check initialize_speed(SpeedPlugin& plugin,const World& w,const Constraints& ld,double minimum_m) {
    if (auto ok=plugin.initialize(w,ld);!ok.ok) return ok;
    // Engineering-only predeclared calibration. The actual preview must
    // already have succeeded, then a new execution instance must initialize
    // against the measured route station. Never inject a fabricated reply.
    if (minimum_m>0. && (w.route.samples.empty() ||
        !(w.route.samples.back().s-ld.station>=minimum_m)))
        return {false,"capped_initialization_distance"};
    return {true,{}};
}
Installation install(const json& request,const std::string& token) {
    const bool handover=request.contains("resume_minimum_m");
    check(request.is_object() && request.size()==(handover?4u:3u) && !token.empty(),"deployment_schema");
    auto p=package(request.at("planner"),"P2Product_Planning","P2.0.0");
    auto c=package(request.at("controller"),"C1_Control","C1.0.0");
    const auto build=executable_sha256();
    check(p.build_sha256==build,"planner_executable_changed");
    const auto speed=request.at("speed").get<std::string>();
    check(speed=="envelope.v1" || speed=="envelope.capped.v1","speed_not_installed");
    const auto config=parameters(MotionConfig{});
    const auto plugin=[&](const char* api,const std::string& id,json settings) {
        auto exact=settings.dump();
        return PluginIdentity{id,api,"1",build,exact,checksum(exact)};
    };
    Composition native{p,c,plugin("p2.behavior/1","p2.motion.v1",config),
                       plugin("p2.path/1","offset.v1",config),
                       plugin("p2.speed/1","envelope.v1",config)};
    auto actual=native.speed;
    std::optional<PluginIdentity> candidate;
    double minimum=0.;
    if (handover) {
        const auto& m=request.at("resume_minimum_m");
        check(speed==actual.id && m.is_number() && (m==0. || m==80.),"unsupported_resume_strategy");
        minimum=m.get<double>();
    }
    if (speed!=actual.id || handover) {
        auto capped=config;
        capped["cap_mps"]=capped_speed_mps;
        capped["domain"]="clear_straight";
        if (handover && minimum>0.) capped["min_activation_remaining_m"]=minimum;
        auto loaded=make_capped_speed(plugin("p2.speed/1","envelope.capped.v1",capped));
        check(loaded && loaded->identity()=="envelope.capped.v1","speed_not_loaded");
        if (handover) candidate=loaded->resolved();
        else actual=loaded->resolved();
    }
    const int pid=::getpid();
    return {std::move(native),std::move(actual),instance(token,pid,ticks(pid)),
            std::move(candidate),minimum};
}
json registration(const Installation& x) {
    json result={{"planner",encode(x.native.planner)},{"controller",encode(x.native.controller)},
                 {"speed",x.selected.id}};
    if (x.resume_speed) result["resume_minimum_m"]=x.minimum_m;
    return result;
}
json describe(const Installation& x) {
    auto result=registration(x);
    result["planner_instance"]=x.process;
    if (x.resume_speed) result["resume_speed"]=encode(*x.resume_speed);
    result["control_adapter"]="C1Product_Control";
    result["plugins"]={{"behavior",encode(x.native.behavior)},{"path",encode(x.native.path)},
                       {"speed",encode(x.selected)}};
    return result;
}
namespace {
json encode(const Check& x) {return {{"ok",x.ok},{"reason",x.reason}};}
json encode(const Context& c) {
    return {{"ego",c.ego},{"task",c.task},{"epoch",c.epoch},{"stage",c.stage},{"map",c.map},
            {"scene",c.scene},{"vehicle",c.vehicle},{"route",c.route},{"segment",c.segment},
            {"composition",c.composition}};
}
const char* state(SwitchState s) {
    switch (s) {
    case SwitchState::Rejected:return "rejected";
    case SwitchState::Prepared:return "prepared";
    case SwitchState::Activated:return "activated";
    case SwitchState::Continued:return "continued";
    case SwitchState::Stopped:return "stopped";
    }
    throw std::invalid_argument("unknown_composition_state");
}
const char* progress(Progress s) {
    switch(s) {
    case Progress::Stop:return "stop";
    case Progress::Monitor:return "monitor";
    case Progress::RuleWait:return "rule_wait";
    case Progress::FollowingStop:return "following_stop";
    case Progress::AssessBlock:return "assess_block";
    case Progress::Recover:return "recover";
    case Progress::VerifyGoal:return "verify_goal";
    }
    throw std::invalid_argument("unknown_feedback_state");
}
json trace(const CompositionTrace& t) {
    const auto* actual=t.active ? &*t.active : t.candidate ? &*t.candidate : nullptr;
    return {{"state",state(t.state)},{"status",encode(t.status)},{"trial",t.trial},
            {"instance",actual?json(actual->instance):json(nullptr)},
            {"previous_instance",t.previous?json(t.previous->instance):json(nullptr)},
            {"context",encode(t.context)},{"grant",t.grant},{"cycle",t.cycle},
            {"observation",t.observation},{"stamp_ns",t.stamp_ns},{"vehicle",t.vehicle},
            {"action",t.action},{"path_used",t.path_used},{"speed_used",t.speed_used},
            {"reason",t.request?t.request->reason:t.status.reason},
            {"behavior",actual?json(actual->actual.behavior.id):json(nullptr)},
            {"path",actual?json(actual->actual.path.id):json(nullptr)},
            {"speed",actual?json(actual->actual.speed.id):json(nullptr)}};
}
json message(const p2::product::Message& m) {
    const auto& o=m.origin;
    const char* track=m.track==TrackType::Health?"health":m.track==TrackType::Business?"business":"event";
    return {{"source",o.source},{"instance",o.instance},{"sequence",o.sequence},{"source_ns",o.source_ns},
            {"deadline_ns",o.deadline_ns},{"track",track},{"code",m.code},{"cause",m.cause},
            {"reference",m.reference},{"usable",m.usable},{"latency_ns",m.latency_ns}};
}
json feedback_report(const FeedbackFrame& report) {
    const auto& f=report.status;
    json result={{"evaluated",report.evaluated},{"health",encode(f.health)},
        {"business",encode(f.business)},{"evidence",encode(f.evidence)},{"progress",progress(f.progress)},
        {"map",f.map.map},{"scene",f.map.scene},{"notification",f.map.notification},
        {"context",encode(f.route.context)},{"route_digest",f.route.digest},{"grant",f.grant},
        {"stopped",f.stopped},{"at_goal",f.at_goal},{"tracks",json::array()},{"events",json::array()}};
    if (report.evaluated) {
        result["motion"]={{"result",int(f.result)},{"intent",intent_name(f.intent)},
            {"state",int(f.motion)},{"safety",safety_name(f.safety)},{"cause",f.cause},
            {"failures",f.failures},{"blocked_since_ns",f.blocked_since_ns},
            {"station",f.station},{"remaining",f.remaining},{"measured_speed",f.speed},
            {"replan",f.replan},{"rule_state",int(f.scene)}};
    }
    for (const auto& m:report.tracks) result["tracks"].push_back(message(m));
    for (const auto& e:report.events) {
        auto j=message(e.message);
        j.update({{"event",e.message.event},{"acknowledged",e.acknowledged},
                  {"disposition",e.disposition},{"attempts",e.attempts},{"duplicate",e.duplicate}});
        result["events"].push_back(std::move(j));
    }
    return result;
}
}
void report(json& product,const Outcome& out,const ExecutionBinding* binding) {
    product["composition"]=nullptr;
    product["feedback"]=nullptr;
    if (!binding) return;
    const auto live=binding->observe();
    json result={{"planner_instance",live.planner_instance},
        {"controller_instance",live.controller_instance.empty()?json(nullptr):json(live.controller_instance)},
        {"trial",nullptr},{"attempt",nullptr},{"active",nullptr},{"published",bool(out.trajectory)}};
    if (out.trial) result["trial"]=trace(*out.trial);
    if (out.composition) {
        const auto& t=*out.composition;
        result["attempt"]=trace(t);
        // Completion and protection can revoke authority after solving.
        // Preserve the attempted grant, never attribute it to the new one.
        if (out.permission.move && t.context==out.permission.context && t.grant==out.permission.grant &&
             !t.trial && t.active && t.status.ok && out.validation.ok && out.feedback &&
             out.feedback->evaluated && out.feedback->status.evidence.ok &&
             (t.state==SwitchState::Activated || t.state==SwitchState::Continued))
            result["active"]=result.at("attempt");
    }
    if (out.handover) {
        const auto& change=*out.handover;
        const auto outcome=(!out.trajectory || result.at("active").is_null()) ? "stopped" :
                            change.status.ok ? "switched" : "retained";
        result["handover"]={{"candidate",trace(change)},
            {"previous_speed",change.previous ? json(change.previous->actual.speed.id) : json(nullptr)},
            {"previous_grant",live.control.grant},
            {"stationary_ns",live.prior ? json(live.prior->stationary_ns) : json(nullptr)},
            {"outcome",outcome}};
    }
    if (out.trajectory) check(!result.at("active").is_null(),"unattributed_trajectory");
    product["composition"]=std::move(result);
    if (out.feedback) product["feedback"]=feedback_report(*out.feedback);
}
} // namespace p2::simulation
