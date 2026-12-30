#include <p2/inspector.hpp>
#include "../ld/product_fixture.hpp"
#include "check.hpp"
#include <algorithm>
#include <cmath>
#include <limits>

using namespace product_fixture;
namespace {
void reject_mutation() {
    const auto w=make();
    const auto c=Rules{}.evaluate(w);
    const auto valid=Motion{}.plan(w,c);
    CHECK(valid.accepted && inspect(w,c,valid).ok);
    for (int i=0;i<17;++i) {
        auto candidate=valid;
        auto frame=w;
        auto constraints=c;
        auto& pt=candidate.timed[10];
        auto& raw=candidate.trajectory.points[10];
        switch (i) {
        case 0: ++frame.permission.grant; break;
        case 1: ++frame.permission.context.composition; break;
        case 2: pt.direction=-1; break;
        case 3: pt.pose.y=raw.pose.y=370.; break;
        case 4: pt.seconds=0.; break;
        case 5: pt.speed=raw.speed=2.; break;
        case 6: pt.acceleration=10.; break;
        case 7: pt.curvature=1.; break;
        case 8: pt.speed=std::numeric_limits<double>::quiet_NaN(); break;
        case 9: raw.speed=0.; break;
        case 10: ++candidate.trajectory.header.sequence; break;
        case 11: constraints.header.expires_ms=0; break;
        case 12: frame.observations.objects.push_back(fixture::Inputs{}.obstacle); break;
        case 13: frame.permission.move=false; break;
        case 14: candidate.trajectory.points.back().pose.x+=0.2; break;
        case 15: candidate.retained.push_back(fixture::Inputs{}.obstacle); break;
        case 16: candidate.trajectory.header.expires_ms+=1000; break;
        }
        CHECK(!inspect(frame,constraints,candidate).ok);
    }
    auto collision=w;
    collision.observations.objects={fixture::Inputs{}.obstacle};
    CHECK(!inspect(collision,Rules{}.evaluate(collision),valid).ok);
    auto directed=w;
    directed.direction=-1;
    directed.allow_reverse=true;
    CHECK(!Motion{}.plan(directed,Rules{}.evaluate(directed)).accepted);
}

void interior_changes() {
    auto w=make();
    auto c=Rules{}.evaluate(w);
    auto route=Motion{}.plan(w,c);
    CHECK(route.accepted && inspect(w,c,route).ok);
    // One short restriction inside an otherwise uniform straight route
    // must be detected even if neither the start nor goal is affected.
    w.route.samples[141].left=0.5;
    CHECK(!inspect(w,Rules{}.evaluate(w),route).ok);
    w=make();
    w.lane_left=0.6;
    CHECK(inspect(w,Rules{}.evaluate(w),route).ok);
    w.route.samples[141].borrow_left=false;
    CHECK(!inspect(w,Rules{}.evaluate(w),route).ok);
    w=make();
    w.route.samples[140].speed_limit=0.1;
    CHECK(!inspect(w,Rules{}.evaluate(w),route).ok);
    w=make();
    w.observations.objects={{"distant",{180.,335.,0.},0.5,0.1,0.,0.,false}};
    CHECK(inspect(w,Rules{}.evaluate(w),route).ok);
    w.observations.objects.front().width=10.;
    CHECK(!inspect(w,Rules{}.evaluate(w),route).ok);
}
void lone_guard() {
    auto w=make();
    auto side=[&](double clearance) {
        w.observations.objects={{"near",{140.,330.+w.vehicle.left+0.5+clearance,0.},
                                 1.,1.,0.,0.,false}};
    };
    side(0.70);
    CHECK(Protection{}.evaluate(w).zone==ProtectionZone::Green);
    side(0.3);
    auto yellow=Protection{}.evaluate(w);
    CHECK(yellow.valid && !yellow.stop && yellow.zone==ProtectionZone::Yellow);
    CHECK(yellow.cap>0. && yellow.cap<w.vehicle.max_speed);
    side(0.15);
    CHECK(Protection{}.evaluate(w).zone==ProtectionZone::Orange);
    side(0.08);
    Protection guard;
    auto report=guard.evaluate(w);
    CHECK(report.stop && report.emergency && report.zone==ProtectionZone::Red);
    tick(w);
    side(0.3);
    CHECK(guard.evaluate(w).emergency);
    tick(w,600);
    stopped(w);
    CHECK(guard.evaluate(w).emergency);
    tick(w,300);
    stopped(w);
    side(0.05);
    CHECK(guard.evaluate(w).emergency);
    tick(w);
    side(0.4);
    stopped(w);
    CHECK(guard.evaluate(w).emergency);
    tick(w,499); stopped(w);
    CHECK(guard.evaluate(w).emergency);
    tick(w,1); stopped(w);
    report=guard.evaluate(w);
    CHECK(!report.stop && report.zone==ProtectionZone::Yellow);
    tick(w); side(0.06); stopped(w);
    CHECK(guard.evaluate(w).stop);
    tick(w); stopped(w);
    w.observations.objects.clear();
    CHECK(guard.evaluate(w).stop);
    tick(w,800); stopped(w);
    CHECK(guard.evaluate(w).stop);
    w.confirmed_departures.insert("near");
    tick(w); stopped(w);
    CHECK(guard.evaluate(w).stop);
    tick(w,500); stopped(w);
    CHECK(!guard.evaluate(w).stop);

    ProtectionConfig custom;
    side(1.);
    custom.additional.push_back({w.permission.context.ego,TrackKind::Unknown,ProtectionZone::Orange,
        {{-1.,1.,0.},{2.,1.,0.},{2.,4.,0.},{-1.,4.,0.}},0.});
    CHECK(Protection{}.evaluate(w,custom).stop);
    custom.additional.front().polygon.pop_back();
    custom.additional.front().polygon.pop_back();
    CHECK(!Protection{}.evaluate(w,custom).valid);
    custom={}; custom.side[0]=0.;
    CHECK(!Protection{}.evaluate(w,custom).valid);

    w=make();
    w.ego.speed=1.2;
    w.observations.objects={{"front",{140.+w.vehicle.front+0.5+0.4,330.,0.},1.,1.,0.,0.,false}};
    Protection brake;
    CHECK(brake.evaluate(w).emergency);
    w.ego.speed=0.;
    tick(w); stopped(w);
    CHECK(brake.evaluate(w).emergency);
    tick(w,600); stopped(w);
    CHECK(brake.evaluate(w).emergency); // speed-induced shrink never grants exit
}

struct Replay : TimedAlgorithm {
    std::vector<TimedPoint> trace;
    std::string identity() const override {return "fixed.problem.reference";}
    Check solve(const MotionProblem&,std::vector<TimedPoint>& out) const override {
        out=trace; return {true,"returned"};
    }
};
struct Speed : SpeedAlgorithm {
    std::vector<TimedPoint> trace;
    std::string identity() const override {return "test.speed";}
    Check solve(const MotionProblem&,const std::vector<Pose>& geometry,
                std::vector<TimedPoint>& out) const override {
        if (geometry.size()!=trace.size()) return {false,"wrong_geometry"};
        out=trace; return {true,"returned"};
    }
};
SceneTime clock_tick() {
    static SceneTime count{};
    return ++count;
}
void routes_and_deadlines() {
    auto w=make();
    auto c=Rules{}.evaluate(w);
    auto run=Motion{}.plan(w,c);
    CHECK(run.accepted);
    Speed speed;
    speed.trace=run.timed;
    Replay joint;
    joint.trace=run.timed;
    MotionSelection policy;
    policy.speed=&speed;
    auto next=Motion{}.plan(w,c,policy);
    CHECK(next.accepted && next.path_algorithm==run.path_algorithm &&
          next.speed_algorithm==speed.identity());
    policy.route=SolverRoute::Timed; policy.timed=&joint;
    CHECK(!Motion{}.plan(w,c,policy).accepted);
    policy.speed=nullptr;
    next=Motion{}.plan(w,c,policy);
    CHECK(next.accepted && next.speed_algorithm.empty() && next.solver_algorithm==joint.identity());
    joint.trace[30].speed=5.;
    speed.trace[30].speed=5.;
    CHECK(!Motion{}.plan(w,c,policy).accepted);
    policy.route=SolverRoute::Separate; policy.timed=nullptr; policy.speed=&speed;
    CHECK(!Motion{}.plan(w,c,policy).accepted);
    policy.speed=nullptr; policy.route=SolverRoute::Recovery; policy.timed=&joint;
    CHECK(!Motion{}.plan(w,c,policy).accepted);
    joint.trace=run.timed;
    policy.recovery_authorized=true; policy.attempts_left=1; policy.recovery_radius_m=1.;
    stopped(w);
    CHECK(!Motion{}.plan(w,c,policy).accepted);
    policy.route=SolverRoute::Timed;
    policy.monotonic_ns=clock_tick;
    policy.deadline_ns=3;
    auto late=Motion{}.plan(w,c,policy);
    CHECK(!late.accepted && late.result==PlanStatus::Timeout && late.request_stop &&
          late.trajectory.points.empty());
}

void attachments() {
    auto w=make();
    VehicleProfile v;
    v.model="train"; v.revision=1; v.chassis=Chassis::Train; v.drive=Drive::Ackermann;
    v.parts={{"tractor",w.vehicle,{},0.,1.},{"trailer",w.vehicle,{1.,2.,0.75,0.5},0.,1.}};
    w.sections={{"trailer",{137.,330.,0.},w.vehicle,0.}};
    CHECK(!Motion{}.plan(w,Rules{}.evaluate(w)).accepted);
    w.profile=v;
    CHECK(!Rules{}.evaluate(w).valid);
    BodyState state{w.permission.context,0,100*scene_ms,
        {{"tractor",w.ego.pose,w.vehicle,0.},w.sections.front()},true,{true},{0.,0.}};
    w.body=state;
    auto x=Rules{}.evaluate(w);
    CHECK(x.valid);
    auto run=Motion{}.plan(w,x);
    CHECK(run.accepted && inspect(w,x,run).ok);
    w.observations.objects={{"intrusion",{137.,330.+w.vehicle.left+0.5+0.09,0.},
                              1.,1.,0.,0.,true}};
    const auto danger=Protection{}.evaluate(w);
    CHECK(danger.emergency && danger.events.back().section=="trailer");
    w.body->locked={false};
    CHECK(!Rules{}.evaluate(w).valid);
    w.body=state;
    w.body->observed[1].articulation_rad=0.3;
    CHECK(!Rules{}.evaluate(w).valid);
}
} // namespace
int main() {
    reject_mutation();
    interior_changes();
    lone_guard();
    routes_and_deadlines();
    attachments();
}
