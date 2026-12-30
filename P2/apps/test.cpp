#include <p2/pipeline.hpp>
#include "check.hpp"
#include <limits>

namespace {
using namespace p2;
const Context context{"T100","trial",1,1,2,3,4,5,6,7};
const Vehicle vehicle{1.77,.82,.72,.72,1.2,.56,3,3};
const Pose a{0,0,0}, b{45,0,0};
const MapSnapshot map{2,3,{{"A",a},{"B",b}},
                      {{"road","A","B",{a,b},4.5,1.5,1.5,true,false,false}}};
Header key(const std::string& actor, Millis stamp, Revision seq, Millis ttl=100) {
    return {context,actor,context.task,seq,stamp,stamp+ttl};
}
const RouteRequest request{key("nav",0,1,20000),"A","B",a,b};

Snapshot sample(Millis t) {
    const auto seq=static_cast<Revision>(t/50+1);
    Snapshot in{t,{key("vehicle",t,seq),a,0.,true},{key("perception",t,seq),{},true},{},{}};
    if (t) in.receipt=Receipt{key("c1",t-50,seq-1),1,true,false,false};
    return in;
}

void prepare(Pipeline& p) {
    CHECK(p.prepare(map,request,vehicle,0).ok);
    CHECK(p.route() && p.route()->header.context==context);
    auto d=p.step(sample(0));
    CHECK(d.permission.move && d.validation.ok && d.trajectory && d.trajectory->grant==1);
    CHECK(d.constraints && d.trajectory->points.size()>2 && d.trajectory->header.stamp_ms==0);
    CHECK(d.mission.active && d.mission.pending==0 && d.mission.completed==0 && !d.settled);
}

template<typename Setter>
void refuses(Setter alter) {
    Pipeline p;
    prepare(p);
    auto in=sample(50);
    alter(in);
    const auto d=p.step(in);
    CHECK(!d.permission.move && !d.trajectory && d.permission.phase==Phase::Fault);
    CHECK(!d.permission.reason.empty() && d.permission.grant>1);
    const auto again=p.step(sample(100));
    CHECK(!again.permission.move && !again.trajectory && again.permission.reason==d.permission.reason);
}

void isolation() {
    Pipeline first,second;
    prepare(first);
    prepare(second);
    CHECK(!first.prepare(map,request,vehicle,50).ok);
    auto stop=sample(50);
    stop.events.push_back({key("operator",50,1),Command::Cancel,"end"});
    auto one=first.step(stop);
    auto two=second.step(sample(50));
    CHECK(one.permission.phase==Phase::Cancelling && !one.trajectory && one.event_results[0].ok);
    CHECK(two.permission.move && two.trajectory && two.permission.grant==1);
    auto confirm=sample(100);
    confirm.receipt->stopped=true;
    confirm.receipt->grant=one.permission.grant;
    auto cancelled=first.step(confirm);
    CHECK(cancelled.permission.phase==Phase::Cancelled && cancelled.settled);
    CHECK(!cancelled.mission.active && cancelled.mission.completed==1);
    auto repeated=first.step(sample(150));
    CHECK(!repeated.trajectory && repeated.mission.completed==1);
    auto follow=second.step(sample(100));
    CHECK(follow.trajectory && follow.trajectory->header.context==context);
}

void bindings() {
    auto invalid=map;
    invalid.edges.front().closed=true;
    Pipeline no_route;
    CHECK(!no_route.prepare(invalid,request,vehicle,0).ok);
    auto rejected=no_route.step(sample(0));
    CHECK(!rejected.trajectory && rejected.permission.phase==Phase::Rejected && rejected.settled);
    CHECK(!rejected.mission.active && rejected.mission.completed==1);
    Pipeline no_handler;
    auto d=no_handler.step(sample(0));
    CHECK(!d.trajectory && !d.permission.move && !d.settled);
    Pipeline late;
    CHECK(late.prepare(map,request,vehicle,0).ok);
    auto early=sample(0);
    early.events.push_back({key("operator",0,1),Command::Resume,"end"});
    CHECK(late.step(early).permission.phase==Phase::Fault);
    Pipeline wrong;
    auto req=request;
    req.header.context.map++;
    CHECK(!wrong.prepare(map,req,vehicle,0).ok && !wrong.permission().move);
}
}

int main() {
    isolation();
    bindings();
    refuses([](auto& in){ in.ego.header.context.ego="other"; });
    refuses([](auto& in){ in.ego.header.context.epoch++; });
    refuses([](auto& in){ in.ego.header.context.stage++; });
    refuses([](auto& in){ in.ego.header.context.composition++; });
    refuses([](auto& in){ in.ego.header.sequence=1; });
    refuses([](auto& in){ in.ego.header.stamp_ms=0; });
    refuses([](auto& in){ in.ego.measured=false; });
    refuses([](auto& in){ in.ego.speed=std::numeric_limits<double>::quiet_NaN(); });
    refuses([](auto& in){ in.now_ms=0; });
    refuses([](auto& in){ in.observations.header.context.route++; });
    refuses([](auto& in){ in.observations.header=key("perception",0,1); });
    refuses([](auto& in){ in.observations.header.expires_ms=50; });
    refuses([](auto& in){ in.observations.complete=false; });
    refuses([](auto& in){ in.receipt.reset(); });
    refuses([](auto& in){ in.receipt->grant++; });
    refuses([](auto& in){ in.receipt->header.context.task="previous"; });
    refuses([](auto& in){ in.receipt->accepted=false; });
    refuses([](auto& in){ in.receipt->at_goal=in.receipt->stopped=true; });
}
