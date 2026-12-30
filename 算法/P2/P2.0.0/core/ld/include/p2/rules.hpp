#pragma once

#include <p2/contracts.hpp>
#include <p2/vehicle.hpp>
#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <vector>

namespace p2::product {

// Absolute times are business-clock nanoseconds. The adapter may wrap legacy
// whole-ms stamps in Header; never use the host clock to advance a visit.
using SceneTime = std::int64_t;
inline constexpr SceneTime scene_second = 1'000'000'000;
inline constexpr SceneTime scene_ms = 1'000'000;

enum class RuleKind {
    Traffic, MapWait, Junction, Localization, Dock, ObsCheck, ExternalStop,
    Limit, UnknownLegacy, Meeting, Weather, Corridor, Protection
};
enum class RoadUse { Marked, OpenYard, Unknown };
enum class Intersection { Ordinary, StopYield, Priority, Controlled };
enum class SectionSide { Any, Left, Right, Nose, Tail };
enum class TrackKind { Unknown, Vehicle, Pedestrian, Forklift, Wall, Load };
enum class HaltReason { Unknown, Queue, Traffic, Parked, Disabled, WaitingExcluded };
enum class SceneState { Normal, Restricted, Waiting, Blocked, Invalid };
enum class EvidenceState { Unassessed, Verified, Rejected, Unavailable };

struct ForecastPoint {
    double t{};     // seconds relative to the observation, strictly increasing
    Pose pose;
    double uncertainty_m{};
};
struct Track {
    std::string id;
    TrackKind kind{TrackKind::Unknown};
    HaltReason halt{HaltReason::Unknown};
    std::vector<ForecastPoint> forecast;
    bool occluded{};
    // Only for static, sensor-clipped silhouettes. Missing extent is never free space.
    bool visible_fragment{};
};
// Static visibility evidence is a separate input. It never enters the
// dynamic forecast, and a new silhouette need not match an older rectangle.
struct StaticCentrePoint {
    Millis stamp_ms{};
    double x{}, y{}, z{};
};
struct StaticCentreTrack {
    std::string id;
    double height{};
    std::vector<StaticCentrePoint> points;
};
struct StaticCentres {
    Header header;
    std::string frame;
    std::vector<StaticCentreTrack> tracks;
};
struct ConsumedCentres {
    struct Entry {
        std::string id;
        std::size_t count{};
        StaticCentrePoint first;
        Millis last_ms{};
    };
    Header header;
    std::vector<Entry> tracks;
};
struct GridObservation {
    Header header;
    Pose origin;    // transformed southwest corner in map coordinates
    double resolution{};
    std::size_t width{}, height{};
    std::vector<int> cells; // -1 is unknown and not traversable
    int occupied_at{65};
    Revision threshold_version{};
    bool transform_valid{};
};
struct StopLocation {
    std::string id, edge; // empty edge is eligible on any directed approach
    double s{};           // rear axle station
};
struct RuleZone {
    std::string id;
    RuleKind kind{RuleKind::Traffic};
    double first_s{}, last_s{};
    std::vector<StopLocation> stops;
    std::optional<double> speed_limit;
    SceneTime wait_ns{};
    double stop_tolerance{0.30};
    bool enabled{true}, required{true};
    bool no_borrow{}, no_overtake{}, no_reverse{}, no_avoid{};
    std::string vehicle_type, task_type;
    int direction{1};      // 0 both, 1 forward, -1 reverse
    Intersection junction{Intersection::Ordinary};
    double advance_m{};
    bool mandatory_stop{}, yield_conflict{}, signal_required{};
    std::string target_mode;  // localization source or negotiation peer
    bool moving_switch{};
    SectionSide dock_side{SectionSide::Any};
    TrackKind detect_kind{TrackKind::Unknown}; // Unknown matches all classes
    double detect_left{}, detect_right{}, detect_front{}, detect_rear{};
    bool detect_stop{};
    SceneTime release_ns{};
    std::vector<Pose> detect_polygon; // convex, body frame, optional instead of extents
};
struct VisitSignal {
    Header header;
    std::string zone, request, mode;
    Revision visit{};
    bool granted{}, continuous{}, quality_ok{};
};
struct DockReading {
    Header header;
    std::string zone, section;
    SectionSide side{SectionSide::Any};
    double clearance_m{};
};
struct DockEdge {
    Header header;
    std::string zone;
    Pose a, b;  // finite edge, not an infinite supporting line
};
struct WeatherReading {
    Header header;
    std::string origin; // e.g. TAD Sim native field, never a default sky
    std::optional<double> rain_mm_h, visibility_m;
    bool modeled{};
};
struct WeatherBand {
    std::optional<double> rain_at_least, visibility_at_most;
    double speed_limit{}, clearance_m{}, headway_s{};
    bool no_borrow{};
};
struct MeetingClaim {
    Header header;
    std::string zone, peer;
    Revision round{};
    bool own_priority{}, peer_yields{}, link_ok{};
};
struct StopEvidence {
    Header header;
    Revision grant{};
    bool measured{}, stopped{};
};
struct SightLimit {
    std::string event;
    double verified_space_m{}, max_travel_m{}, max_speed_mps{}, reserve_m{};
    bool permitted{}, odometry_valid{};
    double travelled_m{}; // monotone ego odometer including braking distance
};
struct World {
    Ego ego;
    Vehicle vehicle;
    RoutePlan route;
    Observations observations;
    Permission permission;
    SceneTime now_ns{};
    std::vector<BodySection> sections; // additional sections, excluding tractor
    std::optional<VehicleProfile> profile; // required for non-tractor sweep
    std::optional<BodyState> body; // independent lock, payload and acquisition evidence
    std::vector<RuleZone> zones;
    std::vector<VisitSignal> signals;
    std::vector<DockReading> dock;
    std::vector<DockEdge> dock_edges;
    std::optional<StopEvidence> control;
    std::optional<WeatherReading> weather;
    std::vector<WeatherBand> weather_bands;
    std::optional<GridObservation> grid;
    std::vector<Track> tracks;
    std::optional<MeetingClaim> negotiation;
    std::optional<SightLimit> occlusion;
    std::string vehicle_type, task_type;
    RoadUse road{RoadUse::Marked};
    double lane_left{1.5}, lane_right{1.5}; // nominal lane inside measured road
    bool yard_full_width{}, allow_overtake{}, allow_reverse{}, left_opposing{},
         right_opposing{}, allow_opposing{}, forbid_avoid{}, grid_required{},
         weather_required{}, localization_invalid{}, stop_requested{};
    std::optional<SceneTime> ego_stamp_ns, perception_stamp_ns;
    std::optional<double> task_speed_cap, load_speed_cap;
    int direction{1};
    SceneTime max_sample_age_ns{500 * scene_ms}, clear_ns{500 * scene_ms};
    double reserve_m{0.10}, stop_gap_m{1.0}, headway_s{1.5};
    // Explicit evidence for vanished objects, not a count of empty frames.
    std::set<std::string> confirmed_departures;
    std::optional<std::size_t> active_route_index;
    std::optional<StaticCentres> static_centres;
};
struct Restriction {
    RuleKind kind{RuleKind::Limit};
    std::string id, source, reason, release;
    double first_s{}, last_s{};
    std::optional<double> speed_limit, stop_s;
    bool stop{}, no_borrow{}, no_overtake{}, no_reverse{}, no_avoid{};
    SceneTime since_ns{}, expires_ns{};
    Revision revision{};
};
struct VisitStatus {
    std::string zone, request, stop_id, decision;
    Revision visit{};
    SceneTime arrived_ns{}, remaining_ns{};
    bool inside{}, granted{}, timing{}, complete{};
    Revision accepted_sequence{};
    std::string accepted_instance;
};
struct NarrowSlice {
    double s{}, low{}, high{};
    Pose reference;
};
struct Passage {
    double entry_s{}, exit_s{}, min_width{};
    bool aligned{}, geometric{};
    EvidenceState kinematic{EvidenceState::Unassessed};
    std::vector<NarrowSlice> slices;
};
struct DockStatus {
    std::string zone, section, source;
    SectionSide side{};
    double clearance_m{};
    std::optional<double> cap;
    SceneTime stamp_ns{};
};
struct Constraints {
    Header header;
    SceneTime stamp_ns{}, expires_ns{};
    Revision observation_sequence{};
    bool valid{};
    double speed_limit{};
    bool stop{};
    std::optional<double> stop_before_s;
    std::string reason;
    std::vector<Restriction> restrictions;
    std::vector<VisitStatus> visits;
    std::vector<Passage> passages;
    std::vector<DockStatus> distances;
    std::vector<std::string> events;
    std::vector<Object> objects;
    SceneState state{SceneState::Invalid};
    double station{}, lateral{}, heading{}, margin_m{}, headway_s{};
    bool borrow_left{}, borrow_right{}, overtake{}, reverse{}, avoid{};
    std::size_t route_index{};
    std::optional<ConsumedCentres> static_centres;
};
class Rules {
public:
    Constraints evaluate(const World&);
private:
    struct Visit {
        VisitStatus status;
        std::optional<SceneTime> stopped_since, clear_since;
        std::optional<VisitSignal> grant;
        Header last_signal;
        Revision meeting_round{};
        bool detected{};
        std::set<std::string> detected_ids;
    };
    Header last_ego_, last_obs_;
    SceneTime last_ns_{-1};
    std::map<std::string, Visit> visits_;
    Revision visit_counter_{};
    std::set<std::string> active_;
};

std::optional<double> dock_limit(double clearance_m);
Check normalize_grid(const GridObservation&, const Context&, SceneTime, std::vector<Object>&);
double cap_at(const World&, const Constraints&, double station);
const char* rule_name(RuleKind) noexcept;
} // namespace p2::product
