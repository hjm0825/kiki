// Private, line-delimited v1 channel between the S SDK adapter and one pure planner.
// There is no chassis or ROS publisher in this process.
#include <p2/pipeline.hpp>
#include <nlohmann/json.hpp>
#include <chrono>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
using namespace p2;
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
json start(Pipeline& pipeline,const json& msg) {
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
    auto result = pipeline.prepare(map,req,vehicle,ms(msg,"now_ms"));
    json out={{"check",encode(result)},{"permission",encode(pipeline.permission())}};
    if (pipeline.route()) {
        const auto& route=*pipeline.route();
        out["route"]={{"header",encode(route.header)},{"edges",route.edges},{"goal",encode(route.goal)}};
        for(const auto& p:route.samples) out["route"]["samples"].push_back(
            {{"pose",encode(p.pose)},{"s",p.s},{"edge",p.edge},{"speed_limit",p.speed_limit},
             {"left",p.left},{"right",p.right},{"borrow_left",p.borrow_left},{"borrow_right",p.borrow_right}});
    }
    return out;
}
json tick(Pipeline& pipeline,const json& msg) {
    Snapshot in;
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
    auto d=pipeline.step(in);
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
    return out;
}
}
int main() {
    TraceClock trace;
    p2::Pipeline pipeline(&trace);
    std::string line;
    bool first=true;
    while(std::getline(std::cin,line)) {
        try {
            const auto begin=Clock::now();
            trace.elapsed=json::object();
            auto msg=json::parse(line);
            if(id(msg,"version")!=p2::schema_version || msg.at("op")!=(first?"start":"step"))
                throw std::invalid_argument("unexpected_message");
            auto reply=first?start(pipeline,msg):tick(pipeline,msg);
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
