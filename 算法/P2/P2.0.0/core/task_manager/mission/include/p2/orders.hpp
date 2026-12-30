#pragma once
#include <p2/actions.hpp>
#include <deque>
#include <set>

namespace p2::product {
enum class StepType { Navigate, Wait, Device, PlanOnly, Manual, Rotate };
struct WorkStep {
    std::string id;
    StepType kind{StepType::Navigate};
    Pose target;
    double position_m{}, yaw_rad{};
    bool heading{}, required{true}, reverse{}, permit{};
    TimeNs wait_ns{};
    std::string action_id;
    Mechanism operation{};
};
struct Order {
    std::string id;
    std::vector<WorkStep> steps;
    std::vector<std::string> requires_orders;
    TimeNs deadline_ns{};
};
enum class OrderState { Idle, Pending, Executing, Pausing, Held, Cancelling, Unconfirmed, Failed };
enum class Submit { Queue, Replace, Discard };
enum class AfterFailure { Retry, Skip, AbortAll };
enum class ReturnDecision { Continue, Hold, Cancel };
struct Gate {
    Context context;
    Revision grant{};
    bool localization{}, current_route{}, body{}, control{}, safe{}, progress{};
};
struct StageEvidence {
    Origin origin;
    Revision grant{};
    std::string step_id;
    bool satisfied{}, stopped{}, measured{}, permit{}, manual{};
    Pose pose;
    std::string target_id;
    TimeNs stopped_at_ns{-1};
};
struct End {
    std::string id, why;
    bool succeeded{};
    TimeNs at_ns{};
};
struct Takeover {
    std::string id;
    Pose before, after;
    bool returned{}, moved{};
    double offset_m{}, turn_rad{};
};
struct BreakRequest {
    Context context;
    std::string id;
    Revision grant{};
    TimeNs start_ns{}, deadline_ns{}, stable_ns{};
    double speed_limit{};
    bool mechanism{};
};

class Orders {
public:
    explicit Orders(std::string ego):ego_(std::move(ego)) {}
    Check submit(Order,Submit,TimeNs now,const std::optional<BreakRequest>& request={},bool can_interrupt=false);
    Check edit(std::size_t position,Order);
    Check insert(std::size_t position,Order);
    Check erase(std::size_t position);
    Check move(std::size_t from,std::size_t to);
    Check dispatch(const Gate&,TimeNs now); // binds the next stage, no direct control
    Check finish(const StageEvidence&,TimeNs now);
    Check device_done(const Actions&,const VehicleProfile&,const BodyState&,bool path_ok,bool capable,TimeNs now);
    Check interrupt(const BreakRequest&,bool pause,const std::string& reason,bool can_interrupt);
    Check stopped(const StopProof&,TimeNs now,const Actions* device=nullptr);
    Check resume_queue(bool allow);
    Check clear_pause(const std::string& cause);
    Check recover(const Gate&,TimeNs now);
    Check change_route(const Gate&,const Origin&,TimeNs now);
    Check takeover(const std::string& id,const Pose&);
    Check takeover(const std::string& id,const Pose&,const BreakRequest&);
    Check automatic(const std::string& id,const Pose&);
    Check decide(const std::string& id,ReturnDecision,const Gate&,TimeNs now,
                 const std::optional<BreakRequest>& request={});
    void advance(TimeNs now);
    Check failed(const Origin&,TimeNs now,const std::string& reason,bool safe_exit);
    Check revise_failed(Order replacement);
    Check failure_decision(AfterFailure);
    Interlocks& locks() { return locks_; }
    const Order* current() const { return current_?&*current_:nullptr; }
    const WorkStep* step() const;
    const std::vector<Order>& pending() const { return queue_; }
    const std::vector<End>& history() const { return history_; }
    const std::optional<Takeover>& manual() const { return takeover_; }
    OrderState state() const { return state_; }
    bool ready_for_motion() const;
    bool paused() const { return !pauses_.empty() || takeover_.has_value() || queue_paused_ || locks_.inhibited(); }
    const Context& context() const { return context_; }
    const std::vector<std::string>& audit() const {return audit_;}
private:
    std::string ego_;
    Context context_;
    std::optional<Order> current_, replacement_;
    std::vector<Order> queue_;
    std::size_t index_{};
    std::vector<End> history_;
    std::set<std::string> accomplished_, pauses_, takeover_ids_;
    std::vector<std::string> audit_;
    std::optional<Takeover> takeover_;
    std::optional<BreakRequest> break_;
    Interlocks locks_;
    Revision grant_{}, expected_stage_{1}, expected_vehicle_{};
    TimeNs last_ns_{-1}, start_ns_{};
    OrderState state_{OrderState::Idle};
    bool queue_paused_{}, cancelling_{};
    Check store(std::vector<Order>);
    Check check_gate(const Gate&,TimeNs now) const;
    void next(TimeNs now);
    void end(bool succeeded,const std::string& reason,TimeNs now);
};

class Fleet {
public:
    Check enroll(const std::string& ego,Revision epoch);
    Check update(const std::string& ego,Revision epoch,double progress,bool terminal,bool success);
    Check stop_all(std::string reason);
    bool ended() const;
    struct Result {double progress{};bool terminal{},success{};std::string reason;};
    const std::map<std::string,Result>& results() const { return results_; }
private:
    std::map<std::string,Result> results_;
    Revision epoch_{};
    bool started_{};
};
} // namespace p2::product
