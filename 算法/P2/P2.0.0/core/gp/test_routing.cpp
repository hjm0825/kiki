#include "check.hpp"
#include <p2/routing.hpp>
#include <p2/closures.hpp>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <iterator>

using namespace p2;
using namespace p2::product;
namespace {
Vehicle vehicle{2.3,.5,.75,.75,1.7,.5,2.,1.};
RoutingRequest query(const RoadNetwork& net,const std::string& from,const std::string& to) {
    const auto pose = [&](const std::string& node){
        const auto it=std::find_if(net.graph.nodes.begin(),net.graph.nodes.end(),[&](const auto& n){return n.id==node;});
        CHECK(it!=net.graph.nodes.end());
        return it->pose;
    };
    RoutingRequest r;
    r.context={"ego","test",1,1,net.graph.map,net.graph.scene,1,1,1,1};
    r.request_id="r1";
    r.start=from;
    r.measured_start=pose(from);
    RouteTarget goal;
    goal.id="goal";
    goal.node=to;
    goal.pose=pose(to);
    goal.action=TargetAction::Finish;
    r.targets.push_back(goal);
    r.expires_ns=1000000000;
    return r;
}
void pilot(const std::string& dir) {
    for (const auto format : {MapFormat::GeoJson,MapFormat::OpenDrive}) {
        MapStore store;
        const std::string name=format==MapFormat::GeoJson ? "effective.json" : "roads.xodr";
        std::ifstream f(dir+"/"+name,std::ios::binary);
        CHECK(f.good());
        const std::string raw{std::istreambuf_iterator<char>(f),std::istreambuf_iterator<char>()};
        CHECK(store.load(format,raw).ok);
        const auto net=store.snapshot();
        auto edge = [&](const std::string& id) -> const Edge& {
            const auto& edges=net->graph.edges;
            const auto it=std::find_if(edges.begin(),edges.end(),[&](const auto& e){return e.id==id;});
            CHECK(it!=edges.end());
            return *it;
        };
        auto r=query(*net,edge("pilot_in").from,edge("pilot_out").to);
        {
            ClosureSession closure;
            const auto first=plan(*net,r,vehicle,{},0);
            CHECK(first.status.ok);
            Observations scan{{r.context,"perception","camera",1,0,100},
                              {{"wall",{205.,510.,0.},2.,6.,0.,0.,false}},true};
            auto projected=closure.project(*net,*first.delivery,scan,"blocked:wall",0);
            CHECK(projected.status.ok && projected.edge=="pilot_a" && projected.object=="wall");
            CHECK(std::abs(projected.begin-.12)<1e-8 && std::abs(projected.end-.20)<1e-8);
            CHECK(!closure.project(*net,*first.delivery,scan,"blocked:wall",100000000).status.ok);
            scan.objects.push_back({"second",{178.,510.,0.},2.,6.,0.,0.,false});
            CHECK(!closure.project(*net,*first.delivery,scan,"ambiguous",0).status.ok);
            CHECK(closure.project(*net,*first.delivery,scan,"blocked:wall",0).edge=="pilot_a");
            scan.objects.front().vx=.8;
            CHECK(!closure.project(*net,*first.delivery,scan,"wall",0).status.ok);
            RoadBlockage b{"wall-id",projected.edge,"confirmed",net->graph.map,projected.begin,
                            projected.end,0,"observation"};
            CHECK(closure.confirm(*net,b,0).ok && closure.confirm(*net,b,1).ok);
            CHECK(closure.log().size()==1);
            b.end=.4;
            CHECK(!closure.confirm(*net,b,1).ok);
            CHECK(closure.hint("wall-id",1).ok && closure.active().size()==1);
            auto alt=r;
            alt.context.route=2;
            alt.request_id="detour";
            alt.measured_start={185.,510.,0.};
            alt.history=CommittedRoute{first.summary,1,first.summary.segments.front().id,35.};
            alt.committed_delivery=first.delivery;
            const auto bypass=closure.alternate(*net,alt,vehicle,2);
            if (!bypass.status.ok) std::cerr << bypass.status.reason << '\n';
            auto measured=r;
            measured.measured_start=alt.measured_start;
            const auto direct=plan(*net,measured,vehicle,closure.active(),2);
            if (bypass.status.ok) {
                std::cout.precision(12);
                std::cout << name << " measured bypass=" << bypass.summary.distance_m
                          << " direct=" << direct.summary.distance_m << std::endl;
            }
            CHECK(direct.status.ok && bypass.status.ok && direct.summary.distance_m==bypass.summary.distance_m);
            CHECK(std::abs(bypass.summary.distance_m-105.)<.001);
            // Q26.3, slot 3715. A is blocked at x=[204,206], B is unavailable.
            // C exists upstream, but the same vehicle stopped past the split at x=192
            // cannot teleport to the other arm or turn back on the directed road.
            auto actual=alt;
            actual.forbidden={"pilot_b3"};
            const auto via_c=closure.alternate(*net,actual,vehicle,2);
            CHECK(via_c.status.ok && std::abs(via_c.summary.distance_m-145.)<.001);
            CHECK(!lookup(*via_c.delivery,"pilot_c3",1).empty());
            // The ordinary node snap radius must not move a committed start
            // back across the fork, even by one centimetre. Likewise the
            // approach segment must not disappear before reaching the split.
            for (const double x : {191.95,192.,192.01,192.05,192.11}) {
                auto near_fork=actual;
                near_fork.measured_start={x,510.,0.};
                near_fork.history->progress_s=x-150.;
                const auto route=closure.alternate(*net,near_fork,vehicle,2);
                if (x<=192.) {
                    CHECK(route.status.ok && route.delivery);
                    CHECK(std::abs(route.summary.distance_m-(138.+192.-x))<.001);
                    CHECK(!lookup(*route.delivery,"pilot_c3",1).empty());
                } else {
                    CHECK(!route.status.ok && !route.delivery && route.status.reason=="unreachable:goal");
                }
            }
            actual.measured_start={201.153,510.,0.};
            actual.history->progress_s=51.153;
            const auto after=closure.alternate(*net,actual,vehicle,2);
            CHECK(!after.status.ok && !after.delivery && after.status.reason=="unreachable:goal");
            actual.forbidden.clear();
            const auto both_open=closure.alternate(*net,actual,vehicle,2);
            CHECK(!both_open.status.ok && both_open.status.reason=="unreachable:goal");
            alt.measured_start={204.,510.,0.};
            CHECK(!closure.alternate(*net,alt,vehicle,2).status.ok);
            alt.measured_start={185.,510.,0.};
            alt.forbidden={"pilot_b3","pilot_c3"};
            CHECK(!closure.alternate(*net,alt,vehicle,2).status.ok);
            CHECK(!closure.clear("wall-id","",2).ok && closure.clear("wall-id","operator",2).ok);
            CHECK(closure.active().empty() && closure.shutdown(3).ok && closure.log().size()==4);
            CHECK(!closure.confirm(*net,b,4).ok);
        }
        BlockageBook book;
        for (const std::string blocked : {"pilot_a","pilot_b3","pilot_c3"}) {
            const auto result=plan(*net,r,vehicle,book.active(),0);
            if (!result.status.ok) std::cerr << name << " " << blocked << " " << result.status.reason << '\n';
            CHECK(result.status.ok);
            CHECK(verify_delivery(*result.delivery,result.summary).ok);
            CHECK(std::abs(result.summary.distance_m-100.-40.*book.active().size())<.001);
            CHECK(!lookup(*result.delivery,blocked,1).empty());
            std::cout << name << " blocked=" << book.active().size() << " distance=" << result.summary.distance_m
                      << " edges=" << result.delivery->spans.size() << " digest=" << result.summary.digest << '\n';
            CHECK(book.confirm(*net,{blocked,blocked,"closed",net->graph.map,0.,1.,0,"NAV"},0).ok);
        }
        CHECK(!plan(*net,r,vehicle,book.active(),0).status.ok);
        // Replan from the measured stopping station. Route B remains reachable before
        // the fork, but a forward-only vehicle already inside the blocked branch cannot
        // use a fictitious connection back to that fork.
        r.measured_start.x=185.;
        CHECK(book.clear("pilot_b3","operator",1).ok);
        const auto upstream=plan(*net,r,vehicle,book.active(),1);
        CHECK(upstream.status.ok && std::abs(upstream.summary.distance_m-105.)<.001);
        r.start.clear();
        r.measured_start.x=204.;
        CHECK(!plan(*net,r,vehicle,book.active(),1).status.ok);
    }
}
} // namespace
namespace {
RoadNetwork chain() {
    RoadNetwork n;
    n.graph.map=n.graph.scene=1;
    n.graph.nodes={{"A",{0,0,0}},{"B",{10,0,0}},{"C",{20,0,0}},{"D",{30,0,0}},{"F",{40,0,0}}};
    for (std::size_t i=1;i<n.graph.nodes.size();++i) {
        const auto& a=n.graph.nodes[i-1];
        const auto& b=n.graph.nodes[i];
        n.graph.edges.push_back({a.id+b.id,a.id,b.id,{a.pose,b.pose},2.,2.,1.5});
    }
    return n;
}
RoadTraits& traits(RoadNetwork& net, const std::string& edge) {
    auto& t=net.traits[edge];
    t.source_id=edge;
    t.base_width=4.;
    return t;
}
RouteTarget goal(const RoadNetwork& net,const std::string& node,const std::string& id) {
    auto t=query(net,"A",node).targets[0];
    t.id=id; t.action=TargetAction::Pass;
    return t;
}
void expect_failure(const RoutingResult& result,const std::string& fragment) {
    if (result.status.ok || result.status.reason.find(fragment)==std::string::npos)
        std::cerr << "expected " << fragment << ", instead " << result.status.reason << '\n';
    CHECK(!result.status.ok && !result.delivery && result.status.reason.find(fragment)!=std::string::npos);
}
const RouteDelivery& verified(const RoutingResult& r) {
    if (!r.status.ok) std::cerr << "route rejected: " << r.status.reason << '\n';
    CHECK(r.status.ok && r.delivery && verify_delivery(*r.delivery,r.summary).ok);
    return *r.delivery;
}
void boundaries() {
    auto net=chain();
    auto r=query(net,"A","C");
    for (double x : {.099999,.1,.100001}) {
        r.measured_start.x=x;
        const auto result=plan(net,r,vehicle,{},0);
        const auto& d=verified(result);
        CHECK(std::abs(d.points[0][0].pose.x-(x<=.1?0.:x))<1e-7);
        CHECK(std::abs(result.summary.distance_m-(x<=.1?20.:20.-x))<1e-7);
    }
    r.measured_start={0.,0.,1.};
    CHECK(plan(net,r,vehicle,{},0).status.ok);
    r.measured_start.yaw=1.000001;
    expect_failure(plan(net,r,vehicle,{},0),"unreachable");
    r.chassis=10;
    CHECK(plan(net,r,vehicle,{},0).status.ok);
    r.measured_start={-10.,0.,0.};
    expect_failure(plan(net,r,vehicle,{},0),"outside_map");
    r=query(net,"A","C");
    r.targets[0].pose.y=4.;
    expect_failure(plan(net,r,vehicle,{},0),"outside_map");
    r=query(net,"A","A");
    r.targets[0].pose.yaw=3.141592653589793;
    r.targets[0].require_yaw=true;
    const auto at=plan(net,r,vehicle,{},0);
    expect_failure(at,"no_topology");
    CHECK(std::abs(at.residual_rad)>3. && at.residual_m==0.);
    r.targets[0].pose={0,0,0};
    r.targets[0].position_tolerance=.02;
    r.measured_start.x=.095;
    const auto near=plan(net,r,vehicle,{},0);
    expect_failure(near,"no_topology");
    CHECK(near.residual_m>.09);
    r=query(net,"A","C");
    r.context.scene++;
    expect_failure(plan(net,r,vehicle,{},0),"map_or_scene");
    r=query(net,"A","C"); r.search_budget=1;
    expect_failure(plan(net,r,vehicle,{},0),"budget");
    r.search_budget=1000; r.cancelled=[] {return true;};
    expect_failure(plan(net,r,vehicle,{},0),"cancelled");
    r.cancelled={};
    expect_failure(plan(net,r,vehicle,{},r.expires_ns),"expired");
    net.graph.edges[1].center.front().x+=.001;
    expect_failure(plan(net,r,vehicle,{},0),"disconnected");
}
void turns() {
    for (double angle : {.299,.301,1.569999,1.57,1.570001}) {
        auto net=chain();
        net.graph.edges.resize(2);
        auto& end=net.graph.nodes[2].pose;
        end={10.+10.*std::cos(angle),10.*std::sin(angle),angle};
        net.graph.edges[1].center.back()=end;
        auto r=query(net,"A","C");
        r.targets.insert(r.targets.begin(),goal(net,"B","through"));
        const auto result=plan(net,r,vehicle,{},0);
        if (angle>1.57) expect_failure(result,"unreachable");
        else CHECK(verified(result).points.size()==(angle>.3?2u:1u));
    }
    // Same node approached from a different edge, only one has a valid outgoing turn.
    auto net=chain();
    net.graph.edges.resize(2);
    net.graph.nodes.push_back({"D2",{10.,-10.,0.}});
    auto& road=net.graph.edges[1];
    road.to="D2"; road.center.back()=net.graph.nodes.back().pose;
    auto curved=net.graph.edges[0];
    curved.id="arc"; curved.center={{0.,0.,0.},{5.,1.,0.},{10.,0.,0.}};
    net.graph.edges.push_back(curved);
    auto r=query(net,"A","D2");
    auto selected=plan(net,r,vehicle,{},0);
    CHECK(verified(selected).spans[0].source=="arc");
    r.method=SearchMethod::AStar;
    CHECK(verified(plan(net,r,vehicle,{},0)).spans[0].source=="arc");
}
void reverse_and_segments() {
    auto net=chain();
    auto r=query(net,"A","C");
    net.graph.edges[0].speed_limit=.2;
    net.graph.edges[1].speed_limit=1.;
    for (const std::string edge : {"AB","BC"}) traits(net,edge).reverse=true;
    r.measured_start.yaw=3.141592653589793;
    expect_failure(plan(net,r,vehicle,{},0),"unreachable");
    r.can_reverse=true;
    r.reverse_cap=.5;
    const auto result=plan(net,r,vehicle,{},0);
    const auto& d=verified(result);
    CHECK(d.points.size()==1 && d.points[0].front().reverse && d.points[0].front().speed_limit==.2);
    CHECK(d.points[0].back().speed_limit==.5 && d.points[0].back().limit_source=="reverse_cap");
    r.reverse_cap=-1.;
    expect_failure(plan(net,r,vehicle,{},0),"reverse_cap");
    net=chain();
    r=query(net,"A","C");
    net.graph.edges[1].speed_limit=.75;
    traits(net,"BC").control=3;
    expect_failure(plan(net,r,vehicle,{},0),"unreachable");
    r.controls.insert(3);
    auto next=plan(net,r,vehicle,{},0);
    const auto& segments=verified(next);
    CHECK(segments.points.size()==2 && segments.summary.segments[1].control==3);
    CHECK(segments.segments[1].samples[0].speed_limit==.75 && segments.segments[1].samples[0].s==0.);
    CHECK(segments.segments[1].header.context.segment==2 && segments.segments[1].goal.x==20.);
    // A reverse return over the same road is a new visit, and forces a split.
    net=chain();
    net.graph.edges.resize(1);
    net.graph.edges.push_back({"BA","B","A",{{10.,0.,0.},{0.,0.,0.}},2.,2.,1.});
    auto& back=traits(net,"BA");
    back.source_id="AB";back.against=true;back.reverse=true;
    RoadRule stop;
    stop.id="stop";stop.edge="AB";stop.fraction=.5;
    net.rules={stop};
    stop.id="wait";stop.type=RoadEventType::Wait;stop.wait_ns=3000000000LL;
    net.rules.push_back(stop);
    stop.id="end";stop.fraction=1.;net.rules.push_back(stop);
    r=query(net,"A","A");
    r.can_reverse=true;
    r.targets.insert(r.targets.begin(),goal(net,"B","via"));
    auto loop=plan(net,r,vehicle,{},0);
    const auto& path=verified(loop);
    CHECK(path.points.size()==2 && path.spans.size()==2 && path.events.size()==6);
    CHECK(path.summary.segments[1].reverse && lookup(path,"AB",2)[0].traversal=="BA");
    CHECK(lookup(path,2,0)[0].occurrence==2 && path.events.back().visit==2);
    std::reverse(net.rules.begin(),net.rules.end());
    CHECK(plan(net,r,vehicle,{},0).summary.digest==loop.summary.digest);
}
void targets_and_sorting() {
    auto net=chain();
    auto r=query(net,"A","F");
    auto b=goal(net,"B","B-opt");
    b.mandatory=false;
    b.node="outside";
    auto c=goal(net,"C","C-load");
    c.action=TargetAction::Operation;
    auto d=goal(net,"D","D-release"); d.prerequisites={"C-load"};
    const auto f=r.targets.back();
    r.targets={b,c,d,f};
    const auto result=plan(net,r,vehicle,{},0);
    const auto& data=verified(result);
    CHECK(data.targets.size()==3 && data.targets[0].id=="C-load" && data.targets[0].pose.x==20.);
    CHECK(data.skipped.size()==1 && data.skipped[0].target.id=="B-opt");
    CHECK(data.visits.size()==3 && data.visits[0].segment==1 && data.visits[1].segment==2);
    r.targets.front().mandatory=true;
    expect_failure(plan(net,r,vehicle,{},0),"B-opt");
    r.targets.front().mandatory=false;
    r.targets[1].prerequisites={"B-opt"};
    expect_failure(plan(net,r,vehicle,{},0),"prerequisite");
    b.node="B";
    b.reorderable=c.reorderable=d.reorderable=true;
    r.targets={d,b,c,f};
    expect_failure(plan(net,r,vehicle,{},0),"prerequisite");
    r.optimize_order=true;
    const auto sorted=plan(net,r,vehicle,{},0);
    const auto& chosen=verified(sorted);
    CHECK(chosen.targets.size()==4 && chosen.targets[0].id=="B-opt" && chosen.targets[1].id=="C-load");
    CHECK(chosen.targets[2].id=="D-release" && chosen.targets[3].id=="goal");
    CHECK(sorted.summary.digest==plan(net,r,vehicle,{},0).summary.digest);
    r.targets.front().id="goal";
    expect_failure(plan(net,r,vehicle,{},0),"duplicate");
    r.targets.front().id="";
    expect_failure(plan(net,r,vehicle,{},0),"missing_target");
    r.targets.clear();
    expect_failure(plan(net,r,vehicle,{},0),"targets");
    for (double offset : {.499999,.5,.500001}) {
        r=query(net,"A","C");
        auto t=goal(net,"B","mandatory_stop");
        t.action=TargetAction::Stop;
        auto u=t;u.id="nearby";u.node.clear();u.pose.x+=offset;
        r.targets={t,u,r.targets[0]};
        const auto ordered=plan(net,r,vehicle,{},0);
        const auto& route=verified(ordered);
        CHECK(route.segments.size()==3 && route.targets.size()==3);
        CHECK(std::abs(route.summary.segments[1].goal.x-10.-offset)<1e-7);
        CHECK(route.segments[1].samples.size()<5 && route.summary.segments[1].target=="nearby");
    }
}
} // namespace

namespace {
void program_and_capabilities() {
    auto net=chain();
    auto r=query(net,"A","C");
    r.path={{{0.,0.,0.},{10.,0.,0.},{20.,0.,0.}},{1.,.5,0.},{0.,0.,0.},{"AB","BC"}};
    r.input=RouteInput::Structured;
    const auto result=plan(net,r,vehicle,{},0);
    const auto& out=verified(result);
    CHECK(out.points[0].size()==3 && out.points[0][1].speed_limit==.5);
    CHECK(out.segments[0].samples.back().speed_limit==0.);
    r.path.curvatures.pop_back();
    expect_failure(plan(net,r,vehicle,{},0),"array_mismatch");
    r.path.curvatures.push_back(0.);
    r.path.speeds[1]=2.;
    expect_failure(plan(net,r,vehicle,{},0),"exceeds_speed");
    r.path.speeds[1]=.5;
    r.path.curvatures[1]=std::numeric_limits<double>::quiet_NaN();
    expect_failure(plan(net,r,vehicle,{},0),"invalid_point");
    r.path.curvatures[1]=0.;
    r.path.traversals[1]="invalid";
    expect_failure(plan(net,r,vehicle,{},0),"unknown_road");
    r.path.traversals[1]="BC";
    r.forbidden.insert("BC");
    expect_failure(plan(net,r,vehicle,{},0),"access_denied");
    r.forbidden.clear();
    r.requires_vehicle_filter=true;
    expect_failure(plan(net,r,vehicle,{},0),"vehicle_check");
    r.vehicle_filter=[](const Edge&,const RoadTraits&){return Check{false,"trailer_denied"};};
    expect_failure(plan(net,r,vehicle,{},0),"trailer_denied");
    r.vehicle_filter={};r.requires_vehicle_filter=false;
    RoadBlockage blocked{"x","BC","restricted",1,.55,.56,0,"log"};
    expect_failure(plan(net,r,vehicle,{blocked},0),"confirmed_closure");
    r.input=RouteInput::FreePath;
    expect_failure(plan(net,r,vehicle,{},0),"provider_missing");
    r.free_path=[](auto&){return Check{true,"ok"};};
    expect_failure(plan(net,r,vehicle,{},0),"free_path_empty");
    r.free_path=[](auto&){return Check{false,"service_timeout"};};
    expect_failure(plan(net,r,vehicle,{},0),"service_timeout");
    r.free_path=[&](auto& data){data=r.path;return Check{true,"provider_ready"};};
    traits(net,"BC").planner=1;
    CHECK(plan(net,r,vehicle,{},0).status.ok);
    expect_failure(plan(net,r,vehicle,{blocked},0),"confirmed_closure");
    traits(net,"BC").planner=3;
    expect_failure(plan(net,r,vehicle,{},0),"pathfile_not_supported");
    r=query(net,"A","C");
    expect_failure(plan(net,r,vehicle,{},0),"unreachable");
    // No random parking or legacy target/adjacent-edge insertion/zone connector.
    auto& t=traits(net,"BC");t.planner=0;
    t.properties={{"name","park"},{"d_plan","d_out"},{"d_plan_re","d_back"},{"checkpoint","D"},
                  {"adjacent","BC/CD"},{"pathfile","must-not-be-read"}};
    const auto ordinary=plan(net,r,vehicle,{},0);
    CHECK(verified(ordinary).targets.size()==1 && ordinary.delivery->spans.size()==2 &&
          ordinary.delivery->events.empty() && ordinary.summary.distance_m==20.);
    r.targets.clear();
    expect_failure(plan(net,r,vehicle,{},0),"missing");
}
void history_and_candidates() {
    auto net=chain();
    auto r=query(net,"A","C");
    const auto initial=plan(net,r,vehicle,{},0);
    const auto& d=verified(initial);
    CandidateStore store(2);
    CHECK(!store.fetch(initial.summary,0) && store.put(initial,0).ok && store.put(initial,1).ok);
    const auto ld=store.fetch(initial.summary,0),lp=store.fetch(initial.summary,1);
    CHECK(ld && lp && ld==lp && ld->summary.context==r.context);
    auto changed=initial.summary;
    ++changed.context.scene;
    CHECK(!store.fetch(changed,1) && !verify_delivery(d,changed).ok);
    changed=initial.summary;changed.segments[0].goal.x+=.1;
    CHECK(!store.fetch(changed,1));
    auto copy=d;copy.segments[0].samples.front().speed_limit+=.1;
    CHECK(!verify_delivery(copy,initial.summary).ok);
    copy=d;copy.points[0][0].curvature+=.1;
    CHECK(!verify_delivery(copy,initial.summary).ok);
    copy=d;copy.targets.front().action=TargetAction::Wait;
    CHECK(!verify_delivery(copy,initial.summary).ok);
    CHECK(!store.fetch(initial.summary,r.expires_ns));
    CHECK(!store.put(initial,r.expires_ns).ok);
    r.request_id="second";
    const auto conflicting=plan(net,r,vehicle,{},0);
    CHECK(conflicting.status.ok && !store.put(conflicting,10).ok);
    ++r.context.route;
    r.input=RouteInput::Replan;
    expect_failure(plan(net,r,vehicle,{},0),"history_required");
    r.history=CommittedRoute{initial.summary,1,1,2.};
    const auto replacement=plan(net,r,vehicle,{},0);
    CHECK(verified(replacement).summary.digest!=initial.summary.digest);
    CHECK(store.put(replacement,1).ok && store.fetch(initial.summary,2)==ld);
    ++r.history->summary.context.stage;
    expect_failure(plan(net,r,vehicle,{},0),"context_mismatch");
    r.history->summary=initial.summary;
    r.observation=BlockageObservation{1,0,0,60000000,true,{"AB"}};
    expect_failure(plan(net,r,vehicle,{},0),"unreachable");
    expect_failure(plan(net,r,vehicle,{},60000000),"unaligned");
    r.observation->transform_ns=1;
    expect_failure(plan(net,r,vehicle,{},0),"unaligned");
    r.observation.reset();
    r.input=RouteInput::Rejoin;
    expect_failure(plan(net,r,vehicle,{},0),"unverified");
    r.committed_delivery=initial.delivery;
    expect_failure(plan(net,r,vehicle,{},0),"pose_mismatch");
    r.measured_start.x=2.;
    CHECK(verified(plan(net,r,vehicle,{},0)).summary.distance_m==18.);
    r.targets[0].id="changed";
    expect_failure(plan(net,r,vehicle,{},0),"targets_mismatch");
    r.targets[0].id="goal";
    RoadBlockage x{"block","AB","closed",1,.9,1.,0,"observed"};
    expect_failure(plan(net,r,vehicle,{x},0),"unreachable");
    x.map=2;
    expect_failure(plan(net,r,vehicle,{x},0),"mapping_required");
    CHECK(store.fetch(initial.summary,10)==ld); // failure retains progress history, not movement permission
    store.expire(r.expires_ns);
    CHECK(!store.fetch(initial.summary,0));
}
void scoring() {
    const RouteCost a{1,5,4},b{4,1,3},c{5,4,1};
    CHECK(score(RoutePolicy::Distance,a).total<score(RoutePolicy::Distance,b).total);
    CHECK(score(RoutePolicy::Time,b).total<score(RoutePolicy::Time,c).total);
    CHECK(score(RoutePolicy::Passage,c).total<score(RoutePolicy::Passage,b).total);
    CHECK(score(RoutePolicy::Combined,a).total==10. && score(RoutePolicy::Combined,b).total==8. &&
          score(RoutePolicy::Combined,c).total==10.);
    const RouteCost custom{4,1,1};
    CHECK(score(RoutePolicy::Custom,a,custom).total==13. && score(RoutePolicy::Custom,b,custom).total==20. &&
          score(RoutePolicy::Custom,c,custom).total==25.);
    CHECK(!score(RoutePolicy::Custom,a,{}).status.ok);
    CHECK(!score(RoutePolicy::Custom,a,{1.,-1.,1.}).status.ok);
    CHECK(!score(RoutePolicy::Time,{1.,std::numeric_limits<double>::quiet_NaN(),0.}).status.ok);
    auto net=chain();
    Edge alternative=net.graph.edges.front();
    alternative.id="AB2";
    alternative.speed_limit=2.;
    alternative.left=alternative.right=3.;
    net.graph.edges.push_back(alternative);
    auto r=query(net,"A","C");
    r.policy=RoutePolicy::Time;
    CHECK(verified(plan(net,r,vehicle,{},0)).spans[0].source=="AB2");
    r.policy=RoutePolicy::Passage;
    CHECK(verified(plan(net,r,vehicle,{},0)).spans[0].source=="AB2");
    r.policy=RoutePolicy::Custom;
    r.custom_weights.road=1.;
    traits(net,"AB2").weight=10.;
    CHECK(verified(plan(net,r,vehicle,{},0)).spans[0].source=="AB");
    r.vehicle_filter=[](const Edge& e,const RoadTraits&){
        return Check{e.id!="AB","trailer_radius"};
    };
    CHECK(verified(plan(net,r,vehicle,{},0)).spans[0].source=="AB2");
    net.graph.edges.back().closed=true;
    const auto unreachable=plan(net,r,vehicle,{},0);
    expect_failure(unreachable,"unreachable");
    CHECK(unreachable.excluded.size()==2);
    CHECK(validate_network(net).ok);
}
void legacy_areas() {
    auto net=chain();
    Area area;
    area.id="zone";area.kind="check";area.edges={"AB"};area.unresolved=true;
    area.ring={{1,-1,0},{2,-1,0},{2,1,0},{1,1,0},{1,-1,0}};
    net.areas.push_back(area);
    auto r=query(net,"A","B");
    expect_failure(plan(net,r,vehicle,{},0),"unreachable");
    net.areas.front().kind="nocheck";
    expect_failure(plan(net,r,vehicle,{},0),"unreachable");
    net.verified_legacy[area.id]=RoadEventType::ObstacleCheck;
    net.areas.front().unresolved=false;
    auto allowed=plan(net,r,vehicle,{},0);
    CHECK(verified(allowed).events.empty()); // LD receives the verified area itself, no old check event
    net.areas.front().kind="forbidden";
    net.verified_legacy.clear();
    expect_failure(plan(net,r,vehicle,{},0),"unreachable");
}
} // namespace

int main(int argc,char** argv) {
    if (argc==2) { pilot(argv[1]); return 0; }
    program_and_capabilities(); history_and_candidates(); scoring(); legacy_areas();
    boundaries(); turns(); reverse_and_segments(); targets_and_sorting();
    CHECK(score(RoutePolicy::Distance,{1,5,4,0,0}).total==1.);
    return 0;
}
