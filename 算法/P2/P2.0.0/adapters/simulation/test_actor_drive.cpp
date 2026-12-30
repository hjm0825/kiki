#include "actor_drive.hpp"
#include <stdexcept>
#include <string>

namespace {
using namespace p2::product;
using Json=nlohmann::json;
using DriveChannel=p2::simulation::ActorDrive;
const Json ctx=Json::parse(R"({"ego":"Ego_001","task":"one","epoch":7,"stage":1,"map":1,"scene":2,"vehicle":3,"route":4,"segment":5,"composition":6})");
void check(bool ok) { if (!ok) throw std::runtime_error("actor drive"); }
struct Sample {
    World world{};
    Json scene,obs;
    int t;
    Sample(int time,bool connected=false): t(time) {
        const auto speed=connected?1.:0.;
        Json message={{"source",DriveChannel::protocol},{"token","one"},{"epoch",7},{"actor_id",3221225494u},
            {"created_ms",0},{"source_ms",t},{"expires_ms",t+50},{"sequence",t/50+1},
            {"speed_mps",speed},{"displacement_m",speed*.05},{"connected",connected}};
        scene["actor_drive"]=message;
        Json actor={{"id","3221225494"},{"dynamic",true},{"kind","vehicle"},{"vx",speed},{"vy",0.},
                    {"length",2.58},{"width",1.42},{"pose",{{"x",20.},{"y",0.},{"yaw",0.}}}};
        obs={{"complete",true},{"objects",Json::array({actor})},
             {"header",{{"source","perception"},{"instance","one"},{"context",ctx},
                        {"sequence",t/50+1},{"stamp_ms",t},{"version",1},{"expires_ms",t+100}}}};
        Track v; v.id="3221225494"; v.kind=TrackKind::Vehicle;
        world.tracks.push_back(v);
    }
    Json call(DriveChannel& source) {
        // Match the positive-integer representation at the private wire.
        return source.observe(Json::parse(scene.dump()),Json::parse(obs.dump()),ctx,t,world);
    }
    void check_call(DriveChannel& d,const std::string& expected) {
        const auto r=call(d);
        check(r.at("state")==expected && r.at("at_ms")==t);
        check(r.at("mapped")== (expected=="open"));
        for (const auto& x:world.tracks)
            check(x.halt==(expected=="open" ? HaltReason::Disabled : HaltReason::Unknown));
    }
};
DriveChannel session() {
    DriveChannel d;
    d.start({{"actor_drive",DriveChannel::protocol}});
    Sample(50,true).check_call(d,"connected");
    Sample(100).check_call(d,"pending");
    return d;
}
template<class Edit>
void negative(Edit edit) {
    auto d=session();
    Sample x(150);
    edit(x);
    x.check_call(d,"rejected");
    Sample(200).check_call(d,"pending");
}
}
int main() {
    DriveChannel unbound;
    bool refused=false;
    try {Sample(50).call(unbound);} catch (const std::invalid_argument&) {refused=true;}
    check(refused);
    for (const auto& key:{"private_lp","static_centres"}) {
        refused=false;
        try {DriveChannel d; d.start({{"actor_drive",DriveChannel::protocol},{key,true}});}
        catch (const std::invalid_argument&) {refused=true;}
        check(refused);
    }
    DriveChannel initial;
    initial.start({{"actor_drive",DriveChannel::protocol}});
    Sample(50).check_call(initial,"rejected");
    // A complete packet from a different visit must not inherit the two samples.
    for (const auto* key:{"task","epoch","route","scene","composition"}) {
        auto saved=session();
        Sample incoming(150);
        auto foreign=ctx;
        if (std::string(key)=="task") {
            foreign[key]="two";
            incoming.scene["actor_drive"]["token"]="two";
            incoming.obs["header"]["instance"]="two";
        } else {
            foreign[key]=42u;
            if (std::string(key)=="epoch") incoming.scene["actor_drive"]["epoch"]=42u;
        }
        incoming.obs["header"]["context"]=foreign;
        const auto rejected=saved.observe(Json::parse(incoming.scene.dump()),Json::parse(incoming.obs.dump()),
                                          foreign,incoming.t,incoming.world);
        check(rejected.at("state")=="rejected" && !rejected.at("mapped").get<bool>());
        check(incoming.world.tracks.front().halt==HaltReason::Unknown);
        Sample(200).check_call(saved,"pending");
        Sample(250).check_call(saved,"open");
    }
    auto d=session();
    Sample(150).check_call(d,"open");
    Sample missing(200);
    missing.scene["actor_drive"]=nullptr;
    missing.check_call(d,"absent");
    Sample(250).check_call(d,"pending");
    Sample(300).check_call(d,"open");
    Sample(350,true).check_call(d,"connected");
    Sample(400).check_call(d,"pending");
    Sample(500).check_call(d,"pending");
    Sample(500).check_call(d,"rejected");
    Sample(550).check_call(d,"pending");
    for (const auto& key:{"epoch","source_ms","sequence","expires_ms","actor_id","created_ms",
                          "connected","speed_mps","displacement_m","token","source"}) {
        negative([&](Sample& s){ s.scene["actor_drive"].erase(key); });
    }
    for (const auto& key:{"epoch","source_ms","sequence","expires_ms","actor_id","created_ms"})
        negative([&](Sample& s){ s.scene["actor_drive"][key]=false; });
    negative([](Sample& s){ s.scene["actor_drive"]["token"]="old"; });
    negative([](Sample& s){ s.scene["actor_drive"]["epoch"]=8; });
    negative([](Sample& s){ s.scene["actor_drive"]["expires_ms"]=150; });
    negative([](Sample& s){ s.scene["actor_drive"]["source_ms"]=100; });
    negative([](Sample& s){ s.scene["actor_drive"]["sequence"]=3; });
    negative([](Sample& s){ s.scene["actor_drive"]["created_ms"]=100; });
    negative([](Sample& s){ s.scene["actor_drive"]["source"]="event"; });
    negative([](Sample& s){ s.scene["actor_drive"]["reason"]="disabled"; });
    negative([](Sample& s){ s.scene["actor_drive"]["speed_mps"]=1.e-12; });
    negative([](Sample& s){ s.scene["actor_drive"]["displacement_m"]=1.e-12; });
    negative([](Sample& s){ s.scene["actor_drive"]["connected"]=0; });
    negative([](Sample& s){ s.obs["header"]["context"]["task"]="foreign"; });
    negative([](Sample& s){ s.obs["header"]["stamp_ms"]=100; });
    negative([](Sample& s){ s.obs["header"]["expires_ms"]=150; });
    negative([](Sample& s){ s.obs["objects"][0]["dynamic"]=false; });
    negative([](Sample& s){ s.obs["objects"][0]["kind"]="static"; });
    negative([](Sample& s){ s.obs["objects"][0]["vx"]=1.e-12; });
    negative([](Sample& s){ s.obs["objects"][0]["pose"]["x"]=20.001; });
    negative([](Sample& s){ s.obs["objects"][0]["length"]=3.; });
    negative([](Sample& s){ s.obs["objects"].clear(); });
    negative([](Sample& s){ s.obs["complete"]=false; });
    negative([](Sample& s){ auto obj=s.obs["objects"][0]; s.obs["objects"].push_back(obj); });
    negative([](Sample& s){ auto v=s.world.tracks.front(); s.world.tracks.push_back(v); });
    negative([](Sample& s){ s.world.tracks.front().visible_fragment=true; });
    negative([](Sample& s){ s.world.tracks.front().occluded=true; });
    negative([](Sample& s){ s.world.tracks.front().kind=TrackKind::Pedestrian; });
    negative([](Sample& s){ s.world.tracks.clear(); });
    negative([](Sample& s){
        s.world.tracks.front().id="3221225496";
        s.obs["objects"][0]["id"]="3221225496";
        s.scene["actor_drive"]["actor_id"]=3221225496u;
    });
}
