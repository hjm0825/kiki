#include "product_fixture.hpp"
#include "check.hpp"
#include <algorithm>
#include <cmath>
#include <limits>

using namespace product_fixture;
namespace {
void static_centres_are_consumed_per_observation() {
    World w=make();
    tick(w);
    w.observations.objects={{"18",{148.,331.,0.},2.,0.1,0.,0.,false}};
    Track seen;
    seen.id="18"; seen.visible_fragment=true;
    w.tracks={seen};
    StaticCentreTrack input{"18",1.,{}};
    for (int i=0;i<=100;++i) input.points.push_back({50+i*100,148.,331.,.5});
    w.static_centres=StaticCentres{header(w,"static_centres"),"map",{input}};
    Rules rules;
    auto good=rules.evaluate(w);
    CHECK(good.valid && good.static_centres && good.static_centres->tracks.size()==1);
    const auto& entry=good.static_centres->tracks.front();
    CHECK(entry.id=="18" && entry.count==101 && entry.first.stamp_ms==50 && entry.last_ms==10050);
    const auto deny=[&](auto mutate) {
        auto bad=w;
        mutate(bad);
        auto result=Rules{}.evaluate(bad);
        CHECK(!result.valid && result.stop && !result.static_centres);
    };
    deny([](auto& x){ x.static_centres->header.context.scene++; });
    deny([](auto& x){ x.static_centres->header.sequence--; });
    deny([](auto& x){ x.static_centres->header.stamp_ms=0; });
    deny([](auto& x){ x.static_centres->header.expires_ms=50; });
    deny([](auto& x){ x.static_centres->header.source="perception"; });
    deny([](auto& x){ x.static_centres->frame="base_link"; });
    deny([](auto& x){ x.static_centres->tracks.front().id="19"; });
    deny([](auto& x){ x.static_centres->tracks.front().points.pop_back(); });
    deny([](auto& x){ x.static_centres->tracks.front().points[49].stamp_ms++; });
    deny([](auto& x){ x.static_centres->tracks.front().points[50].x+=.0001; });
    deny([](auto& x){ x.static_centres->tracks.front().points[100].z=0.; });
    deny([](auto& x){ x.static_centres->tracks.clear(); });
    deny([](auto& x){ x.tracks.front().occluded=true; });
    deny([](auto& x){ x.tracks.front().visible_fragment=false; });
    deny([](auto& x){ x.tracks.front().forecast.push_back({0.,{148.,331.,0.},0.}); });
    tick(w);
    w.observations.objects.clear();
    w.tracks.clear();
    w.static_centres->header=header(w,"static_centres");
    CHECK(!Rules{}.evaluate(w).valid); // old body, even under a new header
    w.static_centres->tracks.clear();
    auto gap=rules.evaluate(w);
    CHECK(gap.valid && gap.static_centres && gap.static_centres->tracks.empty());
    auto next=make();
    CHECK(!Rules{}.evaluate(next).static_centres);
}

void clock_grid_and_scope() {
    for (Millis dt : {499,500,501}) {
        World w = make();
        w.ego.header.expires_ms = w.observations.header.expires_ms = 600;
        w.now_ns = dt*scene_ms;
        CHECK(Rules{}.evaluate(w).valid == (dt < 500));
    }
    World w = make();
    Rules rules;
    CHECK(rules.evaluate(w).valid);
    CHECK(!rules.evaluate(w).valid);
    tick(w);
    CHECK(rules.evaluate(w).valid);
    w.now_ns = 0;
    CHECK(!rules.evaluate(w).valid);
    w = make();
    w.road = RoadUse::Unknown;
    CHECK(!Rules{}.evaluate(w).valid);
    w.road = RoadUse::OpenYard;
    CHECK(!Rules{}.evaluate(w).valid);
    w.yard_full_width = true;
    CHECK(Rules{}.evaluate(w).borrow_right);
    w.road = RoadUse::Marked;
    w.left_opposing = true;
    CHECK(!Rules{}.evaluate(w).borrow_left);
    w.allow_opposing = true;
    CHECK(Rules{}.evaluate(w).borrow_left && !Rules{}.evaluate(w).overtake);
    w.grid_required = true;
    CHECK(!Rules{}.evaluate(w).valid);
    GridObservation g{header(w,"occupancy"),{0.,0.,1.5707963267948966},
                      0.1,5,1,{-1,64,65,99,100},65,1,true};
    std::vector<Object> cells;
    CHECK(normalize_grid(g,w.permission.context,0,cells).ok);
    CHECK(cells.size()==2 && cells.front().length==0.1);
    CHECK(std::abs(cells[1].pose.y - 0.35)<1e-8);
    CHECK(std::abs(cells[1].length-0.3)<1e-8);
    g.cells.back() = 101;
    CHECK(!normalize_grid(g,w.permission.context,0,cells).ok && cells.size()==2);
    g.cells.assign(4001,100); g.width=4001;
    CHECK(normalize_grid(g,w.permission.context,0,cells).ok && cells.size()==3);
    CHECK(std::abs(cells.back().length-400.1)<1e-8);
    g.transform_valid=false;
    CHECK(!normalize_grid(g,w.permission.context,0,cells).ok);
}

void traffic_visits_and_authority() {
    World w = make();
    auto z = zone(RuleKind::Traffic,"A",10.);
    z.first_s = 1.;
    z.stops.push_back({"A2","other_edge",12.});
    w.zones = {z};
    Rules rules;
    const auto approach = rules.evaluate(w);
    CHECK(approach.valid && !approach.stop && approach.stop_before_s==10.);
    CHECK(!approach.visits[0].inside);
    tick(w);
    w.ego.pose.x += 1.;
    auto entering = rules.evaluate(w);
    CHECK(entering.valid && entering.visits[0].stop_id=="A1");
    auto early = reply(w,entering.visits[0],"traffic");
    early.header.stamp_ms=0;
    auto wrong = early; wrong.zone="B";
    w.signals = {early, wrong, reply(w,entering.visits[0],"nocheck"),
                 reply(w,entering.visits[0],"crosscheck_control")};
    tick(w);
    CHECK(rules.evaluate(w).stop_before_s==10.);
    tick(w);
    const auto permit = reply(w,entering.visits[0],"traffic");
    w.signals = {permit};
    const auto go = rules.evaluate(w);
    CHECK(go.valid && !go.stop_before_s && go.visits[0].granted);
    CHECK(go.visits[0].accepted_sequence==permit.header.sequence &&
          go.visits[0].accepted_instance==permit.header.instance);
    tick(w);
    w.signals.clear();
    CHECK(!rules.evaluate(w).stop_before_s);
    tick(w);
    w.ego.pose.x=175.;
    CHECK(rules.evaluate(w).visits.empty());
    tick(w);
    w.ego.pose.x=150.;
    w.signals={permit};
    const auto again = rules.evaluate(w);
    CHECK(again.valid && again.stop && again.visits[0].visit != entering.visits[0].visit);
    tick(w);
    w.signals={reply(w,again.visits[0],"traffic")};
    w.stop_requested=true;
    CHECK(rules.evaluate(w).stop);
    tick(w);
    w.stop_requested=false;
    CHECK(!rules.evaluate(w).stop);
    tick(w,5000);
    CHECK(rules.evaluate(w).stop);
    w.zones.front().stops.back().edge="road";
    CHECK(!Rules{}.evaluate(w).valid);
    w.zones = {zone(RuleKind::UnknownLegacy)};
    CHECK(!Rules{}.evaluate(w).valid);
}

void wait_signal_and_localization() {
    World w=make();
    auto map = zone(RuleKind::MapWait,"map");
    map.wait_ns = scene_second;
    auto crossing = zone(RuleKind::Junction,"west");
    crossing.junction = Intersection::Controlled;
    crossing.mandatory_stop=true;
    crossing.wait_ns = 2*scene_second;
    auto loc = zone(RuleKind::Localization,"loc");
    loc.target_mode="indoor";
    w.zones={map,crossing,loc};
    Rules rules;
    CHECK(rules.evaluate(w).stop);
    tick(w,2000);
    stopped(w);
    w.control->header.source="c1";
    const auto start=rules.evaluate(w);
    CHECK(start.stop && start.visits[0].remaining_ns==scene_second);
    tick(w,0);
    stopped(w);
    CHECK(rules.evaluate(w).visits[0].remaining_ns==scene_second);
    tick(w,1000); stopped(w);
    auto middle = rules.evaluate(w);
    CHECK(middle.stop && middle.visits[0].complete && !middle.visits[1].complete);
    tick(w,1000); stopped(w);
    auto signal=reply(w,middle.visits[1],"signal");
    auto switch_ok=reply(w,middle.visits[2],"localization");
    switch_ok.mode="indoor"; switch_ok.continuous=false;
    w.signals={signal,switch_ok};
    CHECK(rules.evaluate(w).stop);
    tick(w); stopped(w);
    switch_ok=reply(w,middle.visits[2],"localization");
    switch_ok.mode="indoor";
    w.signals={switch_ok};
    CHECK(!rules.evaluate(w).stop);
    tick(w); stopped(w);
    w.zones[1].yield_conflict=true;
    CHECK(rules.evaluate(w).stop);
    w.zones={map};
    w.zones[0].vehicle_type="forklift";
    w.vehicle_type="tractor";
    CHECK(!Rules{}.evaluate(w).stop);
    w.zones={loc}; w.zones.front().moving_switch=true;
    w.control.reset();
    const auto now=Rules{}.evaluate(w);
    CHECK(now.valid && now.stop);
}

void rolling_localization() {
    auto initial = [] {
        auto w=make();
        w.ego.speed=1.2;
        auto z=zone(RuleKind::Localization,"loc");
        z.target_mode="indoor"; z.moving_switch=true; z.stops.clear();
        w.zones={z};
        w.signals={{header(w,"localization_current"),"loc","","outdoor",0,false,true,true}};
        return w;
    };
    auto w=initial();
    Rules rules;
    w.signals.front().header.expires_ms=75;
    const auto start=rules.evaluate(w);
    CHECK(start.valid && !start.stop && !start.stop_before_s && start.header.expires_ms==75);
    CHECK(start.visits.size()==1 && !start.visits.front().granted &&
          start.visits.front().decision=="rolling_handover" && !start.visits.front().accepted_sequence);
    const auto visit=start.visits.front();
    tick(w);
    auto current=reply(w,visit,"localization_current");
    current.mode="outdoor"; current.granted=false;
    w.signals={current};
    const auto pending=rules.evaluate(w);
    CHECK(pending.valid && !pending.stop && !pending.visits.front().granted);
    tick(w);
    auto ack=reply(w,visit,"localization");
    ack.mode="indoor"; w.signals={ack};
    const auto switched=rules.evaluate(w);
    CHECK(switched.valid && !switched.stop && switched.visits.front().granted);
    CHECK(switched.visits.front().accepted_sequence==w.ego.header.sequence);
    tick(w); w.signals.clear();
    CHECK(rules.evaluate(w).stop); // target ACK TTL is not a new measured fix

    for (int i=0;i<15;++i) {
        auto v=initial(); Rules r;
        const auto first=r.evaluate(v);
        CHECK(!first.stop);
        tick(v);
        auto old=reply(v,first.visits.front(),"localization_current");
        old.mode="outdoor"; old.granted=false;
        switch (i) {
        case 0: old.header.instance="other";break;
        case 1: old.visit=0;break;
        case 2: old.request.clear();break;
        case 3: old.quality_ok=false;break;
        case 4: old.continuous=false;break;
        case 5: old.mode="indoor";break;
        case 6: old.granted=true;break;
        case 7: --old.header.sequence;break;
        case 8: old.header.stamp_ms=0;break;
        case 9: old.header.expires_ms=50;break;
        case 10: ++old.header.context.route;break;
        case 11: old.zone="other";break;
        case 12: old.header.source="localization";break;
        case 13: v.stop_requested=true;break;
        case 14: v.localization_invalid=true;break;
        }
        v.signals={old};
        const auto rejected=r.evaluate(v);
        CHECK(rejected.stop && (rejected.visits.empty() || !rejected.visits.front().granted));
    }
    w=initial();
    w.signals.push_back(w.signals.front());
    CHECK(!Rules{}.evaluate(w).valid);
    w=initial(); w.zones[0].moving_switch=false;
    w.zones[0].stops=zone(RuleKind::Localization,"loc").stops;
    CHECK(Rules{}.evaluate(w).stop);
    w=initial(); w.zones.push_back(zone(RuleKind::Traffic,"traffic"));
    CHECK(Rules{}.evaluate(w).stop);
    w=initial(); w.zones[0].speed_limit=.25;
    const auto limited=Rules{}.evaluate(w);
    CHECK(limited.valid && limited.speed_limit==.25);
}

void dock_and_weather() {
    for (auto pair : {std::make_pair(0.05,0.),{0.35,0.1},{0.50,0.3},{1.,0.5}}) {
        CHECK(dock_limit(pair.first)==pair.second);
        CHECK(dock_limit(std::nextafter(pair.first,2.)).value_or(1.)>pair.second);
    }
    World w=make();
    w.sections.push_back({"trailer",{135.,330.,0.},w.vehicle,0.});
    w.zones={zone(RuleKind::Dock,"D")};
    w.dock={{header(w,"left_sensor"),"D",w.permission.context.ego,SectionSide::Left,0.7}};
    CHECK(!Rules{}.evaluate(w).valid);
    w.dock.push_back({header(w,"right_sensor"),"D","trailer",SectionSide::Right,0.35});
    auto dock=Rules{}.evaluate(w);
    CHECK(dock.valid && dock.speed_limit==0.1 && dock.distances.front().section=="trailer");
    w.zones[0].dock_side=SectionSide::Left;
    CHECK(!Rules{}.evaluate(w).valid);
    w.dock_edges.push_back({header(w,"edge"),"D",{130.,331.2,0.},{136.,331.2,0.}});
    CHECK(Rules{}.evaluate(w).speed_limit==0.3);
    w.dock_edges[0].a.y=w.dock_edges[0].b.y=330.7;
    CHECK(Rules{}.evaluate(w).stop);
    w.dock_edges[0].a.y=w.dock_edges[0].b.y=331.2;
    w.weather_required=true;
    CHECK(!Rules{}.evaluate(w).valid);
    w.weather={header(w,"environment"),"native",12.,20.,false};
    w.weather_bands={{10.,{},0.25,0.12,2.,true},{{},50.,0.2,0.16,2.5,false}};
    auto wet=Rules{}.evaluate(w);
    CHECK(wet.valid && wet.speed_limit==0.2 && wet.margin_m==0.16 && wet.headway_s==2.5);
    CHECK(!wet.borrow_left);
    w.weather->rain_mm_h=0.; w.weather->visibility_m=1000.;
    CHECK(Rules{}.evaluate(w).speed_limit==0.3);
    w.weather->header.expires_ms=0;
    CHECK(!Rules{}.evaluate(w).valid);
}

void regional_and_channel() {
    World w=make();
    auto z=zone(RuleKind::ObsCheck,"gate");
    z.detect_kind=TrackKind::Pedestrian;
    z.detect_left=5.; z.detect_front=5.;
    z.detect_stop=true; z.no_avoid=true; z.release_ns=500*scene_ms;
    w.zones={z,zone(RuleKind::Traffic,"A")};
    w.observations.objects={{"person",{142.,333.,0.},0.4,0.4,0.,0.,true}};
    w.tracks={{"person",TrackKind::Pedestrian,HaltReason::Unknown,{},false}};
    Rules rules;
    auto c=rules.evaluate(w);
    CHECK(c.valid && c.stop && !c.avoid && c.restrictions.size()==2);
    tick(w);
    w.signals={reply(w,c.visits[1],"traffic")};
    CHECK(rules.evaluate(w).stop);
    tick(w);
    w.observations.objects.clear(); w.tracks.clear();
    CHECK(rules.evaluate(w).stop);
    tick(w,600);
    CHECK(rules.evaluate(w).stop);
    tick(w);
    w.confirmed_departures.insert("person");
    CHECK(rules.evaluate(w).stop);
    tick(w,499);
    CHECK(rules.evaluate(w).stop);
    tick(w,1);
    CHECK(!rules.evaluate(w).stop);
    w.zones[0].enabled=false;
    CHECK(!Rules{}.evaluate(w).valid);

    w=make();
    for (auto& p:w.route.samples) p.left=p.right=3.;
    w.observations.objects={{"left",{180.,332.,0.},1.,2.,0.,0.,false}};
    CHECK(Rules{}.evaluate(w).passages.empty());
    w.observations.objects.push_back({"right",{180.,328.,0.},1.,2.,0.,0.,false});
    c=Rules{}.evaluate(w);
    CHECK(c.passages.size()==1 && c.passages[0].geometric);
    CHECK(c.passages[0].kinematic==EvidenceState::Unassessed);
    w.observations.objects[0].pose.y=331.6;
    c=Rules{}.evaluate(w);
    CHECK(!c.passages[0].geometric && c.state==SceneState::Blocked && c.stop_before_s);
    // A small visible corner can form an unusable slit while a legal
    // left-hand strip is still open. Removing permission seals it.
    auto sliver=make();
    sliver.observations.objects={{"corner",{180.,330.2,0.},0.5,0.2,0.,0.,false}};
    auto permission=Rules{}.evaluate(sliver);
    CHECK(permission.valid && permission.passages.empty() && !permission.stop_before_s);
    for (auto& point:sliver.route.samples) point.borrow_left=false;
    permission=Rules{}.evaluate(sliver);
    CHECK(permission.valid && permission.stop_before_s && permission.state==SceneState::Blocked);
    w.observations.objects={{"peer",{148.,330.,3.14},2.,1.,-0.2,0.,true}};
    auto meeting=zone(RuleKind::Meeting,"narrow");
    meeting.target_mode="peer";
    w.zones={meeting};
    w.negotiation=MeetingClaim{header(w,"dispatch"),"narrow","peer",1,true,true,true};
    CHECK(Rules{}.evaluate(w).stop);
    w.negotiation->link_ok=false;
    CHECK(Rules{}.evaluate(w).visits[0].decision=="local_observations");
}
} // namespace
int main() {
    static_centres_are_consumed_per_observation();
    clock_grid_and_scope();
    traffic_visits_and_authority();
    wait_signal_and_localization();
    rolling_localization();
    dock_and_weather();
    regional_and_channel();
}
