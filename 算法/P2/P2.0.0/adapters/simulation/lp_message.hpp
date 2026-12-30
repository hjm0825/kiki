// Only the private socketpair and the exact same executable use this encoding.
// No ABI structs, pointers, native padding or file descriptors cross the socket.
#pragma once
#include <p2/motion.hpp>
#include <algorithm>
#include <cstring>
#include <stdexcept>
#include <type_traits>

namespace p2::simulation {
using namespace p2::product;
// Trial packets are on a private, nonblocking, evidence-only channel. They
// have no authority or executable trajectory. A late result can only be
// checked and discarded, never mistaken for the next normal plan.
enum class ProofType : unsigned char { Entered=1, Returned };
struct SolveStamp {
    int pid{},parent{};
    std::uint64_t start_ticks{};
    Revision generation{},commit{},seq{},grant{};
    Context context;
    Millis at_ms{};
    SceneTime request_ns{},deadline_ns{},entered_ns{};
    unsigned checkpoint{};
};
struct WorkerCall {
    Revision instance{};
    SceneTime deadline{};
    std::string controller,speed;
    bool trial{};
};
struct Message {
    std::vector<char> bytes;
    std::size_t cursor{};
    bool decoding{};
    static constexpr std::size_t maximum=4*1024*1024;
    explicit Message(bool get=false):decoding(get) { bytes.reserve(32768); }
    void require(bool ok) const {
        if (!ok) throw std::invalid_argument("isolated_lp_invalid_message");
    }
    void transfer(char* p,std::size_t n) {
        if (!n) return;
        if (decoding) {
            require(n<=bytes.size()-cursor);
            std::memcpy(p,bytes.data()+cursor,n);
            cursor+=n;
        } else {
            require(n<=maximum-bytes.size());
            bytes.insert(bytes.end(),p,p+n);
        }
    }
    template<class T> std::enable_if_t<std::is_arithmetic_v<T>||std::is_enum_v<T>> field(T& v) {
        transfer(reinterpret_cast<char*>(&v),sizeof(v));
    }
    void field(bool& b) {
        unsigned char x=b?1:0;
        field(x); require(x<=1);
        if (decoding) b=x==1;
    }
    void field(std::string& v) {
        std::size_t n=v.size();
        field(n); require(n<=65536);
        if (decoding) v.resize(n);
        transfer(v.data(),n);
    }
    template<class T> void field(std::vector<T>& v) {
        std::size_t n=v.size();
        field(n); require(n<=10000 && n<=maximum/sizeof(T));
        if (decoding) v.resize(n);
        for (auto& e:v) field(e);
    }
    template<class T> void field(std::optional<T>& v) {
        bool present=v.has_value();
        field(present);
        if (decoding) { if (present) v.emplace(); else v.reset(); }
        if (present) field(*v);
    }
    template<class... T> void fields(T&... v) { (field(v),...); }
    void finish() const {require(!decoding || cursor==bytes.size());}
    void field(Context& x) {
        fields(x.ego,x.task,x.epoch,x.stage,x.map,x.scene,x.vehicle,x.route,x.segment,x.composition);
    }
    void field(SolveStamp& x) {
        fields(x.pid,x.parent,x.start_ticks,x.generation,x.commit,x.seq,x.grant,x.context,
               x.at_ms,x.request_ns,x.deadline_ns,x.entered_ns,x.checkpoint);
    }
    void field(Header& x) {fields(x.context,x.source,x.instance,x.sequence,x.stamp_ms,x.expires_ms,x.version);}
    void field(Pose& x) {fields(x.x,x.y,x.yaw);}
    void field(Ego& x) {fields(x.header,x.pose,x.speed,x.measured);}
    void field(Vehicle& x) {fields(x.front,x.rear,x.left,x.right,x.wheelbase,x.steer_limit_rad,x.max_speed,x.brake_mps2);}
    void field(Sample& x) {fields(x.pose,x.s,x.left,x.right,x.speed_limit,x.borrow_left,x.borrow_right,x.edge);}
    void field(RoutePlan& x) {fields(x.header,x.samples,x.edges,x.goal);}
    void field(StopEvidence& x) {fields(x.header,x.grant,x.measured,x.stopped);}
    void field(Permission& x) {fields(x.context,x.grant,x.phase,x.move,x.reason);}
    void field(WorkerCall& x) {fields(x.instance,x.deadline,x.controller,x.speed,x.trial);}
    void field(Hitch& x) {fields(x.parent_to_pin,x.pin_to_axle,x.angle_limit_rad,x.angle_rate_limit);}
    void field(Part& x) {fields(x.id,x.shape,x.hitch,x.payload_kg,x.rated_kg);}
    void field(VehicleProfile& x) {
        fields(x.model,x.revision,x.chassis,x.drive,x.parts,x.reverse,x.spin,x.lift,x.coupling,
               x.pin_tolerance_m);
        require(x.parts.size()==1 && x.model=="T100" && c1_capability(x,false,false,false).ok);
    }
    void field(BodySection& x) {fields(x.id,x.pose,x.footprint,x.articulation_rad);}
    void field(BodyState& x) {
        // The independent worker accepts exactly one powered section. There
        // are no pins to transmit; any extra pin/section is inadmissible.
        require(x.locked.empty());
        fields(x.context,x.source_ns,x.expires_ns,x.observed,x.measured,x.payload_kg);
        require(x.observed.size()==1 && x.payload_kg.size()==1);
    }
    void field(WeatherReading& x) {fields(x.header,x.origin,x.rain_mm_h,x.visibility_m,x.modeled);}
    void field(WeatherBand& x) {fields(x.rain_at_least,x.visibility_at_most,x.speed_limit,x.clearance_m,x.headway_s,x.no_borrow);}
    void field(World& x) {
        // The private LP only receives the empty straight approach. A new
        // obstacle after a timeout goes to the independent safety path.
        // Reject any unrepresented field rather than dropping a constraint.
        require(x.observations.objects.empty() && x.sections.empty() &&
                x.zones.empty() && x.signals.empty() && x.dock.empty() && x.dock_edges.empty() &&
                !x.grid && x.tracks.empty() && !x.negotiation && !x.occlusion &&
                x.confirmed_departures.empty());
        fields(x.profile,x.body);
        require(bool(x.profile)==bool(x.body));
        fields(x.ego,x.vehicle,x.route,x.observations.header,x.observations.complete,
               x.permission,x.now_ns,x.control,x.weather,x.weather_bands,x.vehicle_type,
               x.task_type,x.road,x.lane_left,x.lane_right,x.yard_full_width,x.allow_overtake,
               x.allow_reverse,x.left_opposing,x.right_opposing,x.allow_opposing,x.forbid_avoid,
               x.grid_required,x.weather_required,x.localization_invalid,x.stop_requested,
               x.ego_stamp_ns,x.perception_stamp_ns,x.task_speed_cap,x.load_speed_cap,x.direction,
               x.max_sample_age_ns,x.clear_ns,x.reserve_m,x.stop_gap_m,x.headway_s,x.active_route_index);
    }
    void field(Restriction& x) {
        fields(x.kind,x.id,x.source,x.reason,x.release,x.first_s,x.last_s,x.speed_limit,x.stop_s,
               x.stop,x.no_borrow,x.no_overtake,x.no_reverse,x.no_avoid,x.since_ns,x.expires_ns,x.revision);
    }
    void field(NarrowSlice& x) {fields(x.s,x.low,x.high,x.reference);}
    void field(Passage& x) {fields(x.entry_s,x.exit_s,x.min_width,x.aligned,x.geometric,x.kinematic,x.slices);}
    void field(Constraints& x) {
        require(x.visits.empty() && x.distances.empty() && x.objects.empty());
        fields(x.header,x.stamp_ns,x.expires_ns,x.observation_sequence,x.valid,x.speed_limit,
               x.stop,x.stop_before_s,x.reason,x.restrictions,x.passages,x.events,x.state,
               x.station,x.lateral,x.heading,x.margin_m,x.headway_s,x.borrow_left,x.borrow_right,
               x.overtake,x.reverse,x.avoid,x.route_index);
    }
    void field(Point& x) {fields(x.pose,x.speed);}
    void field(Trajectory& x) {fields(x.header,x.grant,x.behavior,x.reason,x.points);}
    void field(TimedPoint& x) {fields(x.pose,x.seconds,x.speed,x.acceleration,x.curvature,x.direction);}
    void field(CandidateScore& x) {
        fields(x.id,x.rejection,x.clearance,x.length,x.roughness,x.history,x.switch_cost,x.total,x.side,x.selected);
    }
    void field(ProtectionState& x) {
        require(x.events.empty());
        fields(x.header,x.valid,x.reason,x.cap,x.zone,x.emergency,x.stop);
    }
    void field(HeadwayLimit& x) {
        fields(x.object,x.merging,x.lead_mps,x.available_m,x.original_mps,x.limited_mps,x.continuity_mps);
    }
    void field(MotionResult& x) {
        require(x.retained.empty() && x.conflicts.empty());
        fields(x.trajectory,x.timed,x.reason,x.accepted,x.result,x.intent,x.state,x.safety,x.pass,
               x.solver,x.target,x.block,x.path_algorithm,x.speed_algorithm,x.solver_algorithm,x.source_ns,
               x.expires_ns,x.blocked_since_ns,x.observation_sequence,x.failures,x.previous_success,
               x.station,x.remaining,x.travel_used,x.travel_remaining,x.terminal_s,x.request_stop,
               x.replan,x.at_travel_limit,x.unexpected_deviation,x.scores,x.diagnostics,x.protection,
               x.headway,x.behavior_cap);
    }
};
} // namespace p2::simulation
