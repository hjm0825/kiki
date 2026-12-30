// Private, line-delimited v1 channel between the S SDK adapter and one pure planner.
// There is no chassis or ROS publisher in this process.
#include <p2/execution.hpp>
#include "static_centres.hpp"
#include "actor_drive.hpp"
#include <memory>
#if P2_LINUX_LP_WORKER
#include "isolated_lp.hpp"
#endif
#include <nlohmann/json.hpp>
#include <chrono>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
using namespace p2;
using namespace p2::product;
using json = nlohmann::json;
using Clock = std::chrono::steady_clock;

struct TraceClock final : Trace {
    Clock::time_point since;
    json elapsed;
    void begin(Stage) override { since=Clock::now(); }
    void end(Stage stage) override {
        const auto us = std::chrono::duration<double,std::micro>(Clock::now()-since).count();
        static constexpr const char* labels[] = {"map","gp","nav","ld","lp","validation"};
        elapsed[labels[static_cast<unsigned>(stage)]]=us;
    }
};

Revision id(const json& obj, const char* field) {
    const auto& v=obj.at(field);
    if(!v.is_number_unsigned()) throw std::invalid_argument(field);
    return v.get<Revision>();
}
Millis ms(const json& obj, const char* field) {
    auto value=id(obj,field);
    if(value>static_cast<Revision>(std::numeric_limits<Millis>::max())) throw std::invalid_argument(field);
    return static_cast<Millis>(value);
}
double number(const json& obj, const char* key) {
    if(!obj.at(key).is_number()) throw std::invalid_argument(key);
    return obj.at(key).get<double>();
}
Context context(const json& c) {
    return {c.at("ego"),c.at("task"),id(c,"epoch"),id(c,"stage"),id(c,"map"),id(c,"scene"),
            id(c,"vehicle"),id(c,"route"),id(c,"segment"),id(c,"composition")};
}
Header header(const json& h) {
    if (id(h,"version")!=schema_version) throw std::invalid_argument("schema_version");
    return {context(h.at("context")),h.at("source"),h.at("instance"),id(h,"sequence"),
            ms(h,"stamp_ms"),ms(h,"expires_ms"),schema_version};
}
json encode(const Context& c) {
    return {{"ego",c.ego},{"task",c.task},{"epoch",c.epoch},{"stage",c.stage},{"map",c.map},
            {"scene",c.scene},{"vehicle",c.vehicle},{"route",c.route},{"segment",c.segment},
            {"composition",c.composition}};
}
json encode(const Header& h) {
    return {{"context",encode(h.context)},{"source",h.source},{"instance",h.instance},
            {"sequence",h.sequence},{"stamp_ms",h.stamp_ms},{"expires_ms",h.expires_ms},{"version",h.version}};
}
Pose pose(const json& p) { return {number(p,"x"),number(p,"y"),number(p,"yaw")}; }
json encode(const Pose& p) { return {{"x",p.x},{"y",p.y},{"yaw",p.yaw}}; }
json encode(const Check& check) { return {{"ok",check.ok},{"reason",check.reason}}; }
json encode(const Permission& p) {
    return {{"context",encode(p.context)},{"grant",p.grant},{"phase",name(p.phase)},
            {"move",p.move},{"reason",p.reason}};
}

std::int64_t ns(const json& j,const char* field) {
    const auto t=ms(j,field);
    if (t>std::numeric_limits<std::int64_t>::max()/1000000) throw std::invalid_argument("ns_overflow");
    return t*1000000;
}
SectionSide side(const std::string& name) {
    if (name=="left") return SectionSide::Left;
    if (name=="right") return SectionSide::Right;
    if (name=="any") return SectionSide::Any;
    if (name=="nose") return SectionSide::Nose;
    if (name=="tail") return SectionSide::Tail;
    throw std::invalid_argument("unknown_dock_side");
}
RuleKind rule(const std::string& value) {
    static const std::map<std::string,RuleKind> kinds{
        {"traffic",RuleKind::Traffic},{"wait",RuleKind::MapWait},{"junction",RuleKind::Junction},
        {"localization",RuleKind::Localization},{"dock",RuleKind::Dock},{"obs_check",RuleKind::ObsCheck},
        {"limit",RuleKind::Limit},{"stop",RuleKind::ExternalStop},{"meeting",RuleKind::Meeting},
        {"corridor",RuleKind::Corridor},{"legacy",RuleKind::UnknownLegacy}};
    return kinds.at(value);
}
void decode_scene(const json& j,World& w) {
    if (!j.is_object()) throw std::invalid_argument("scene_object");
    w.vehicle_type="T100"; w.task_type="navigation";
    w.lane_left=j.value("lane_left",1.5); w.lane_right=j.value("lane_right",1.5);
    w.allow_overtake=j.value("overtake",false); w.forbid_avoid=j.value("forbid_avoid",false);
    w.allow_opposing=j.value("allow_opposing",false); w.left_opposing=j.value("left_opposing",false);
    w.right_opposing=j.value("right_opposing",false);
    if (j.contains("speed_limit")) w.task_speed_cap=number(j,"speed_limit");
    if (j.value("yard",false)) {w.road=RoadUse::OpenYard; w.yard_full_width=true;}
    for (const auto& item:j.value("zones",json::array())) {
        RuleZone z;
        z.id=item.at("id"); z.kind=rule(item.at("kind")); z.first_s=number(item,"first_s");
        z.last_s=number(item,"last_s"); z.no_borrow=item.value("no_borrow",false);
        z.no_overtake=item.value("no_overtake",false); z.no_avoid=item.value("no_avoid",false);
        z.no_reverse=item.value("no_reverse",true);
        if (item.contains("limit")) z.speed_limit=number(item,"limit");
        if (item.contains("wait_ms")) z.wait_ns=ns(item,"wait_ms");
        for (auto& stop:item.value("stops",json::array()))
            z.stops.push_back({stop.at("id"),stop.value("edge",""),number(stop,"s")});
        z.detect_left=item.value("detect_left",0.); z.detect_right=item.value("detect_right",0.);
        z.detect_front=item.value("detect_front",0.); z.detect_rear=item.value("detect_rear",0.);
        z.detect_stop=item.value("detect_stop",false);
        if (item.contains("release_ms")) z.release_ns=ns(item,"release_ms");
        z.target_mode=item.value("target_mode","");
        z.dock_side=side(item.value("dock_side","any"));
        z.moving_switch=item.value("moving_switch",false);
        z.mandatory_stop=item.value("mandatory_stop",false);
        z.signal_required=item.value("signal_required",false);
        z.yield_conflict=item.value("yield_conflict",false); z.advance_m=item.value("advance_m",0.);
        z.enabled=item.value("enabled",true); z.required=item.value("required",true);
        auto kind=item.value("detect_kind","unknown");
        if (kind=="pedestrian") z.detect_kind=TrackKind::Pedestrian;
        else if (kind=="vehicle") z.detect_kind=TrackKind::Vehicle;
        else if (kind=="forklift") z.detect_kind=TrackKind::Forklift;
        else if (kind!="unknown") throw std::invalid_argument("invalid_detection_class");
        for (auto& q:item.value("detect_polygon",json::array())) z.detect_polygon.push_back(pose(q));
        w.zones.push_back(std::move(z));
    }
    for (const auto& a:j.value("signals",json::array()))
        w.signals.push_back({header(a.at("header")),a.at("zone"),a.at("request"),a.value("mode",""),
                             id(a,"visit"),a.at("granted"),a.at("continuous"),a.at("quality_ok")});
    for (const auto& reading:j.value("dock",json::array()))
        w.dock.push_back({header(reading.at("header")),reading.at("zone"),reading.at("section"),
                          side(reading.value("side","any")),number(reading,"clearance_m")});
    for (auto& band:j.value("weather_bands",json::array())) {
        WeatherBand entry;
        if (band.contains("rain_at_least") && !band.at("rain_at_least").is_null())
            entry.rain_at_least=number(band,"rain_at_least");
        if (band.contains("visibility_at_most") && !band.at("visibility_at_most").is_null())
            entry.visibility_at_most=number(band,"visibility_at_most");
        entry.speed_limit=number(band,"speed_limit"); entry.clearance_m=number(band,"clearance_m");
        entry.headway_s=number(band,"headway_s"); entry.no_borrow=band.at("no_borrow");
        w.weather_bands.push_back(entry);
    }
    for (const auto& edge:j.value("dock_edges",json::array()))
        w.dock_edges.push_back({header(edge.at("header")),edge.at("zone"),pose(edge.at("a")),pose(edge.at("b"))});
    if (j.contains("static_centres")) {
        const auto& input=j.at("static_centres");
        w.static_centres=p2::simulation::decode_centres(input,header(input.at("header")));
    }
    for (const auto& t:j.value("tracks",json::array())) {
        Track track; track.id=t.at("id");
        auto kind=t.at("kind").get<std::string>();
        track.kind=kind=="pedestrian"?TrackKind::Pedestrian:kind=="vehicle"?TrackKind::Vehicle:
            kind=="wall"?TrackKind::Wall:kind=="forklift"?TrackKind::Forklift:TrackKind::Unknown;
        track.occluded=t.value("occluded",false);
        track.visible_fragment=t.value("visible_fragment",false);
        for (const auto& q:t.value("forecast",json::array()))
            track.forecast.push_back({number(q,"t"),pose(q.at("pose")),number(q,"uncertainty_m")});
        w.tracks.push_back(std::move(track));
    }
    for (const auto& item:j.value("departures",json::array()))
        w.confirmed_departures.insert(item.get<std::string>());
    if (j.contains("occlusion")) {
        const auto& a=j.at("occlusion");
        w.occlusion=SightLimit{a.at("event"),number(a,"verified_space_m"),number(a,"max_travel_m"),
            number(a,"max_speed_mps"),number(a,"reserve_m"),a.at("permitted"),a.at("odometry_valid"),
            number(a,"travelled_m")};
    }
    if (j.contains("weather")) {
        auto& a=j.at("weather");
        WeatherReading entry; entry.header=header(a.at("header")); entry.origin=a.at("origin");
        entry.modeled=a.at("modeled");
        if (a.contains("rain_mm_h")) entry.rain_mm_h=number(a,"rain_mm_h");
        if (a.contains("visibility_m")) entry.visibility_m=number(a,"visibility_m");
        w.weather=entry;
    }
    w.weather_required=j.value("weather_required",false);
}
json nullable(const std::optional<double>& v) { return v?json(*v):json(nullptr); }
void trace_decision(json& out,const Outcome& d) {
    auto& record=out["product"];
    record={{"commit",d.commit},{"navigation",d.nav_state},{"operation",d.operation},
            {"active",d.mission.active},{"events",json::array()},{"constraints",json::array()}};
    if (d.blockage) {
        auto& x=*d.blockage;
        record["blockage"]={{"id",x.id},{"edge",x.edge},{"detected_ns",x.detected_ns},
                           {"reason",x.reason},{"evidence",x.evidence},{"map",x.map}};
    }
    if (d.blocked_since_ns) record["blocked_since_ns"]=*d.blocked_since_ns;
    if (d.visibility) {
        auto& v=*d.visibility;
        record["visibility_wait"]={{"event",v.event},{"action_id",v.action_id},{"accepted",v.accepted},
             {"waiting",v.waiting},{"manual",v.manual},{"reason",v.reason},
             {"remaining_m",v.remaining_m},{"remaining_ms",v.remaining_ns/1000000},
             {"since_ms",v.since?json(*v.since/1000000):json(nullptr)}};
    }
    if (d.guard) {
        auto& z=*d.guard;
        record["guard"]={{"valid",z.valid},{"stop",z.stop},{"emergency",z.emergency},
                         {"cap",z.cap},{"zone",int(z.zone)},{"reason",z.reason},{"events",json::array()}};
        if (z.stop && z.valid) record["guard"]["wait_level"]=int(Risk::Wait);
        for (auto& e:z.events) record["guard"]["events"].push_back({{"section",e.section},{"object",e.object},
             {"gap",e.gap},{"cap",e.cap},{"zone",int(e.zone)},{"clearing",e.clearing}});
    }
    if (d.rules) {
        auto& c=*d.rules;
        record["ld"]={{"valid",c.valid},{"state",int(c.state)},{"station",c.station},
                      {"route_index",c.route_index},{"source_ns",c.stamp_ns},{"deadline_ns",c.expires_ns},{"reason",c.reason},
                      {"overtake",c.overtake},{"avoid",c.avoid},{"reverse",c.reverse},
                      {"left",c.borrow_left},{"right",c.borrow_right},{"speed_limit",c.speed_limit},
                      {"headway_s",c.headway_s},{"margin_m",c.margin_m},
                      {"stop",c.stop},{"events",c.events},{"visits",json::array()},{"dock",json::array()}};
        if (c.valid && c.static_centres)
            record["ld"]["static_centres"]={{"header",encode(c.static_centres->header)},
                {"tracks",p2::simulation::centre_receipt(*c.static_centres)}};
        for (auto& r:c.restrictions) record["constraints"].push_back({{"kind",rule_name(r.kind)},
            {"source",r.source},{"id",r.id},{"reason",r.reason},{"release",r.release},
            {"start",r.first_s},{"end",r.last_s},{"stop_s",nullable(r.stop_s)},
            {"stop",r.stop},{"limit_mps",nullable(r.speed_limit)},{"since_ns",r.since_ns},
            {"expires_ns",r.expires_ns},{"revision",r.revision}});
        for (auto& v:c.visits) record["ld"]["visits"].push_back({{"zone",v.zone},{"request",v.request},
            {"stop_id",v.stop_id},{"decision",v.decision},{"visit",v.visit},{"arrived_ns",v.arrived_ns},
            {"remaining_ns",v.remaining_ns},{"inside",v.inside},{"granted",v.granted},
            {"timing",v.timing},{"complete",v.complete},{"accepted_sequence",v.accepted_sequence},
            {"accepted_instance",v.accepted_instance}});
        for (auto& e:c.distances) record["ld"]["dock"].push_back({{"zone",e.zone},{"section",e.section},
            {"source",e.source},{"stamp_ns",e.stamp_ns},{"clearance_m",e.clearance_m},{"cap",nullable(e.cap)}});
    }
    if (d.motion) {
        auto& m=*d.motion;
        auto& lp=record["lp"];
        lp={{"accepted",m.accepted},{"status",int(m.result)},{"intent",intent_name(m.intent)},
            {"state",int(m.state)},{"safety",safety_name(m.safety)},{"pass",stage_name(m.pass)},
            {"reason",m.reason},{"source_ns",m.source_ns},{"expires_ns",m.expires_ns},
            {"request_stop",m.request_stop},{"previous_success",m.previous_success},
            {"observation_sequence",m.observation_sequence},
            {"path_algorithm",m.path_algorithm},{"speed_algorithm",m.speed_algorithm},
            {"solver_algorithm",m.solver_algorithm},{"diagnostics",m.diagnostics},
            {"replan",m.replan},{"target",m.target},{"block",m.block},{"station",m.station},
            {"travel_used",m.travel_used},{"travel_remaining",m.travel_remaining},
            {"at_travel_limit",m.at_travel_limit},
            {"remaining",m.remaining},{"timed",json::array()},{"scores",json::array()}};
        lp["behavior_cap_mps"]=nullable(m.behavior_cap);
        lp["terminal_s"]=nullable(m.terminal_s);
        lp["headway"]=json::array();
        for (const auto& q:m.headway) lp["headway"].push_back({
            {"object",q.object},{"merging",q.merging},{"lead_mps",q.lead_mps},
            {"available_m",q.available_m},{"original_mps",q.original_mps},
            {"limited_mps",q.limited_mps},{"continuity_mps",nullable(q.continuity_mps)}});
        for (auto& p:m.timed) lp["timed"].push_back({p.seconds,p.speed,p.acceleration,p.curvature,p.direction});
        for (auto& v:m.scores) lp["scores"].push_back({{"id",v.id},{"rejection",v.rejection},
            {"clearance",v.clearance},{"length",v.length},{"roughness",v.roughness},
            {"history",v.history},{"switch_cost",v.switch_cost},{"total",v.total},
            {"side",v.side},{"selected",v.selected}});
    }
}

void delivery(json& out,const Execution& pipeline) {
    if (pipeline.route()) {
        const auto& route=*pipeline.route();
        const auto& summary=*pipeline.summary();
        out["summary"]={{"digest",summary.digest},{"request_id",summary.request_id},
          {"distance_m",summary.distance_m},{"duration_s",nullable(summary.duration_s)},
          {"policy",int(pipeline.delivery()->policy)},{"method",int(pipeline.delivery()->method)},
          {"cost",pipeline.delivery()->total},{"segments",summary.segments.size()}};
        out["route"]={{"header",encode(route.header)},{"edges",route.edges},{"goal",encode(route.goal)}};
        for(const auto& p:route.samples) out["route"]["samples"].push_back(
            {{"pose",encode(p.pose)},{"s",p.s},{"edge",p.edge},{"speed_limit",p.speed_limit},
             {"left",p.left},{"right",p.right},{"borrow_left",p.borrow_left},{"borrow_right",p.borrow_right}});
    }
}
RerouteCommand decode_alternative(const json& cmd) {
    RerouteCommand d;
    if (!cmd.is_object()) throw std::invalid_argument("reroute_object");
    if (cmd.empty()) return d;
    d.id=cmd.at("id"); d.op=cmd.at("op"); d.actor=cmd.at("actor");
    d.source_ns=ns(cmd,"source_ms");
    d.closure_id=cmd.at("closure_id"); d.value=cmd.value("value","");
    d.recheck=cmd.value("recheck",true);
    for (const auto& a:cmd.value("forbidden",json::array())) d.forbidden.insert(a.get<std::string>());
    if (cmd.contains("ticket")) {
        const auto& t=cmd.at("ticket");
        d.ticket=RouteTicket{context(t.at("context")),t.at("request"),t.at("digest"),
                             id(t,"from_route"),ms(t,"expires_ns")};
    }
    if (cmd.contains("freeze")) {
        const auto& f=cmd.at("freeze");
        d.frozen_at_ns=ns(f,"at_ms"); d.resumed_at_ns=ns(f,"resumed_ms");
        d.wall_duration_ns=ms(f,"wall_ns");
    }
    return d;
}
json encode(const RouteReview& r) {
    json state={{"active",json::array()},{"pending",nullptr},{"ack",nullptr},{"commit",r.commit},
        {"route",r.route},{"status",r.status},{"reason",r.reason},{"locked",r.locked},{"changed",r.changed},
        {"original",{{"distance_m",r.original.distance_m},{"duration_s",nullable(r.original.duration_s)}}}};
    for (const auto& x:r.active)
        state["active"].push_back({{"id",x.id},{"map",x.map},{"edge",x.edge},{"begin",x.begin},{"end",x.end},
            {"reason",x.reason},{"evidence",x.evidence},{"detected_ns",x.detected_ns}});
    if (r.pending) {
        const auto& t=*r.pending;
        state["pending"]={{"context",encode(t.context)},{"from_route",t.from_route},{"digest",t.digest},
                           {"expires_ns",t.expires_ns},{"request",t.request}};
    }
    if (r.candidate) {
        const auto& d=*r.candidate;
        state["candidate"]={{"distance_m",d.summary.distance_m},{"duration_s",nullable(d.summary.duration_s)},
                            {"edges",d.segments.front().edges},{"digest",d.summary.digest}};
    }
    if (r.ack) {
        const auto& a=*r.ack;
        json proof={{"commit",r.commit},{"route",r.route},{"active",state["active"]},{"state",r.status},
                    {"attempts",a.attempts},{"locked",r.locked}};
        if (a.commit_review) {
            const auto& x=*a.commit_review;
            proof["commit_review"]={{"request",x.request},{"digest",x.digest},
                  {"approved",x.approved},{"ld_ready",x.ld_ready},{"lp_ready",x.lp_ready},
                  {"blocked_edge",x.blocked_edge},{"attempted",x.attempted},{"result",x.result}};
        }
        if (r.wall_duration_ns)
            proof["freeze"]={{"before_ns",*r.frozen_at_ns},{"after_ns",*r.resumed_at_ns},{"wall_ns",*r.wall_duration_ns}};
        state["ack"]={{"id",a.id},{"op",a.op},{"source_ms",a.source_ns/1000000},{"status",a.status},
                      {"reason",a.reason},{"evidence",proof}};
    }
    return state;
}
json start(Execution& pipeline,const json& msg) {
    const auto& v=msg.at("vehicle");
    Vehicle vehicle{number(v,"front"),number(v,"rear"),number(v,"left"),number(v,"right"),
                    number(v,"wheelbase"),number(v,"steer_limit_rad"),number(v,"max_speed"),number(v,"brake_mps2")};
    const auto& graph=msg.at("graph");
    MapSnapshot map{id(graph,"map"),id(graph,"scene"),{},{}};
    for (const auto& n:graph.at("nodes")) map.nodes.push_back({n.at("id"),pose(n.at("pose"))});
    for (const auto& e:graph.at("edges")) {
        Edge edge{e.at("id"),e.at("from"),e.at("to"),{},number(e,"left"),number(e,"right"),
                  number(e,"speed_limit"),e.at("borrow_left"),e.at("borrow_right"),e.at("closed")};
        for (const auto& point : e.at("center")) edge.center.push_back(pose(point));
        map.edges.push_back(std::move(edge));
    }
    const auto& r=msg.at("request");
    const RouteRequest req{header(r.at("header")),r.at("start"),r.at("goal"),pose(r.at("measured_start")),pose(r.at("destination"))};
    auto result = pipeline.prepare(map,req,vehicle,ms(msg,"now_ms"),
        msg.value("policy",0)==1?RoutePolicy::Time:RoutePolicy::Distance,{},msg.value("astar",false)?
        SearchMethod::AStar:SearchMethod::Dijkstra);
    json out={{"check",encode(result)},{"permission",encode(pipeline.permission())}};
    delivery(out,pipeline);
    return out;
}
SwitchRecord switch_request(const json& a) {
    return {a.at("region"),a.at("request"),a.at("mode"),id(a,"visit"),a.at("direction"),
            a.at("rolling"),context(a.at("context")),ms(a,"begin_ns"),ms(a,"deadline_ns")};
}
json switch_state(const std::optional<SwitchRecord>& req) {
    if (!req) return nullptr;
    const auto& r=*req;
    return {{"region",r.region},{"request",r.request},{"mode",r.mode},{"visit",r.visit},
            {"direction",r.direction},{"rolling",r.rolling},{"context",encode(r.context)},
            {"begin_ns",r.begin_ns},{"deadline_ns",r.deadline_ns}};
}
void decode_position(const json& a,Cycle& cycle) {
    if (a.contains("position_fix")) {
        const auto& fix=a.at("position_fix");
        cycle.fix=PositionFix{header(fix.at("header")),fix.at("mode"),pose(fix.at("pose")),fix.at("quality")};
    }
    if (a.contains("localization")) {
        const auto& v=a.at("localization");
        const auto& h=v.at("header");
        const auto stamp=header(h);
        cycle.position_ack=ModeResult{{stamp.context,stamp.source,stamp.instance,stamp.sequence,
             ns(h,"stamp_ms"),ns(h,"expires_ms")},switch_request(v.at("request")),
             v.at("acknowledged"),v.at("confirmed"),v.at("quality"),v.at("jump"),v.at("actual_mode")};
    }
}
SceneTime monotonic_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count();
}
json tick(Execution& pipeline,const json& msg,MotionPort* port,
          const ExecutionBinding* binding,SceneTime deadline,p2::simulation::ActorDrive& drive) {
    Cycle cycle;
    if (msg.contains("deployment")) throw std::invalid_argument("deployment_is_immutable");
    if (binding) {
        cycle.budget={monotonic_ns,deadline};
        if (ms(msg,"now_ms")!=0 || (msg.contains("controller_instance") &&
                                    !msg.at("controller_instance").is_null())) {
            cycle.controller_instance=msg.at("controller_instance").get<std::string>();
#if P2_LINUX_LP_WORKER
            p2::simulation::confirm_controller(pipeline.permission().context.task,cycle.controller_instance);
#endif
        }
    } else if (msg.contains("controller_instance"))
        throw std::invalid_argument("unbound_controller");
    cycle.motion_port=port;
    auto& in=cycle.input;
    decode_scene(msg.at("scene"),cycle.scene);
    if (msg.at("scene").contains("simulated_button")) {
        const auto& b=msg.at("scene").at("simulated_button");
        cycle.button=ButtonSample{header(b.at("header")),b.at("session"),b.at("pressed").get<bool>()};
    }
    if (msg.at("scene").contains("operation_request")) {
        auto& a=msg.at("scene").at("operation_request");
        cycle.action=OperatorMessage{header(a.at("header")),a.at("id"),a.at("action"),a.at("session"),a.at("choice")};
    }
    if (msg.at("scene").contains("probe_input")) {
        const auto& x=msg.at("scene").at("probe_input");
        cycle.probe=ProbeInput{header(x.at("header")),x.at("event"),x.at("action"),x.at("id"),
                               ns(x,"wait_ms"),x.at("cleared")};
    }
    decode_position(msg.at("scene"),cycle);
    cycle.dispatch_inhibited=msg.at("scene").value("dispatch_inhibited",false);
    cycle.position_unavailable=msg.at("scene").value("position_unavailable",false);
    cycle.reroute=decode_alternative(msg.at("scene").value("reroute",json::object()));
    if (msg.contains("stationary_ms") && !msg.at("stationary_ms").is_null())
        cycle.measured_stationary_ns=ns(msg,"stationary_ms");
    in.now_ms=ms(msg,"now_ms");
    const auto& ego=msg.at("ego");
    in.ego={header(ego.at("header")),pose(ego.at("pose")),number(ego,"speed"),ego.at("measured")};
    const auto& obs=msg.at("observations");
    in.observations={header(obs.at("header")),{},obs.at("complete")};
    if(!obs.at("objects").is_array() || !msg.at("events").is_array()) throw std::invalid_argument("arrays_required");
    for(const auto& o:obs.at("objects")) in.observations.objects.push_back(
        {o.at("id"),pose(o.at("pose")),number(o,"length"),number(o,"width"),number(o,"vx"),number(o,"vy"),o.at("dynamic")});
    for(const auto& e:msg.at("events")) {
        const std::string cmd=e.at("command");
        if(cmd!="pause" && cmd!="resume" && cmd!="cancel") throw std::invalid_argument("command");
        in.events.push_back({header(e.at("header")),cmd=="pause"?Command::Pause:
                             cmd=="resume"?Command::Resume:Command::Cancel,e.at("cause")});
    }
    const auto& r=msg.at("receipt");
    if(!r.is_null()) in.receipt=Receipt{header(r.at("header")),id(r,"grant"),r.at("accepted"),r.at("stopped"),r.at("at_goal")};
    const auto actor_drive=drive.observe(msg.at("scene"),obs,encode(pipeline.permission().context),
                                         in.now_ms,cycle.scene);
    auto d=pipeline.step(std::move(cycle));
    json out={{"permission",encode(d.permission)},{"settled",d.settled},{"pauses",d.pauses},
              {"event_results",json::array()},{"validation",encode(d.validation)},{"trajectory",nullptr}};
    out["mission"]={{"active",d.mission.active},{"pending",d.mission.pending},
                    {"completed",d.mission.completed},{"reason",d.mission.reason}};
    for (const auto& ack:d.event_results) out["event_results"].push_back(encode(ack));
    if (d.constraints) {
        const auto& c=*d.constraints;
        out["constraints"]={{"header",encode(c.header)},{"stop",c.stop},{"reason",c.reason},{"speed_limit",c.speed_limit}};
        auto& objects=out["constraints"]["objects"]=json::array();
        for (const auto& o:c.objects) objects.push_back({{"id",o.id},{"pose",encode(o.pose)},
            {"length",o.length},{"width",o.width},{"vx",o.vx},{"vy",o.vy},{"dynamic",o.dynamic}});
        if (c.stop_before_s) out["constraints"]["stop_before_s"]=*c.stop_before_s;
    }
    if(d.trajectory) {
        const auto& t=*d.trajectory;
        out["trajectory"]={{"header",encode(t.header)},{"grant",t.grant},{"behavior",name(t.behavior)},
                           {"reason",t.reason},{"points",json::array()}};
        for (const auto& p:t.points) out["trajectory"]["points"].push_back({{"pose",encode(p.pose)},{"speed",p.speed}});
    }
    trace_decision(out,d);
    if (drive.enabled()) out["product"]["actor_drive"]=actor_drive;
#if P2_LINUX_LP_WORKER
    p2::simulation::report(out["product"],d,binding);
#endif
    if (port) out["product"]["lp_held_plan_checked"]=d.restarted_hold_valid;
    const auto manual=[](const Takeover& t) {
        return json{{"session",t.id},{"before",encode(t.before)},{"after",encode(t.after)},
                    {"returned",t.returned},{"displaced",t.moved},{"offset_m",t.offset_m},{"turn_rad",t.turn_rad}};
    };
    if (d.manual) out["product"]["takeover"]=manual(*d.manual);
    if (d.intervention) {
        auto& r=*d.intervention;
        out["product"]["operation_reply"]={{"id",r.id},{"action",r.action},{"session",r.session},
                {"accepted",r.accepted},{"reason",r.reason},{"relocalized",r.relocalized},{"source_ms",r.at},
                {"takeover",r.transfer?manual(*r.transfer):json(nullptr)}};
    }
    for (auto& h:d.holds) {
        out["product"]["interlocks"].push_back({{"id",h.key.event},{"section",h.key.section},{"source",h.key.source},
              {"reason",h.why},{"level",int(h.risk)},{"since_ns",h.since_ns},{"cleared",h.cleared},
              {"impact",h.impact},{"remedy",h.remedy},{"clear_when",h.clear_when}});
    }
    if (d.outage) {
        const auto& t=*d.outage;
        out["product"]["outage"]={{"channel",t.channel},{"since_ms",t.since},{"frames",t.frames},
            {"restored_ms",t.restored?json(*t.restored):json(nullptr)},{"locked",t.locked},
            {"released",t.released},{"level",t.locked?3:2}};
    }
    if (d.positioning) {
        const auto& t=*d.positioning;
        out["product"]["localization"]={{"pending",switch_state(t.pending)},{"confirmed",switch_state(t.confirmed)},
            {"mode",t.mode},{"result",t.result},{"authorized",t.authorized}};
    }
    if (d.review && (msg.at("scene").contains("reroute") || !d.review->active.empty() || d.review->changed)) {
        out["product"]["reroute"]=encode(*d.review);
        if (d.review->changed) delivery(out,pipeline);
    }
    return out;
}
}
int main() {
    TraceClock trace;
    std::unique_ptr<ExecutionBinding> binding;
#if P2_LINUX_LP_WORKER
    std::optional<p2::simulation::Installation> installation;
#endif
    p2::product::Execution pipeline(&trace);
    std::unique_ptr<MotionPort> endpoint;
    std::string line;
    p2::simulation::ActorDrive drive;
    bool static_centres=false;
    bool first=true;
    while(std::getline(std::cin,line)) {
        try {
            const auto begin=Clock::now();
            trace.elapsed=json::object();
            auto msg=json::parse(line);
            if(id(msg,"version")!=p2::schema_version || msg.at("op")!=(first?"start":"step"))
                throw std::invalid_argument("unexpected_message");
            if (first) drive.start(msg);
            else if (msg.contains("actor_drive")) throw std::invalid_argument("drive_session_fixed");
            if (first) static_centres=msg.value("static_centres",false);
            else if (static_centres!=msg.at("scene").contains("static_centres"))
                throw std::invalid_argument("static_centres_session_mismatch");
            const bool exit=!first && msg.at("scene").value("lp_exit",false);
            const bool block=!first && msg.at("scene").value("lp_block",false);
            if ((exit || block) && !endpoint) throw std::invalid_argument("unbound_lp_fault");
            if (first && msg.contains("deployment")) {
#if P2_LINUX_LP_WORKER
                if (ms(msg,"now_ms")!=0) throw std::invalid_argument("nonzero_deployment_start");
                const auto& h=msg.at("request").at("header");
                installation=p2::simulation::install(msg.at("deployment"),context(h.at("context")).task);
                if (installation->resume_speed &&
                    (!msg.contains("private_lp") || msg.at("private_lp")!=json{{"restart",false}}))
                    throw std::invalid_argument("speed_handover_requires_bound_worker");
                binding=std::make_unique<p2::simulation::Installed>(*installation);
                if (auto ok=pipeline.bind(*binding); !ok.ok) throw std::invalid_argument(ok.reason);
#else
                throw std::invalid_argument("deployment_requires_linux");
#endif
            }
            if (first && msg.contains("private_lp")) {
#if P2_LINUX_LP_WORKER
                endpoint=std::make_unique<p2::simulation::IsolatedLP>();
#else
                throw std::invalid_argument("isolated_lp_requires_linux");
#endif
            }
#if P2_LINUX_LP_WORKER
            auto* worker=static_cast<p2::simulation::IsolatedLP*>(endpoint.get());
            if (!first && worker) worker->prepare(ms(msg,"now_ms"),exit,block);
#endif
            const auto deadline=std::chrono::duration_cast<std::chrono::nanoseconds>(
                begin.time_since_epoch()).count()+32*scene_ms;
            auto reply=first?start(pipeline,msg):tick(pipeline,msg,endpoint.get(),binding.get(),deadline,drive);
            if (first && drive.enabled()) reply["actor_drive"]=p2::simulation::ActorDrive::protocol;
            if (first && static_centres) reply["static_centres"]=true;
            if (first) reply["deployment"]=nullptr;
#if P2_LINUX_LP_WORKER
            if (first && installation) reply["deployment"]=p2::simulation::describe(*installation);
            if (worker) {
                if (first) worker->initialize(pipeline.permission().context,pipeline.last_commit(),
                                             msg.at("private_lp").at("restart"),
                                             msg.at("private_lp").value("timeout_trial",false),
                                             installation ? &*installation : nullptr);
                auto& info=first?reply:reply["product"];
                info["lp_instance"]=worker->trace();
            }
#endif
            first=false;
            reply["now_ms"]=ms(msg,"now_ms");
            reply["version"]=p2::schema_version;
            reply["elapsed_us"]=trace.elapsed;
            reply["compute_us"]=std::chrono::duration<double,std::micro>(Clock::now()-begin).count();
            std::cout<<reply.dump()<<std::endl;
        } catch(const std::exception& error) {
            std::cout<<json{{"error",error.what()}}.dump()<<std::endl;
            return 2;
        }
    }
}
