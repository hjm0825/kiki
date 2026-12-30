#pragma once

#include <p2/rules.hpp>
#include <array>
#include <map>
#include <set>
#include <vector>

namespace p2::product {

enum class PlanStatus { Idle, Running, Success, Failed, Timeout };
enum class Intent { Keep, Follow, Avoid, Overtake, Creep, Stop, Recovery };
enum class MotionState { Idle, Cruise, Avoidance, Stopping, Holding, Recovery };
enum class MotionSafety { Normal, Limited, MinimalRiskStop, EmergencyStop };
enum class PassStage { None, Evaluate, Leaving, Alongside, ReturningAhead,
                       ReturningBehind, Abandoned, Completed, NoReturn };
enum class PassPolicy { Conservative, Standard, Efficient };
enum class DrivingStyle { Smooth, Standard, Efficient };
enum class ProtectionZone { Green, Yellow, Orange, Red };
enum class SolverRoute { Separate, Timed, Recovery };
struct TimedPoint {
    Pose pose;
    double seconds{}, speed{}, acceleration{}, curvature{};
    int direction{1};
};
struct CandidateScore {
    std::string id, rejection;
    double clearance{}, length{}, roughness{}, history{}, switch_cost{}, total{};
    int side{};
    bool selected{};
};
struct CollisionWindow {
    std::string id;
    double enter_s{}, leave_s{}, ego_start_s{}, ego_end_s{}, station{};
    bool pedestrian{};
};
struct ProtectionEvent {
    std::string section, object;
    double gap{}, cap{};
    ProtectionZone zone{ProtectionZone::Green};
    bool clearing{};
};
struct ProtectionState {
    Header header;
    bool valid{};
    std::string reason;
    std::vector<ProtectionEvent> events;
    double cap{};
    ProtectionZone zone{ProtectionZone::Green};
    bool emergency{}, stop{};
};
struct ProtectionShape {
    std::string section; // empty matches all
    TrackKind kind{TrackKind::Unknown};
    ProtectionZone zone{ProtectionZone::Yellow};
    std::vector<Pose> polygon; // convex, body-frame, can only tighten protection
    double cap{};
};
struct ProtectionConfig {
    // Contour offsets, m. Order is red, orange, yellow. Never smaller
    // than the active hard margin. Startup clearance uses the same zones.
    std::array<double, 3> side{{0.10, 0.18, 0.60}};
    std::array<double, 3> front{{0.10, 0.25, 1.0}};
    std::array<double, 3> rear{{0.10, 0.18, 0.60}};
    SceneTime exit_ns{500 * scene_ms};
    std::vector<ProtectionShape> additional;
};
class Protection {
public:
    // Independent of planning success. A caller may deliver this directly
    // to the sole motion arbiter even when no trajectory is available.
    ProtectionState evaluate(const World&, const ProtectionConfig& = {});
private:
    struct Latch {
        ProtectionEvent hit;
        std::optional<SceneTime> clear_since;
        bool stopped{};
    };
    std::map<std::pair<std::string, std::string>, Latch> latches_;
    Header previous_;
};
struct MotionConfig {
    double step_m{0.18}, cruise_mps{1.2}, max_accel{0.8}, lateral_accel{1.0},
           response_s{0.20}, max_jerk{10.}, goal_tolerance_m{0.08},
           lateral_moderate{0.35}, lateral_severe{1.0},
           heading_moderate{0.20}, heading_severe{0.55};
    PassPolicy pass{PassPolicy::Standard};
    DrivingStyle style{DrivingStyle::Standard};
    SceneTime slow_ns{3 * scene_second}, efficient_slow_ns{scene_second},
              standstill_ns{5 * scene_second};
    double speed_advantage_mps{0.4}, slow_mps{0.8}, lane_change_m{12.};
    std::array<double, 5> weights{{2., 0.2, 5., 2., 4.}};
    ProtectionConfig protection;
    std::size_t max_points{10000}, max_candidates{16};
};
// Diagnostic stages of the longitudinal behaviour request. The slew
// limiter for a merging vehicle and the path envelopes apply separately.
struct HeadwayLimit {
    std::string object;
    bool merging{};
    double lead_mps{}, available_m{}, original_mps{}, limited_mps{};
    std::optional<double> continuity_mps;
};
struct MotionResult {
    Trajectory trajectory; // C1 compatibility projection only
    std::vector<TimedPoint> timed;
    std::string reason;
    bool accepted{};
    PlanStatus result{PlanStatus::Failed};
    Intent intent{Intent::Stop};
    MotionState state{MotionState::Idle};
    MotionSafety safety{MotionSafety::EmergencyStop};
    PassStage pass{PassStage::None};
    SolverRoute solver{SolverRoute::Separate};
    std::string target, block, path_algorithm, speed_algorithm, solver_algorithm;
    SceneTime source_ns{}, expires_ns{}, blocked_since_ns{};
    Revision observation_sequence{}, failures{}, previous_success{};
    double station{}, remaining{}, travel_used{}, travel_remaining{};
    std::optional<double> terminal_s;
    std::vector<Object> retained; // unresolved static silhouettes, checked with current observations
    bool request_stop{}, replan{}, at_travel_limit{}, unexpected_deviation{};
    std::vector<CandidateScore> scores;
    std::vector<CollisionWindow> conflicts;
    std::vector<std::string> diagnostics;
    ProtectionState protection;
    std::vector<HeadwayLimit> headway;
    std::optional<double> behavior_cap;
};

// The three plugin routes consume one immutable problem. Timed and recovery
// outputs are never re-timed or exempted from independent inspection.
struct MotionProblem {
    const World& world;
    const Constraints& constraints;
    const MotionConfig& config;
    double terminal_s{}, cap{};
    Intent intent{};
};
struct MotionAlgorithm {
    virtual ~MotionAlgorithm() = default;
    virtual std::string identity() const = 0;
};
struct PathAlgorithm : MotionAlgorithm {
    virtual Check solve(const MotionProblem&, std::vector<Pose>&) const = 0;
};
struct SpeedAlgorithm : MotionAlgorithm {
    virtual Check solve(const MotionProblem&, const std::vector<Pose>&,
                        std::vector<TimedPoint>&) const = 0;
};
struct TimedAlgorithm : MotionAlgorithm {
    virtual Check solve(const MotionProblem&, std::vector<TimedPoint>&) const = 0;
};
struct MotionSelection {
    SolverRoute route{SolverRoute::Separate};
    const PathAlgorithm* path{};
    const SpeedAlgorithm* speed{};
    const TimedAlgorithm* timed{};
    // Optional caller-supplied *monotonic* deadline. No data age or
    // business-clock event uses these ticks.
    SceneTime (*monotonic_ns)(){};
    SceneTime deadline_ns{};
    bool recovery_authorized{};
    unsigned attempts_left{};
    double recovery_radius_m{};
};
class Motion {
public:
    explicit Motion(MotionConfig cfg = {}) : config_(cfg) {}
    MotionResult plan(const World&, const Constraints&, const MotionSelection& = {});
private:
    MotionConfig config_;
    Header prior_;
    Revision grant_{}, failures_{}, previous_success_{};
    bool was_moving_{};
    std::string leader_, block_;
    Header last_observation_;
    SceneTime observed_ns_{}, valid_until_ns_{};
    std::map<std::string,HeadwayLimit> headway_;
    std::optional<SceneTime> slow_since_, still_since_, blocked_since_, dock_launch_;
    std::vector<TimedPoint> history_;
    int prior_side_{};
    std::map<std::string, Object> remembered_;
    std::map<std::string, std::vector<Object>> fragments_;
    std::map<std::string, SceneTime> clear_since_;
    struct Crossing {
        SceneTime observed_ns{};
        Object last;
        double stop_s{};
        bool stationary_crossing{};
    };
    std::map<std::string,Crossing> crossing_;
    std::string active_pass_;
    std::optional<SightLimit> sight_;
    double sight_start_{}, used_{};
    bool travel_exhausted_{}, odometry_lost_{};
    Protection guard_;
};
const char* intent_name(Intent) noexcept;
const char* safety_name(MotionSafety) noexcept;
const char* stage_name(PassStage) noexcept;
} // namespace p2::product
