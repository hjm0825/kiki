#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace p2 {
using Millis = std::int64_t;  // simulation time since scene reset, zero is valid
using Revision = std::uint64_t;
inline constexpr unsigned schema_version = 1;

struct Context {
    std::string ego, task;
    Revision epoch{}, stage{}, map{}, scene{}, vehicle{}, route{}, segment{}, composition{};
};
bool valid(const Context& c) noexcept;
bool operator==(const Context& a, const Context& b) noexcept;
inline bool operator!=(const Context& a, const Context& b) noexcept { return !(a == b); }

struct Header {
    Context context;
    std::string source, instance;
    Revision sequence{};
    Millis stamp_ms{}, expires_ms{};  // inclusive stamp, exclusive deadline
    unsigned version{schema_version};
};
bool fresh(const Header& h, const Context& expected, Millis now_ms) noexcept;

// Local map metres, +x east, +y north, heading radians CCW from +x.
// Pose is at rear axle for ego and at box centre for observations.
struct Pose { double x{}, y{}, yaw{}; };
bool valid(const Pose& pose) noexcept;
double distance(const Pose& a, const Pose& b) noexcept;
double wrap(double angle) noexcept;

struct Vehicle {
    double front{}, rear{}, left{}, right{}, wheelbase{}, steer_limit_rad{};
    double max_speed{}, brake_mps2{};
};
bool valid(const Vehicle& v) noexcept;

struct Ego {
    Header header;
    Pose pose;
    double speed{};  // measured m/s, forward only
    bool measured{};
};
struct Object {
    std::string id;
    Pose pose;
    double length{}, width{}, vx{}, vy{};  // m, m/s in map frame
    bool dynamic{};
};
bool valid(const Object& object) noexcept;
struct Observations {
    Header header;
    std::vector<Object> objects;
    bool complete{};  // false for missing/invalid input, never assume empty
};

struct Node { std::string id; Pose pose; };
struct Edge {
    std::string id, from, to;
    std::vector<Pose> center;  // ordered directed polyline, includes endpoints
    double left{}, right{}, speed_limit{};  // measured drivable bounds from reference, m; m/s
    bool borrow_left{}, borrow_right{}, closed{};
};
struct MapSnapshot {
    Revision map{}, scene{};
    std::vector<Node> nodes;
    std::vector<Edge> edges;
};
struct RouteRequest {
    Header header;
    std::string start, goal;
    Pose measured_start, destination;
};
struct Sample {
    Pose pose;
    double s{}, left{}, right{}, speed_limit{};
    bool borrow_left{}, borrow_right{};
    std::string edge;
};
struct RoutePlan {
    Header header;
    std::vector<Sample> samples;
    std::vector<std::string> edges;
    Pose goal;
};
struct Readiness {
    Context context;
    bool ready{};
    std::string reason;
};

enum class Command { Pause, Resume, Cancel };
struct Event {
    Header header;
    Command command{Command::Pause};
    std::string cause;  // exact pause key, scoped by source
};
enum class Phase { Idle, Preparing, Running, Stopping, Held, Cancelling, Cancelled, Arrived, Rejected, Fault };
const char* name(Phase phase) noexcept;
struct Receipt {
    Header header;
    Revision grant{};
    bool accepted{}, stopped{}, at_goal{}; // actual control receipt, not inferred from the trajectory
};
struct Permission {
    Context context;
    Revision grant{};  // changed on revocation/restoration
    Phase phase{Phase::Idle};
    bool move{};
    std::string reason;
};
enum class Behavior { Follow, AvoidLeft, AvoidRight, Stop, Invalid };
const char* name(Behavior behavior) noexcept;
struct SceneConstraints {
    Header header;
    double speed_limit{};
    bool stop{};
    std::string reason;
    std::vector<Object> objects;
    // Rear axle must stop no later than this route station (m). No override of stop or zero limit.
    std::optional<double> stop_before_s{};
};
struct Point { Pose pose; double speed{}; };
struct Trajectory {
    Header header;
    Revision grant{};
    Behavior behavior{Behavior::Invalid};
    std::string reason;
    std::vector<Point> points;
};
struct Check {
    bool ok{};
    std::string reason;
};
} // namespace p2
