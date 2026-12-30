#pragma once
#include <p2/diagnostics.hpp>
#include <map>

namespace p2::product {
// Physical actions are issued only through the device port. Alignment and
// withdrawal are navigation subgoals, never a second chassis writer.
enum class Mechanism { ParkBrake, Fork, Couple, Uncouple };
enum class ActionState { Issued, InProgress, Unknown, Stopping, Applied, Rejected, Interrupted };
struct ActionRequest {
    Context context;
    std::string action_id, device_instance;
    Mechanism operation{};
    TimeNs start_ns{}, expires_ns{};
    bool interruptible{};
    Revision stop_grant{};
    std::string stop_id;
    TimeNs stable_ns{};
    double speed_threshold{};
};
struct Equipment {
    Origin origin;
    std::string action_id;
    bool interlock{}, controlled{}, complete{}, rejected{}, interrupted{};
    std::optional<bool> brake, fork_position, lifted, load, connected, latch;
    Revision resulting_profile{};
};
struct ActionRecord {
    ActionRequest request;
    ActionState state{};
    std::optional<Equipment> evidence;
    std::string reason;
    bool cancel_requested{};
    std::vector<std::string> prior_parts;
};
struct Instruction {
    Check status;
    bool issue_once{}, query_only{};
};
class Actions {
public:
    Instruction start(const ActionRequest&,const StopProof&,const VehicleProfile&,
                      bool executor_ready, bool interlock_ready, TimeNs now);
    Check receive(const Equipment&,TimeNs now);
    Check reconcile(const Equipment&,TimeNs now,bool manual_confirmation);
    Check interrupt(const Context&,const std::string& action_id,bool emergency=false);
    void advance(TimeNs now);
    const ActionRecord* get(const std::string&) const;
    Check handoff(const Context&,const std::string& id,const VehicleProfile&,const BodyState&,
                  bool route_revalidated,bool capability_revalidated,TimeNs now) const;
private:
    std::map<std::string,ActionRecord> records_;
    std::string active_, ego_;
    TimeNs last_ns_{-1};
};
} // namespace p2::product
