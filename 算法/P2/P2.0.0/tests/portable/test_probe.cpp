// This external consumer sees only the installed include directory and exported targets.
// The synthetic receipt tests identity isolation. It is never real controller evidence.
#include <p2/pipeline.hpp>
#include <p2/execution.hpp>
#include <p2/operation.hpp>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <limits>
#include <locale>
#include <stdexcept>
#include <string>

namespace {
using namespace p2;

void require(bool ok, const std::string& what) {
    if (!ok) throw std::runtime_error(what);
}
void value(const std::string& key, double v) {
    require(std::isfinite(v), key);
    std::cout << "number\t" << key << '\t' << v << '\n';
}
void discrete(const std::string& key, const std::string& v) {
    std::cout << "exact\t" << key << '\t' << v << '\n';
}

const Vehicle vehicle{1.767999939322527, 0.8194394243254929, 0.7184267307520659,
                      0.7085545819025463, 1.1989967077011539, 0.4363323129985824, 3., 3.};
const Pose start{140.,330.,0.}, goal{220.,330.,0.};
const MapSnapshot map{3,4,{{"A",start},{"B",goal}},
                      {{"AB","A","B",{start,goal},4.5,1.5,1.5,true,false,false}}};

Header header(const Context& c, const std::string& from, Millis now) {
    return {c,from,c.task,static_cast<Revision>(1+now/50),now,now+100};
}
Snapshot sample(const Context& c, Millis now) {
    return {now,{header(c,"vehicle",now),start,0.,true},
            {header(c,"perception",now),{},true},{},std::nullopt};
}
void prepare(Pipeline& p, const Context& c) {
    const RouteRequest req{{c,"nav",c.task,1,0,300000},"A","B",start,goal};
    const auto check = p.prepare(map,req,vehicle,0);
    require(check.ok, check.reason);
    require(p.route() && p.route()->edges == std::vector<std::string>{"AB"}, "route");
    discrete(c.task+"/edge",p.route()->edges.front());
    value(c.task+"/length",p.route()->samples.back().s);
}

void check_plan(const Decision& d, const Context& c, Behavior behavior) {
    require(d.permission.move && d.permission.context == c && d.trajectory && d.validation.ok,
            d.permission.reason);
    const auto& t=*d.trajectory;
    require(t.header.context == c && t.grant == d.permission.grant &&
            t.behavior == behavior && !t.points.empty(), "bad trajectory");
    require(t.header.source=="lp" && t.header.instance==c.task && t.header.sequence==1 &&
            t.header.stamp_ms==0 && t.header.expires_ms==100, "mixed trajectory snapshot");
    discrete(c.task+"/ego", t.header.context.ego);
    discrete(c.task+"/source", t.header.source);
    discrete(c.task+"/instance", t.header.instance);
    discrete(c.task+"/sequence", std::to_string(t.header.sequence));
    discrete(c.task+"/stamp_ms", std::to_string(t.header.stamp_ms));
    discrete(c.task+"/expires_ms", std::to_string(t.header.expires_ms));
    discrete(c.task+"/phase", name(d.permission.phase));
    discrete(c.task+"/grant", std::to_string(t.grant));
    discrete(c.task+"/behavior",name(t.behavior));
    discrete(c.task+"/reason",t.reason);
    discrete(c.task+"/size",std::to_string(t.points.size()));
    for (std::size_t i=0; i<t.points.size(); ++i) {
        const auto& p=t.points[i];
        const std::string key=c.task+"/"+std::to_string(i);
        value(key+"/x",p.pose.x);
        value(key+"/y",p.pose.y);
        value(key+"/yaw",p.pose.yaw);
        value(key+"/speed",p.speed);
    }
}

// Exercise the exported P2.0.0 product path in addition to the base vectors.
void product_check() {
    const Context c{"Ego_003","external",1,1,1,1,1,1,1,1};
    const Vehicle model{1.768,.82,.719,.709,1.199,.436,3.,1.6};
    const MapSnapshot road{1,1,{{"A",{}},{"B",{80,0,0}}},
        {{"static","A","B",{{},{80,0,0}},4.5,1.5,1.5,true,false,false}}};
    RouteRequest req{header(c,"nav",0),"A","B",{},{80,0,0}};
    req.header.expires_ms=300000;
    product::Execution e;
    const auto ready=e.prepare(road,req,model,0);
    require(ready.ok && e.route(),ready.reason);
    auto input=[&](Millis t,Revision grant) {
        product::Cycle tick;
        tick.input=sample(c,t);
        tick.input.ego.pose={};
        if (t>0) tick.input.receipt=Receipt{header(c,"c1",t-50),grant,true,false,false};
        return tick;
    };
    auto initial=e.step(input(0,1));
    require(!initial.permission.move && !initial.trajectory,"premature move");
    auto plan=e.step(input(50,1));
    require(plan.validation.ok && plan.permission.move && plan.trajectory &&
            plan.permission.grant==2 && plan.rules && plan.motion && plan.motion->accepted &&
            plan.guard && plan.commit==1,"product path missing");
    const auto& pts=plan.trajectory->points;
    require(pts.size()>=3,"invalid product path");
    discrete("product/start",name(initial.permission.phase));
    discrete("product/phase",name(plan.permission.phase));
    discrete("product/grant",std::to_string(plan.permission.grant));
    discrete("product/commit",std::to_string(plan.commit));
    discrete("product/behavior",name(plan.trajectory->behavior));
    discrete("product/count",std::to_string(pts.size()));
    value("product/length",e.route()->samples.back().s);
    for (const auto i : {std::size_t{0}, pts.size()/2, pts.size()-1}) {
        const auto key="product/"+std::to_string(i);
        value(key+"/x",pts[i].pose.x);
        value(key+"/y",pts[i].pose.y);
        value(key+"/yaw",pts[i].pose.yaw);
        value(key+"/speed",pts[i].speed);
    }
    auto other=e;
    auto stale=other.step(input(100,1));
    require(stale.permission.phase==Phase::Fault && !stale.permission.move && !stale.trajectory,
            "previous grant accepted");
    discrete("product/old_control",stale.permission.reason);
    auto lost=input(100,2);
    lost.input.observations.complete=false;
    auto stop=e.step(lost);
    require(!stop.trajectory && stop.outage && !stop.permission.move &&
            stop.permission.grant==3,"missing perception accepted");
    discrete("product/lost",stop.permission.reason);
}

void run() {
    const Context a{"Ego_001","clear",1,2,3,4,5,6,7,8};
    const Context b{"Ego_002","bypass",1,2,3,4,5,6,7,8};
    Pipeline one, two;
    prepare(one,a);
    prepare(two,b);
    auto obstacle=sample(b,0);
    obstacle.observations.objects.push_back({"18",{180.,330.,0.},2.,2.,0.,0.,false});
    const auto detour=two.step(obstacle);
    const auto follow=one.step(sample(a,0));
    check_plan(follow,a,Behavior::Follow);
    check_plan(detour,b,Behavior::AvoidLeft);

    auto mixed=sample(a,50);
    mixed.receipt=Receipt{header(b,"c1",0),detour.permission.grant,true,false,false};
    const auto invalid=one.step(mixed);
    require(invalid.permission.phase==Phase::Fault && !invalid.permission.move &&
            !invalid.trajectory && invalid.permission.grant > follow.permission.grant,
            "cross-instance receipt did not revoke motion");
    require(invalid.permission.reason=="invalid_c1_receipt_stop_unconfirmed", "wrong fault attribution");
    discrete("foreign_receipt",invalid.permission.reason);
    require(invalid.settled && !invalid.mission.active && invalid.mission.completed==1,
            "fault not recorded exactly once");
    discrete("fault_recorded",std::to_string(invalid.settled));
    discrete("history_entries",std::to_string(invalid.mission.completed));

    // A matching identity cannot turn an impossible arrival into success either.
    Pipeline contradiction;
    auto third=a;
    third.task="arrival_guard";
    prepare(contradiction,third);
    const auto own = contradiction.step(sample(third,0));
    auto impossible=sample(third,50);
    impossible.receipt=Receipt{header(third,"c1",0),own.permission.grant,true,true,true};
    const auto rejected=contradiction.step(impossible);
    require(rejected.permission.phase==Phase::Fault && !rejected.permission.move &&
            !rejected.trajectory && rejected.permission.reason=="contradictory_arrival_receipt",
            "impossible arrival accepted");
    discrete("false_arrival",rejected.permission.reason);
    auto pause=sample(b,50);
    pause.receipt=Receipt{header(b,"c1",0),detour.permission.grant,true,false,false};
    pause.events.push_back({header(b,"operator",50),Command::Pause,"manual"});
    const auto halted=two.step(pause);
    require(halted.permission.phase==Phase::Stopping && !halted.permission.move &&
            halted.permission.grant>detour.permission.grant && !halted.trajectory, "unsafe pause");
    discrete("pause",halted.permission.reason);
    const auto operation=request_operation(header(a,"mission",50),a,"load",50);
    require(!operation.ok && !operation.reason.empty(), "missing equipment allowed");
    discrete("operation",operation.reason);
}
} // namespace

int main() {
    try {
        std::cout.imbue(std::locale::classic());
        std::cout << std::setprecision(std::numeric_limits<double>::max_digits10);
        run();
        product_check();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
