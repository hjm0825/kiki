#include <p2/contracts.hpp>
#include <cmath>
#include <tuple>

namespace p2 {
namespace {
auto fields(const Context& c) {
    return std::tie(c.ego, c.task, c.epoch, c.stage, c.map, c.scene, c.vehicle,
                    c.route, c.segment, c.composition);
}
bool positive(double value) { return std::isfinite(value) && value > 0.; }
}
bool operator==(const Context& a, const Context& b) noexcept { return fields(a) == fields(b); }
bool valid(const Context& c) noexcept {
    return !c.ego.empty() && !c.task.empty() && c.epoch && c.stage && c.map && c.scene &&
           c.vehicle && c.route && c.segment && c.composition;
}
bool fresh(const Header& h, const Context& expected, Millis now) noexcept {
    return valid(expected) && h.context == expected && h.version == schema_version &&
           !h.source.empty() && !h.instance.empty() && h.sequence != 0 &&
           h.stamp_ms >= 0 && h.stamp_ms <= now && now < h.expires_ms;
}
bool valid(const Pose& p) noexcept {
    return std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.yaw);
}
double distance(const Pose& a, const Pose& b) noexcept { return std::hypot(a.x-b.x, a.y-b.y); }
double wrap(double a) noexcept { return std::remainder(a, 6.28318530717958647692); }
bool valid(const Vehicle& v) noexcept {
    return positive(v.front) && positive(v.rear) && positive(v.left) && positive(v.right)
        && positive(v.wheelbase) && v.wheelbase <= v.front && positive(v.steer_limit_rad)
        && v.steer_limit_rad < 1.5707963267948966 && positive(v.max_speed) && positive(v.brake_mps2);
}
bool valid(const Object& o) noexcept {
    return !o.id.empty() && valid(o.pose) && positive(o.length) && positive(o.width) &&
           std::isfinite(o.vx) && std::isfinite(o.vy) && (o.dynamic || (o.vx == 0 && o.vy == 0));
}
const char* name(Phase p) noexcept {
    switch (p) {
    case Phase::Idle: return "idle";
    case Phase::Preparing: return "preparing";
    case Phase::Running: return "running";
    case Phase::Stopping: return "stopping";
    case Phase::Held: return "held";
    case Phase::Cancelling: return "cancelling";
    case Phase::Cancelled: return "cancelled";
    case Phase::Arrived: return "arrived";
    case Phase::Rejected: return "rejected";
    case Phase::Fault: return "fault";
    }
    return "unknown";
}
const char* name(Behavior b) noexcept {
    switch (b) {
    case Behavior::Follow: return "follow";
    case Behavior::AvoidLeft: return "avoid_left";
    case Behavior::AvoidRight: return "avoid_right";
    case Behavior::Stop: return "stop";
    case Behavior::Invalid: return "invalid";
    }
    return "unknown";
}
} // namespace p2
