#pragma once
#include <p2/pipeline.hpp>
#include <p2/alternatives.hpp>
#include <p2/positioning.hpp>
#include <p2/orders.hpp>
#include <p2/navigator.hpp>
#include <p2/inspector.hpp>
#include <p2/composition.hpp>

namespace p2::product {
struct Outage {
    std::string channel;
    Millis since{};
    std::optional<Millis> restored;
    bool locked{};
    bool released{};
    Revision frames{};
};
// Separate simulation sensor input. No operator command can assert a button release.
struct ButtonSample {
    Header header;
    std::string event;
    bool pressed{};
};
struct OperatorMessage {
    Header header;
    std::string id,action,session,choice;
};
struct Intervention {
    std::string id,action,session,reason;
    bool accepted{};
    std::optional<Takeover> transfer;
    bool relocalized{};
    Millis at{};
};
struct ProbeInput {
    Header header;
    std::string event,action,id;
    TimeNs wait_ns{};
    bool cleared{};
};
struct ProbeStatus {
    std::string event,action_id,reason;
    double remaining_m{};
    TimeNs remaining_ns{};
    std::optional<TimeNs> since;
    bool waiting{},manual{},accepted{};
};
// Optional deployment boundary. The simulation adapter may isolate LP from
// the orchestrator. Both paths still pass the identical independent validator.
struct MotionPort {
    virtual ~MotionPort()=default;
    virtual MotionResult evaluate(const World&,const Constraints&)=0;
    virtual bool available() const=0;
    virtual Revision generation() const=0;
    virtual MotionEndpoint* endpoint() {return nullptr;}
    // A late result was discarded and this generation cannot serve another request.
    virtual bool quarantined() const { return false; }
};
// One non-copyable installation per execution. Actual registrations and
// process identities come from the deployment adapter, never from a scene.
class Execution;
class ExecutionBinding : public MotionRuntime {
public:
    ExecutionBinding(Composition installed,PluginIdentity speed,std::string planner,
                     MotionConfig motion={},std::optional<PluginIdentity> resume_speed={});
    RuntimeBinding observe() const final {return live_;}
    const Composition& selection() const {return request_;}
private:
    friend class Execution;
    RuntimeBinding live_;
    Composition request_;
    std::optional<PluginIdentity> resume_speed_;
    bool resume_consumed_{};
    const Execution* assigned_{};
    const Orders* owner_{};
    MotionEndpoint* endpoint_{};
    std::optional<MotionHost> host_;
    Context scope_;
    Revision instance_{};
};
struct EventReceipt {
    Message message;
    std::string disposition;
    bool acknowledged{},duplicate{};
    unsigned attempts{};
};
struct FeedbackFrame {
    Feedback status;
    std::vector<Message> tracks;
    std::vector<EventReceipt> events;
    bool evaluated{};
};
struct Cycle {
    MotionPort* motion_port{};
    std::optional<OperatorMessage> action;
    std::optional<ButtonSample> button;
    std::optional<ProbeInput> probe;
    Snapshot input;
    World scene;
    std::optional<TimeNs> measured_stationary_ns;
    MotionSelection selection;
    RerouteCommand reroute;
    bool dispatch_inhibited{};
    bool position_unavailable{};
    std::string controller_instance;
    ComputeBudget budget;
    std::optional<PositionFix> fix;
    std::optional<ModeResult> position_ack;
};
struct Outcome : Decision {
    std::optional<Intervention> intervention;
    std::optional<ProbeStatus> visibility;
    bool restarted_hold_valid{};
    std::vector<Incident> holds;
    std::optional<Takeover> manual;
    std::optional<MotionResult> motion;
    std::optional<CompositionTrace> trial,composition,handover;
    std::optional<FeedbackFrame> feedback;
    std::optional<Constraints> rules;
    std::optional<ProtectionState> guard;
    std::optional<RoadBlockage> blockage;
    std::optional<RouteReview> review;
    std::optional<PositionTrace> positioning;
    std::optional<Outage> outage;
    std::optional<TimeNs> blocked_since_ns;
    std::string operation, nav_state;
    Revision commit{};
};
class Execution {
public:
    explicit Execution(Trace* t=nullptr, MotionConfig config={},
                       std::shared_ptr<ClosureSession> session=nullptr) :
        trace_(t),config_(config),lp_(config),
        alternatives_(session?std::move(session):std::make_shared<ClosureSession>()) {}
    // Must be bound before prepare. Omitting this is an offline diagnostic
    // path only; it emits neither installed composition nor runtime evidence.
    Check bind(ExecutionBinding&);
    Check prepare(const MapSnapshot&,const RouteRequest&,const Vehicle&,Millis now,
                  RoutePolicy policy=RoutePolicy::Distance,const RouteCost& weights={},
                  SearchMethod method=SearchMethod::Dijkstra);
    Outcome step(Cycle);
    const RoutePlan* route() const { return delivery_?&delivery_->segments.at(0):nullptr; }
    const RouteSummary* summary() const { return nav_.active()?&*nav_.active():nullptr; }
    const Permission& permission() const { return authority_; }
    Revision last_commit() const {return nav_.commit_id();}
    const RouteDelivery* delivery() const {return delivery_.get();}
private:
    ExecutionBinding* binding_{};
    std::optional<PriorExecution> prior_;
    Inbox inbox_;
    std::optional<Context> feedback_scope_;
    std::map<Port,std::pair<std::string,std::string>> last_event_;
    Check observe(Outcome&,const Cycle&,bool gate);
    Check solve(Cycle&,Outcome&);
    Check preview(const Cycle&,Outcome&,const World&,MotionResult&);
    Trace* trace_{};
    MotionConfig config_;
    MapStore store_;
    std::shared_ptr<const RouteDelivery> delivery_;
    Navigator nav_;
    std::optional<Orders> orders_;
    Rules ld_;
    Motion lp_;
    Revision lp_generation_{};
    bool lp_lost_{}, lp_timeout_{}, lp_quarantined_{};
    Protection protection_;
    VehicleProfile vehicle_;
    Permission authority_;
    Millis last_ms_{-1};
    double station_{};
    Revision last_sequence_{},last_receipt_{};
    bool hold_sent_{},attempted_{},motion_sent_{};
    std::optional<TimeNs> slow_since_;
    std::map<std::string,Revision> commands_;
    std::set<std::string> paused_;
    std::optional<BreakRequest> stopping_;
    Positioning positioning_;
    std::optional<Outage> outage_;
    bool position_required_{};
    Alternatives alternatives_;
    RoutingRequest initial_;
    Check change_route(const Cycle&,TimeNs);
    std::optional<TimeNs> blocked_,stopped_;
    struct Barrier {Pose ego; Object wall;};
    std::optional<Barrier> barrier_;
    VisibilityWait visibility_;
    std::optional<ProbeStatus> probe_;
    Check visibility_update(Cycle&,const MotionResult&,TimeNs);
    Check visibility_resume(Cycle&,Outcome&,TimeNs);
    std::set<std::string> actions_;
    std::optional<std::string> button_;
    Millis button_cleared_{};
    Check reassess(Cycle&,Outcome&,TimeNs);
    Check intervene(const OperatorMessage&,Cycle&,Outcome&,TimeNs);
    Check apply(const Event&,TimeNs now,const Cycle&);
    Check acknowledge(const Cycle&,const Origin&,TimeNs now);
};
} // namespace p2::product
