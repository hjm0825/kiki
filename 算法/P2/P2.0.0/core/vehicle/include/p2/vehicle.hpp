#pragma once
#include <p2/contracts.hpp>
#include <array>
#include <cstddef>

namespace p2::product {
using TimeNs = std::int64_t;
enum class Chassis { Unknown, Tractor, Train, Forklift, Flatbed };
enum class Drive { Unknown, Ackermann, Differential, Omni };
struct BodySection {
    std::string id;
    Pose pose; // map pose at axle, m and rad
    Vehicle footprint;
    double articulation_rad{};
};
struct Hitch {
    double parent_to_pin{}, pin_to_axle{}, angle_limit_rad{}, angle_rate_limit{};
};
struct Part {
    std::string id;
    Vehicle shape;
    Hitch hitch;
    double payload_kg{}, rated_kg{};
};
struct VehicleProfile {
    std::string model;
    Revision revision{};
    Chassis chassis{Chassis::Unknown};
    Drive drive{Drive::Unknown};
    std::vector<Part> parts; // powered unit first
    bool reverse{}, spin{}, lift{}, coupling{};
    double pin_tolerance_m{0.01};
};
struct BodyState {
    Context context;
    TimeNs source_ns{}, expires_ns{};
    std::vector<BodySection> observed;
    bool measured{};
    std::vector<bool> locked; // one observation for every connected pin
    std::vector<double> payload_kg; // includes the powered unit
};
Check profile_check(const VehicleProfile&);
Check body_check(const VehicleProfile&, const BodyState&, const Context&, TimeNs now_ns);
Check c1_capability(const VehicleProfile&, bool reverse, bool operation, bool spin);
std::array<Pose,4> outline(const BodySection&);
struct Projection { Check status; std::vector<BodySection> parts; };
Projection project_parts(const VehicleProfile&, const std::vector<BodySection>&,
                         const Pose& next, double dt_s);
} // namespace p2::product
