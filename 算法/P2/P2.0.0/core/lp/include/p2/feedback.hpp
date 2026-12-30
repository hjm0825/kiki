#pragma once
#include <p2/diagnostics.hpp>
#include <p2/motion.hpp>
#include <p2/routing.hpp>

namespace p2::product {
// A NAV observation, never an authority grant, an arrival, or a reroute.
enum class Progress { Stop, Monitor, RuleWait, FollowingStop, AssessBlock, Recover, VerifyGoal };
// S delivers the actual response for the immediately preceding measurement.
// A new NAV grant is not a C1 receipt. Keep those two facts separate.
struct PriorExecution {
    Permission permission;
    Ego measured;
    bool sent_motion{};
    TimeNs stationary_ns{-1};
    Revision commit{};
};
Check control_link(const World&,const Receipt&,const PriorExecution&);
bool initial_dispatch(const World&,const PriorExecution&);
struct Feedback {
    Check health, business, evidence;
    Progress progress{Progress::Stop};
    MapStatus map;
    RouteSummary route;
    SceneState scene{SceneState::Invalid};
    PlanStatus result{PlanStatus::Idle};
    Intent intent{Intent::Stop};
    MotionState motion{MotionState::Idle};
    MotionSafety safety{MotionSafety::EmergencyStop};
    std::string cause;
    Revision failures{}, grant{};
    TimeNs blocked_since_ns{};
    double station{}, remaining{}, speed{};
    bool replan{}, stopped{}, at_goal{};
};

// Bind each business notification to its original producer's object. Map
// publishes its notification number. GP references its committed digest.
// The envelope may narrow the original validity, never extend it.
Feedback feedback(const Inbox&, const MapStore&, const RouteSummary& committed,
                  const RouteDelivery&, const World&, const Constraints&,
                  const MotionResult&, const Receipt&, const MotionConfig& = {},
                  const PriorExecution* prior = nullptr);
} // namespace p2::product
