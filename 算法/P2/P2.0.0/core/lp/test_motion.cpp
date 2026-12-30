#include <p2/inspector.hpp>
#include "path_detail.hpp"
#include "../ld/product_fixture.hpp"
#include "check.hpp"
#include <algorithm>
#include <cmath>
#include <iostream>

using namespace product_fixture;
namespace {
MotionResult step(World& world,Rules& rules,Motion& planner,const MotionSelection& s={}) {
    auto scene=rules.evaluate(world);
    auto result=planner.plan(world,scene,s);
    if (!result.accepted) {
        std::cerr<<"motion failure in "<<world.ego.header.sequence<<": "<<result.reason<<'\n';
        for (const auto& candidate:result.scores)
            std::cerr<<"  "<<candidate.id<<" rejected by "<<candidate.rejection<<'\n';
    }
    return result;
}
MotionResult once(World w,MotionConfig cfg={}) {
    Rules rules;
    Motion planner(cfg);
    return step(w,rules,planner);
}
// Same-lane and entering vehicles share the time-headway law. All tests
// use the actual LD, geometry/velocity solver, inspector and C1 projection.
World headway_example(double room,double speed,bool merge=false) {
    World w=make();
    w.ego.speed=.13;
    w.weather_required=true;
    w.weather={header(w,"environment"),"fixture",12.,20.,false};
    w.weather_bands={{10.,{},.25,.12,2.,true},{{},50.,.2,.16,2.5,false}};
    double x=w.ego.pose.x+w.vehicle.front+w.stop_gap_m+room+1.29;
    if (merge) x+=.25*w.vehicle.front;
    w.tracks={{"lead",TrackKind::Vehicle,HaltReason::Unknown,{},false}};
    w.observations.objects={{"lead",{x,merge?333.:330.,0.},2.58,1.43,speed,merge?-.003:0.,true}};
    return w;
}
void wet_headway() {
    auto advance=[](World& w,double v,double dx=0.,Millis dt=50) {
        tick(w,dt);
        w.weather->header=header(w,"environment");
        w.observations.objects.front().vx=v;
        w.observations.objects.front().pose.x+=dx;
    };
    for (bool merge:{false,true}) {
        Rules rules;
        Motion planner;
        auto w=headway_example(merge?.30:.40,merge?.19:.15,merge);
        const auto scene=rules.evaluate(w);
        CHECK(scene.valid && scene.headway_s==2.5 && scene.speed_limit==.2 && scene.margin_m==.16);
        const auto first=planner.plan(w,scene);
        CHECK(first.accepted && first.intent==Intent::Follow && first.target=="lead");
        CHECK(first.reason==(merge?"merge_approach:lead":"follow:lead"));
        CHECK(first.timed.front().speed<=.182 && first.timed.front().speed>0.);
        advance(w,merge?.15:.10);
        const auto second=step(w,rules,planner);
        CHECK(second.accepted && second.intent==Intent::Follow && second.target=="lead");
        CHECK(second.timed.front().speed<=first.timed.front().speed+1e-10);
        CHECK(second.timed.size()==second.trajectory.points.size() && second.timed.back().speed==0.);
        CHECK(second.headway.size()==1 && second.behavior_cap && first.headway.size()==1);
        const auto& cap=second.headway.front();
        CHECK(cap.merging==merge && cap.object=="lead" && cap.continuity_mps);
        CHECK(cap.original_mps>first.headway.front().original_mps && cap.limited_mps<=cap.original_mps);
        CHECK(cap.limited_mps<=cap.available_m/2.5 && cap.limited_mps<=*cap.continuity_mps);
        CHECK(std::abs(*second.behavior_cap-cap.limited_mps)<1.e-9);
        for (std::size_t i=0;i<second.timed.size();++i) {
            CHECK(second.timed[i].speed==second.trajectory.points[i].speed);
            CHECK(second.timed[i].speed<=first.timed.front().speed+1e-10);
        }
        advance(w,.12,.06);
        const auto open=step(w,rules,planner);
        CHECK(open.accepted && open.timed.front().speed>second.timed.front().speed);
        CHECK(open.timed.front().speed<=second.timed.front().speed+.06/2.5+1e-10);
    }
    // Independent first ticks must remain conservative even without a
    // preceding valid observation, including a target or permission change.
    for (const bool merge:{false,true}) {
        for (int reset:{0,1,2,3}) {
            auto w=headway_example(.30,.19,merge);
            Rules ld;
            Motion lp;
            const auto fast=step(w,ld,lp);
            CHECK(fast.accepted && fast.headway.size()==1);
            advance(w,.15);
            if (reset==1) ++w.permission.grant;
            if (reset==2) w.observations.objects[0].id=w.tracks[0].id="next";
            if (reset==3) advance(w,.15,0.,150);
            const auto slow=reset==0 ? once(w) : step(w,ld,lp);
            CHECK(slow.accepted && slow.headway.size()==1);
            CHECK(!slow.headway.front().continuity_mps);
            CHECK(slow.headway.front().original_mps>fast.headway.front().original_mps);
            CHECK(slow.timed.front().speed>0. && slow.timed.front().speed<=fast.timed.front().speed+1.e-10);
            CHECK(slow.timed.size()==fast.timed.size());
            for (std::size_t i=0;i<slow.timed.size();++i) {
                CHECK(slow.timed[i].speed==slow.trajectory.points[i].speed);
                CHECK(slow.timed[i].speed<=fast.timed[i].speed+1.e-10);
            }
        }
    }
    // The extra allowance for relative speed must not make an otherwise
    // reachable request fail the independent brake-join check. It must
    // never raise a stricter original request, either.
    auto braking=headway_example(.4,.1);
    braking.ego.speed=.75;
    const auto joined=once(braking);
    CHECK(joined.accepted && std::abs(joined.timed.front().speed-.15)<1.e-9);
    braking.observations.objects.front().vx=.8;
    const auto rejected=once(braking);
    CHECK(!rejected.accepted && rejected.reason=="no_feasible_candidate:speed_join");
    // Insufficient headway. A gain replacement alone can lift the old
    // request or even turn a mandatory zero into a moving trajectory.
    auto w=headway_example(.20,.80);
    w.ego.speed=0.;
    Rules rules;
    Motion planner;
    const auto held=step(w,rules,planner);
    CHECK(held.accepted && held.state==MotionState::Holding && held.timed.front().speed==0.);
    advance(w,.1);
    CHECK(step(w,rules,planner).state==MotionState::Holding);
    advance(w,.1,.05);
    const auto recovering=step(w,rules,planner);
    CHECK(recovering.accepted && recovering.timed.front().speed>0. &&
          recovering.timed.front().speed<=.05/2.5+1e-10);
    for (int change:{0,1,2,3,4,5}) {
        auto input=headway_example(.50,.8);
        Rules ld;
        Motion lp;
        auto begin=step(input,ld,lp);
        CHECK(begin.accepted && std::abs(begin.timed.front().speed-.125)<1e-9);
        if (change==3) {
            auto empty=input;
            advance(empty,.8);
            empty.observations.objects.clear(); empty.tracks.clear();
            CHECK(step(empty,ld,lp).accepted);
            advance(input,.8);
        }
        if (change==4) {
            auto stale=input; stale.weather.reset();
            CHECK(!step(stale,ld,lp).accepted);
        }
        if (change==5) {
            advance(input,.4);
            input.weather->rain_mm_h=0.; input.weather->visibility_m=1000.;
            CHECK(step(input,ld,lp).accepted);
            input.weather->rain_mm_h=12.; input.weather->visibility_m=20.;
        }
        advance(input,.4,0.,change==2?150:50);
        if (change==0) ++input.permission.grant;
        if (change==1) input.observations.objects.front().id=input.tracks.front().id="other";
        const auto fresh=step(input,ld,lp);
        CHECK(fresh.accepted && std::abs(fresh.timed.front().speed-.175)<1e-9);
    }
    // At and below the slope boundary the nominal dry response is unchanged.
    for (double h:{1.5,2.,1./.45,2.23,2.5,3.,4.}) {
        Rules ld;
        Motion lp;
        auto input=headway_example(1.2,.8);
        input.ego.speed=.42;
        input.weather_bands={{10.,{},1.1,.16,h,true}};
        if (h>3.) input.ego.speed=0.;
        double previous=1.2;
        for (double speed:{.8,.4,.2,.1,.01,0.}) {
            if(speed!=.8) advance(input,speed);
            const auto run=step(input,ld,lp);
            CHECK(run.accepted && run.intent==Intent::Follow);
            const double original=std::max(0.,speed+.45*(1.2-h*speed));
            CHECK(run.timed.front().speed<=previous+1e-9);
            for (const auto& p:run.timed) CHECK(p.speed<=original+1e-9 && p.speed<=.88+1e-9);
            if (h<=1./.45)
                CHECK(std::abs(run.timed.front().speed-std::min(original,.548))<1e-9);
            previous=run.timed.front().speed;
        }
    }
    auto masked=headway_example(2.,.8);
    CHECK(std::abs(once(masked).timed.front().speed-.182)<1e-9);
    masked.weather->header.expires_ms=0;
    CHECK(!once(masked).accepted);
    auto dry=headway_example(.5,.4);
    dry.ego.speed=.25;
    dry.weather->rain_mm_h=0.; dry.weather->visibility_m=1000.;
    CHECK(std::abs(once(dry).timed.front().speed-.27)<1e-9);
}


void measured_standstill() {
    auto w=make();
    w.observations.objects={{"a",{162.,330.,0.},2.,1.5,.075,0.,true}};
    w.tracks={{"a",TrackKind::Vehicle,HaltReason::WaitingExcluded,{},false}};
    MotionConfig cfg;
    cfg.standstill_ns=100*scene_ms;
    Rules ld;
    Motion lp(cfg);
    auto sample=[&](double vx,double vy=0.,Millis dt=50) {
        w.observations.objects[0].vx=vx;
        w.observations.objects[0].vy=vy;
        tick(w,dt);
        return step(w,ld,lp);
    };
    auto age=[](const MotionResult& r) {
        for (const auto& v:r.diagnostics)
            if (v.rfind("standstill_ms:",0)==0) return v;
        return std::string{};
    };
    for (double v:{.075,.05,.025}) {
        const auto moving=sample(v);
        CHECK(moving.accepted && moving.intent==Intent::Follow && age(moving).empty());
    }
    CHECK(age(sample(0.))=="standstill_ms:0/100");
    auto before=sample(0.);
    CHECK(before.intent==Intent::Follow && age(before)=="standstill_ms:50/100");
    CHECK(sample(0.).intent==Intent::Avoid);
    for (double v:{.005,.01,.099}) {
        const auto restart=sample(v);
        CHECK(restart.accepted && restart.intent==Intent::Follow && age(restart).empty());
    }
    CHECK(age(sample(0.))=="standstill_ms:0/100");
    CHECK(age(sample(0.,.001)).empty());
    CHECK(age(sample(-.001)).empty());
    CHECK(age(sample(0.))=="standstill_ms:0/100");
    w.tracks[0].id=w.observations.objects[0].id="b";
    CHECK(age(sample(0.))=="standstill_ms:0/100");
    CHECK(age(sample(0.,0.,150))=="standstill_ms:0/100");
    const auto same=w.observations.header;
    tick(w,50);
    w.observations.header=same;
    CHECK(!step(w,ld,lp).accepted); // A duplicate sequence is rejected by LD.
    CHECK(age(sample(0.))=="standstill_ms:0/100");
    const auto frozen=w.observations.header;
    tick(w,50);
    w.observations.header=frozen;
    ++w.observations.header.sequence;
    CHECK(age(step(w,ld,lp))=="standstill_ms:0/100");
    ++w.permission.grant;
    CHECK(age(sample(0.))=="standstill_ms:0/100");
    w.tracks[0].halt=HaltReason::Unknown;
    CHECK(sample(0.).intent==Intent::Follow);
    const auto unknown=sample(0.);
    CHECK(unknown.intent==Intent::Follow && age(unknown)=="standstill_ms:100/100");
    CHECK(std::find(unknown.diagnostics.begin(),unknown.diagnostics.end(),
                    "wait_reason_unverified:b")!=unknown.diagnostics.end());
}


void normal_and_hold() {
    for (double spacing:{0.05,0.10,0.18,0.25}) {
        World w=make();
        MotionConfig cfg;
        cfg.step_m=spacing;
        auto run=once(w,cfg);
        CHECK(run.accepted && run.intent==Intent::Keep);
        CHECK(!run.timed.empty() && run.timed.front().speed>0. && !run.timed.back().speed);
        CHECK(std::abs(run.timed.back().pose.x-w.route.goal.x)<1e-6);
        for (const auto& pt:run.timed) CHECK(pt.speed<=1.2 && pt.direction==1);
        w.task_speed_cap=0.2;
        run=once(w,cfg);
        CHECK(run.accepted);
        for (const auto& pt:run.timed) CHECK(pt.speed<=0.2);
        w.task_speed_cap=0.;
        run=once(w,cfg);
        CHECK(run.accepted && run.state==MotionState::Holding);
        CHECK(run.trajectory.points.size()==2 && !run.trajectory.points[0].speed &&
              !run.trajectory.points[1].speed);
    }
    World w=make();
    w.ego.pose.x=219.97;
    auto run=once(w);
    CHECK(run.accepted && run.reason=="goal_hold");
    w.ego.pose.x=220.5;
    CHECK(!once(w).accepted);
    w=make();
    Rules rules;
    Motion motion;
    CHECK(step(w,rules,motion).accepted);
    tick(w);
    w.permission.move=false; w.permission.phase=Phase::Held;
    CHECK(step(w,rules,motion).state==MotionState::Holding);
    tick(w);
    w.permission.move=true; w.permission.phase=Phase::Running;
    CHECK(!step(w,rules,motion).accepted);
    tick(w);
    ++w.permission.grant;
    CHECK(step(w,rules,motion).accepted);
    tick(w);
    w.ego.speed=1.2;
    w.stop_requested=true;
    auto unsafe=step(w,rules,motion);
    CHECK(!unsafe.accepted && unsafe.request_stop && unsafe.trajectory.points.empty());
    w=make();
    w.ego.pose.y+=1.1;
    CHECK(!once(w).accepted);
    w.ego.pose.y-=0.6;
    CHECK(once(w).unexpected_deviation);
    w.localization_invalid=true;
    CHECK(!once(w).accepted);
}
// A road clipped to a user-selected destination does not relocate measured
// obstacles onto that destination. Keep true overlap and full-sweep checks.
void static_after_terminal() {
    for (bool rotated:{false,true}) {
        World w=make();
        w.ego.pose.x=w.route.goal.x-2.9608;
        w.ego.speed=1.2011;
        auto o=fixture::Inputs{}.obstacle;
        o.pose.x=w.route.goal.x+22.030604467;
        o.length=.01720893458;
        if (rotated) {
            const auto rotate=[](Pose& p) {
                const auto x=p.x;
                p.x=-p.y; p.y=x;
                p.yaw=1.5707963267948966;
            };
            rotate(w.ego.pose);rotate(w.route.goal);rotate(o.pose);
            for (auto& q:w.route.samples) rotate(q.pose);
        }
        const auto clear=once(w);
        CHECK(clear.accepted && clear.intent==Intent::Keep && !clear.replan);
        w.observations.objects={o};
        auto beyond=once(w);
        CHECK(beyond.accepted && beyond.intent==Intent::Keep && !beyond.replan &&
              beyond.timed.size()==clear.timed.size() && !beyond.timed.empty());
        for (std::size_t i=0;i<clear.timed.size();++i) {
            const auto& a=clear.timed[i];const auto& b=beyond.timed[i];
            CHECK(a.pose.x==b.pose.x && a.pose.y==b.pose.y && a.speed==b.speed);
        }
        // Its centre can be past B while its near face still blocks the
        // vehicle at B. A centre-only test would illegally clear the route.
        for (bool side:{false,true}) {
            auto near=o;
            near.pose=w.route.goal;
            if (rotated) near.pose.y+=2.; else near.pose.x+=2.;
            if (side) near.pose.yaw+=1.5707963267948966;
            near.length=2.;near.width=2.;
            w.observations.objects={near};
            auto blocked=once(w);
            CHECK(!blocked.accepted || blocked.request_stop || blocked.replan ||
                  (blocked.terminal_s && *blocked.terminal_s<w.route.samples.back().s));
        }
    }
}
void obstacle_groups() {
    World w=make();
    auto block=fixture::Inputs{}.obstacle;
    w.observations.objects={block};
    auto left=once(w);
    CHECK(left.accepted && left.intent==Intent::Avoid && left.trajectory.behavior==Behavior::AvoidLeft);
    CHECK(std::any_of(left.timed.begin(),left.timed.end(),
        [](const TimedPoint& t){return t.pose.y>332.0;}));
    CHECK(left.timed.back().pose.y==330.);
    for (auto& point:w.route.samples) {
        point.left=1.5; point.right=4.5; point.borrow_left=false; point.borrow_right=true;
    }
    auto right=once(w);
    CHECK(right.accepted && right.trajectory.behavior==Behavior::AvoidRight);
    for (auto& point:w.route.samples) point.borrow_right=false;
    auto blocked=once(w);
    CHECK(blocked.accepted && blocked.replan && blocked.terminal_s && *blocked.terminal_s<39.);
    CHECK(blocked.safety==MotionSafety::MinimalRiskStop);
    w=make();
    block.pose.x=170.;
    auto next=block;
    next.id="later"; next.pose.x=173.;
    w.observations.objects={block,next};
    const auto group=once(w);
    CHECK(group.accepted && group.intent==Intent::Avoid && *group.terminal_s==80.);
    for (const auto& p:group.timed)
        if (p.pose.x>=170. && p.pose.x<=173.) CHECK(p.pose.y>332.);
    std::reverse(w.observations.objects.begin(),w.observations.objects.end());
    const auto reversed=once(w);
    CHECK(reversed.accepted && reversed.timed.size()==group.timed.size());
    for (std::size_t i=0;i<reversed.timed.size();++i)
        CHECK(group.timed[i].pose.y==reversed.timed[i].pose.y);
    next.pose.x=187.; next.pose.y=333.;
    w.observations.objects={block,next};
    CHECK(once(w).intent==Intent::Avoid);
    next.width=6.; next.pose.y=331.5;
    w.observations.objects={block,next};
    auto sealed=once(w);
    CHECK(sealed.accepted && sealed.replan && *sealed.terminal_s<30.);
    w=make();
    w.observations.objects={block};
    Motion motion;
    Rules rules;
    CHECK(step(w,rules,motion).intent==Intent::Avoid);
    tick(w);
    w.observations.objects.clear();
    CHECK(step(w,rules,motion).intent==Intent::Avoid);
    w.confirmed_departures.insert(block.id);
    tick(w);
    CHECK(step(w,rules,motion).intent==Intent::Avoid);
    tick(w,500);
    CHECK(step(w,rules,motion).intent==Intent::Keep);
}
void clipped_support_and_independent_guard() {
    World w=make();
    auto block=fixture::Inputs{}.obstacle;
    w.observations.objects={block};
    Rules rules; Motion planner;
    CHECK(step(w,rules,planner).accepted);
    tick(w);
    w.observations.objects.front().pose.x+=0.04;
    auto shifted=step(w,rules,planner);
    CHECK(!shifted.accepted && shifted.reason=="changed_static_geometry:"+block.id);

    // An identified, partial static return can move inside a larger visible
    // patch. Planning and independent validation must both retain the old hit.
    w=make(); w.observations.objects={block};
    w.tracks={{block.id, TrackKind::Unknown, HaltReason::Unknown,{},false,true}};
    Motion patches; Rules scene;
    auto first=step(w,scene,patches);
    CHECK(first.accepted && first.intent==Intent::Avoid);
    tick(w);
    w.observations.objects.front().pose.y+=0.15;
    auto shifted_piece=step(w,scene,patches);
    CHECK(shifted_piece.accepted && shifted_piece.retained.size()==1);
    const auto& whole=shifted_piece.retained.front();
    CHECK(whole.width>=2.14999 && whole.pose.y-whole.width/2.<=329.00001);
    tick(w);
    w.observations.objects.front().pose={180.,333.,0.15};
    w.observations.objects.front().width=.02;
    auto disjoint=step(w,scene,patches);
    CHECK(!disjoint.retained.empty());
    CHECK(disjoint.intent==Intent::Avoid || disjoint.intent==Intent::Stop);
    tick(w); w.observations.objects.clear(); w.tracks.clear();
    auto lost=step(w,scene,patches);
    CHECK(lost.retained.size()>=2);
    tick(w); w.confirmed_departures.insert(block.id);
    CHECK(!step(w,scene,patches).retained.empty());
    for (int i=1;i<=10;++i) {
        tick(w);
        auto cleared=step(w,scene,patches);
        CHECK(cleared.retained.empty()==(i==10));
    }

    w=make(); block.dynamic=true; w.observations.objects={block};
    w.tracks={{block.id, TrackKind::Unknown, HaltReason::Unknown,{},false,true}};
    CHECK(!Rules{}.evaluate(w).valid);
    w.observations.objects.front().dynamic=false;
    w.tracks.front().kind=TrackKind::Pedestrian;
    CHECK(!Rules{}.evaluate(w).valid);
    w.tracks.front().kind=TrackKind::Unknown;
    w.observations.objects.front().vx=.01;
    CHECK(!Rules{}.evaluate(w).valid);
}

void continuous_turns() {
    using namespace motion_detail;
    World w=make();
    auto c=Rules{}.evaluate(w);
    MotionConfig cfg;
    const MotionProblem problem{w,c,cfg,80.,1.2,Intent::Avoid};
    const std::vector<Barrier> group{{"a",26.,33.,-2.,2.},{"b",38.,45.,1.,4.},
                                     {"c",50.,57.,-2.,2.}};
    const auto initial=curves(problem,group);
    CHECK(!initial.empty() && initial.front().denial.empty());
    c.station=48.;
    const auto returning=curves(problem,group);
    CHECK(!returning.empty() && returning.front().knots.size()==initial.front().knots.size());
    for (std::size_t i=0;i<initial.front().knots.size();++i)
        CHECK(returning.front().knots[i].lateral==initial.front().knots[i].lateral);
    c.station=0.;
    std::vector<Pose> straight;
    for (int i=0;i<=100;++i) straight.push_back({140.+0.2*i,330.,0.});
    std::vector<TimedPoint> out;
    Curve sudden{"short",{{1.,2.},{6.,0.}},1,{}};
    w.ego.speed=1.2;
    CHECK(speed_profile(problem,sudden,straight,out).ok);
    CHECK(out.front().speed>=1.1 && out.front().speed<1.2);
    w.task_speed_cap=0.3;
    c=Rules{}.evaluate(w);
    out.clear();
    CHECK(speed_profile(problem,sudden,straight,out).ok);
    CHECK(out.front().speed<=0.3);
}

void clipped_flank_speed() {
    World w=make();
    w.ego.speed=.58;
    w.observations.objects={{"wall",{143.,332.,0.},12.,2.,0.,0.,false}};
    w.tracks={{"wall",TrackKind::Unknown,HaltReason::Unknown,{},false,true}};
    Rules scene; Motion planner;
    const auto first=step(w,scene,planner);
    CHECK(first.accepted && first.timed.front().speed<.60);
    tick(w);
    // The current return covers only the far side of the same surface.
    w.observations.objects.front().width=.1;
    w.observations.objects.front().pose.y=332.9;
    const auto far=step(w,scene,planner);
    CHECK(far.accepted && !far.retained.empty());
    CHECK(far.timed.front().speed<=first.timed.front().speed+1.e-6);
    tick(w);
    w.observations.objects.clear(); w.tracks.clear();
    const auto gone=step(w,scene,planner);
    CHECK(gone.accepted && !gone.retained.empty());
    CHECK(gone.timed.front().speed<=first.timed.front().speed+1.e-6);
    tick(w); w.confirmed_departures.insert("wall");
    CHECK(!step(w,scene,planner).retained.empty());
    tick(w,500);
    const auto clear=step(w,scene,planner);
    CHECK(clear.accepted && clear.retained.empty() && clear.timed.front().speed>.65);
}

void prepare_for_caps() {
    World w=make();
    w.ego.speed=1.;
    auto ordinary=once(w);
    CHECK(ordinary.accepted);
    auto dock=zone(RuleKind::Dock,"edge");
    w.zones={dock};
    w.dock_edges={{header(w,"dock"),"edge",{143.7,331.1,0.},{160.,331.1,0.}}};
    auto measured=Rules{}.evaluate(w);
    CHECK(measured.valid && measured.speed_limit==1.5);
    auto approach=once(w);
    CHECK(approach.accepted && approach.timed.front().speed<ordinary.timed.front().speed);
    // At 12 mm/s the next cycle can enter the zero-speed band before
    // C1 can stop. Require a stop while the independent measurement is
    // still in the 0.1 m/s tier, including on subsequent stationary ticks.
    w.ego.speed=.012;
    const double nose=w.ego.pose.x+w.vehicle.front;
    const double flank=w.ego.pose.y+w.vehicle.left;
    w.dock_edges={{header(w,"dock"),"edge",{nose+.04,flank+.04,0.},{nose+.5,flank+.04,0.}}};
    auto near_dock=Rules{}.evaluate(w);
    CHECK(near_dock.valid && !near_dock.stop && near_dock.speed_limit==.1);
    auto braking=once(w);
    CHECK(braking.accepted && braking.state==MotionState::Holding &&
          braking.reason=="dock_stop_approach:edge" && braking.timed.front().speed==0.);
    w.ego.speed=0.;
    CHECK(once(w).state==MotionState::Holding);
    // Motion parallel to a measured edge outside the zero band is legal.
    w.dock_edges={{header(w,"dock"),"edge",{140.,flank+.06,0.},{160.,flank+.06,0.}}};
    CHECK(once(w).state!=MotionState::Holding);
    // The independent inspector still refuses a physically impossible speed
    // join after an unexpected immediate restriction.
    w=make(); w.ego.speed=1.2; w.task_speed_cap=.1;
    auto unsafe=once(w);
    CHECK(!unsafe.accepted && unsafe.reason=="no_feasible_candidate:speed_join");
}
void follow_and_pass() {
    World w=make();
    Object vehicle{"car",{140.+w.vehicle.front+2.,330.,0.},2.,1.5,0.,0.,true};
    w.observations.objects={vehicle};
    w.tracks={{"car",TrackKind::Vehicle,HaltReason::Queue,{},false}};
    auto follow=once(w);
    CHECK(follow.accepted && follow.intent==Intent::Follow &&
          follow.result==PlanStatus::Success && follow.state==MotionState::Holding &&
          follow.safety==MotionSafety::Normal);
    for (const auto& p:follow.timed) CHECK(!p.speed);
    w.observations.objects[0].pose.x=162.;
    w.observations.objects[0].vx=0.25;
    w.tracks[0].halt=HaltReason::Unknown;
    w.allow_overtake=true;
    MotionConfig cfg;
    cfg.slow_ns=scene_second;
    cfg.efficient_slow_ns=500*scene_ms;
    Motion normal(cfg);
    Rules rules;
    CHECK(step(w,rules,normal).intent==Intent::Follow);
    tick(w,999);
    CHECK(step(w,rules,normal).intent==Intent::Follow);
    tick(w,1);
    auto passing=step(w,rules,normal);
    CHECK(passing.accepted && passing.intent==Intent::Overtake && passing.pass==PassStage::Leaving);
    tick(w);
    w.allow_overtake=false;
    CHECK(step(w,rules,normal).intent==Intent::Follow);
    w.allow_overtake=true;
    cfg.pass=PassPolicy::Conservative; cfg.slow_ns=0;
    CHECK(once(w,cfg).intent==Intent::Follow);
    w.observations.objects[0].vx=0.;
    w.tracks[0].halt=HaltReason::Parked;
    CHECK(once(w,cfg).intent==Intent::Avoid);
    w.tracks[0].halt=HaltReason::Unknown;
    cfg.standstill_ns=0;
    const auto unknown=once(w,cfg);
    CHECK(unknown.intent==Intent::Follow);
    CHECK(std::find(unknown.diagnostics.begin(),unknown.diagnostics.end(),
        "wait_reason_unverified:car")!=unknown.diagnostics.end());
    w.tracks[0].halt=HaltReason::WaitingExcluded;
    CHECK(once(w,cfg).intent==Intent::Avoid);
    w.tracks[0].halt=HaltReason::Traffic;
    CHECK(once(w,cfg).intent==Intent::Follow);
}
void disabled_diagnostics() {
    auto w=make();
    w.observations.objects={{"lead",{159.1,330.,0.},2.58,1.43,0.,0.,true}};
    w.tracks={{"lead",TrackKind::Vehicle,HaltReason::Disabled,{},false}};
    auto has=[](const MotionResult& m,const std::string& prefix) {
        return std::any_of(m.diagnostics.begin(),m.diagnostics.end(),
            [&](const auto& text){return text.rfind(prefix,0)==0;});
    };
    const auto open=once(w);
    CHECK(open.accepted && open.intent==Intent::Avoid);
    CHECK(has(open,"disabled_access:lead:avoid=1:left=1:right=0") && !has(open,"disabled_blocked:"));
    w.forbid_avoid=true;
    const auto limited=once(w);
    CHECK(limited.accepted && limited.intent==Intent::Follow);
    CHECK(has(limited,"disabled_blocked:lead:avoid_forbidden"));
    w.forbid_avoid=false;
    for (auto& sample:w.route.samples) sample.borrow_left=false;
    const auto sealed=once(w);
    CHECK(sealed.accepted && sealed.intent==Intent::Follow && sealed.block=="follow:lead");
    CHECK(has(sealed,"disabled_access:lead:avoid=1:left=0:right=0"));
    CHECK(has(sealed,"disabled_blocked:lead:sealed_downstream"));
    for (auto& sample:w.route.samples) sample.borrow_left=true;
    w.observations.objects.front().pose.x=149.1;
    const auto close=once(w);
    CHECK(close.accepted && close.intent==Intent::Follow && close.block=="follow:lead");
    CHECK(has(close,"disabled_blocked:lead:insufficient_entry_distance"));
    w.observations.objects.front().vx=.01;
    CHECK(!has(once(w),"disabled_"));
    w.observations.objects.front().vx=0.;
    w.tracks.front().halt=HaltReason::Unknown;
    CHECK(!has(once(w),"disabled_"));
}
void measured_opposing_retreat() {
    auto w=make();
    Rules scene; Motion planner;
    Object car{"opposing",{155.,330.,3.141592653589793},2.58,1.43,-1.,0.,true};
    w.observations.objects={car};
    w.tracks={{car.id,TrackKind::Vehicle,HaltReason::Unknown,{},false}};
    auto wait=[&]() {
        const auto run=step(w,scene,planner);
        CHECK(run.accepted && run.state==MotionState::Holding);
    };
    wait();
    tick(w); w.observations.objects.front().vx=0.;
    wait();
    for (int i=1;i<=12;++i) {
        tick(w);
        // A positive velocity label without actual separation is not a retreat.
        w.observations.objects.front().vx=1.;
        wait();
    }
    for (int i=0;i<9;++i) {
        tick(w); w.observations.objects.front().pose.x+=.05;
        wait();
    }
    const auto saved=w.tracks;
    const auto observed=w.observations.objects;
    tick(w); w.tracks.clear(); w.observations.objects.clear();
    wait();
    w.tracks=saved; w.observations.objects=observed;
    for (int i=0;i<10;++i) {
        tick(w); w.observations.objects.front().pose.x+=.05;
        wait();
    }
    tick(w); w.observations.objects.front().pose.x+=.05;
    const auto released=step(w,scene,planner);
    CHECK(released.accepted && released.intent==Intent::Follow);
    CHECK(std::find(released.diagnostics.begin(),released.diagnostics.end(),
                     "opposing_retreat_confirmed:opposing")!=released.diagnostics.end());
    tick(w); w.observations.objects.front().vx=-1.;
    wait();
}

void measured_goal_face() {
    World w=make();
    auto& objects=w.observations.objects;
    objects={{"ahead",{228.,330.,3.141592653589793},2.58,1.43,0.,0.,true}};
    w.tracks={{"ahead",TrackKind::Vehicle,HaltReason::Unknown,{},false}};
    const auto beyond=once(w);
    CHECK(beyond.accepted && beyond.intent==Intent::Keep);
    CHECK(beyond.terminal_s && *beyond.terminal_s==80.);
    CHECK(std::find(beyond.diagnostics.begin(),beyond.diagnostics.end(),
                     "beyond_goal_face:ahead")!=beyond.diagnostics.end());
    objects.front().pose.x=222.;
    auto near=once(w);
    CHECK(!near.accepted || (near.intent==Intent::Follow && *near.terminal_s<80.));
    objects.front().pose.x=228.;
    objects.front().vx=-.5;
    auto approaching=once(w);
    CHECK(!approaching.accepted || approaching.intent==Intent::Stop);
    objects.front().vx=0.;
    w.tracks.front().occluded=true;
    auto hidden=once(w);
    CHECK(std::find(hidden.diagnostics.begin(),hidden.diagnostics.end(),
                     "beyond_goal_face:ahead")==hidden.diagnostics.end());
}

void visible_traffic_frontiers() {
    auto w=make();
    w.ego.speed=.8;
    // A clipped, stationary transverse occupancy remains a stop beyond
    // ten seconds. Absence of an explicit prediction is not a release.
    Object person{"side",{164.98,330.,1.5707963267948966},.5,.02,0.,0.,true};
    w.observations.objects={person};
    w.tracks={{person.id,TrackKind::Pedestrian,HaltReason::Unknown,{},false}};
    auto plan=once(w);
    CHECK(plan.accepted && plan.intent==Intent::Stop && plan.reason=="crossing:side");
    CHECK(*plan.terminal_s<24. && !plan.timed.back().speed);
    // A parallel neighbour is not an intrusion until it starts moving
    // inward. It is still subject to the same independent timed sweep.
    w=make(); w.ego.speed=1.2;
    Object car{"joining",{145.,333.,0.},2.58,1.43,.8,0.,true};
    w.tracks={{car.id,TrackKind::Vehicle,HaltReason::Unknown,{},false}};
    w.observations.objects={car};
    CHECK(once(w).intent==Intent::Keep);
    w.observations.objects.front().vy=-.003;
    plan=once(w);
    CHECK(plan.accepted && plan.intent==Intent::Follow && plan.reason=="merge_approach:joining");
    CHECK(plan.timed.front().speed<w.ego.speed);
    for (const auto& pt:plan.timed) if (pt.pose.x>141.0) CHECK(pt.speed<=.8+1.e-8);
    w.observations.objects.front().vy=.02;
    CHECK(once(w).intent==Intent::Keep);
    // Head-on movement beyond the crossing horizon must not be ignored.
    w.observations.objects={{"joining",{164.9,330.,3.141592653589793},.1,1.4,-1.,0.,true}};
    plan=once(w);
    CHECK(plan.accepted && plan.intent==Intent::Stop && *plan.terminal_s<5.);
    // The terminal headway does not disappear at exactly zero lead speed.
    w.observations.objects={{"joining",{145.52,330.,0.},2.58,1.43,0.,0.,true}};
    w.ego.speed=.87;
    auto zero=once(w);
    w.observations.objects.front().vx=1.e-6;
    auto near_zero=once(w);
    CHECK(zero.accepted && near_zero.accepted &&
          std::abs(zero.timed.front().speed-near_zero.timed.front().speed)<1.e-5);
}
void missing_crossing_brake(TrackKind kind) {
    World w=make();
    Object ped{"walker",{144.9,330.,0.},.5,.5,0.,0.,true};
    if (kind==TrackKind::Vehicle) ped.pose.yaw=1.5707963267948966;
    w.observations.objects={ped};
    w.tracks={{"walker",kind,HaltReason::Unknown,{},false}};
    if (kind==TrackKind::Vehicle) {
        auto along=w;
        along.observations.objects.front().pose.yaw=0.;
        CHECK(once(along).intent==Intent::Follow);
    }
    w.ego.speed=1.1;
    Rules rules;
    Motion motion;
    const auto previous=step(w,rules,motion);
    CHECK(previous.accepted && previous.intent==Intent::Stop);
    CHECK(previous.timed.front().speed<w.ego.speed);
    tick(w); w.ego.pose.x+=.05; w.ego.speed=1.05;
    w.observations.objects.clear(); w.tracks.clear();
    auto nonbraking=w; auto stale_rules=rules; auto stale_motion=motion;
    nonbraking.ego.speed=previous.timed.front().speed;
    CHECK(!step(nonbraking,stale_rules,stale_motion).accepted);
    const auto missing=step(w,rules,motion);
    CHECK(missing.accepted && missing.intent==Intent::Stop && missing.retained.size()==1);
    CHECK(missing.terminal_s==previous.terminal_s);
    CHECK(missing.retained.front().width>ped.width);
    CHECK(missing.timed.front().speed<=previous.timed.front().speed);
    for (std::size_t i=1;i<missing.timed.size();++i)
        CHECK(missing.timed[i].speed<=missing.timed[i-1].speed);
    auto altered=w; auto isolated=motion; auto branch=rules;
    tick(altered); ++altered.permission.grant;
    CHECK(!step(altered,branch,isolated).accepted);
    altered=w; isolated=motion; branch=rules;
    tick(altered); altered.observations.complete=false;
    CHECK(!step(altered,branch,isolated).accepted);
    tick(w,600);
    CHECK(!step(w,rules,motion).accepted);
}
void crossing_and_sight() {
    World w=make();
    auto pedestrian=fixture::Inputs{}.crossing;
    pedestrian.pose.x=147.;
    w.observations.objects={pedestrian};
    w.tracks={{"ped",TrackKind::Pedestrian,HaltReason::Unknown,{},false}};
    Rules rules;
    Motion motion;
    auto crossing=step(w,rules,motion);
    CHECK(crossing.accepted && crossing.intent==Intent::Stop && !crossing.conflicts.empty());
    tick(w);
    w.observations.objects.clear(); w.tracks.clear();
    CHECK(step(w,rules,motion).state==MotionState::Holding);
    tick(w,1000);
    CHECK(step(w,rules,motion).state==MotionState::Holding);
    tick(w); w.confirmed_departures.insert("ped");
    CHECK(step(w,rules,motion).state==MotionState::Holding);
    tick(w,500);
    CHECK(step(w,rules,motion).intent==Intent::Keep);

    w=make();
    w.occlusion=SightLimit{"blind",2.,1.,0.30,0.1,true,true,100.};
    Motion creep;
    Rules channel;
    auto probe=step(w,channel,creep);
    CHECK(probe.accepted && probe.intent==Intent::Creep && probe.travel_remaining==1.);
    for (const auto& p:probe.timed) CHECK(p.speed<=0.24);
    tick(w);
    w.occlusion->travelled_m=100.6;
    w.ego.pose.x+=0.6;
    w.permission.move=false;
    CHECK(step(w,channel,creep).state==MotionState::Holding);
    tick(w);
    ++w.permission.grant;
    w.permission.move=true;
    probe=step(w,channel,creep);
    CHECK(probe.accepted && std::abs(probe.travel_remaining-0.4)<1e-7);
    tick(w);
    // With a positive balance just above the 0.101667 m minimum step,
    // there must already be a low terminal request before the hold.
    w.occlusion->travelled_m=100.898;
    w.ego.pose.x+=0.298;
    w.ego.speed=0.015;
    probe=step(w,channel,creep);
    CHECK(probe.accepted && !probe.at_travel_limit && probe.intent==Intent::Creep);
    CHECK(probe.timed.front().speed<=0.014);
    tick(w);
    w.occlusion->travelled_m=100.899;
    w.ego.pose.x+=0.001;
    w.ego.speed=0.;
    probe=step(w,channel,creep);
    CHECK(probe.accepted && probe.at_travel_limit && probe.reason=="creep_limit");
    CHECK(probe.timed.front().speed==0.);
    tick(w);
    w.occlusion->travelled_m=100.96;
    w.ego.pose.x+=0.061;
    probe=step(w,channel,creep);
    CHECK(probe.accepted && probe.at_travel_limit && probe.travel_remaining>0.);
    tick(w);
    w.occlusion->travelled_m=100.;
    CHECK(!step(w,channel,creep).accepted);
}
} // namespace
int main() {
    wet_headway();
    measured_standstill();
    normal_and_hold();
    static_after_terminal();
    obstacle_groups();
    clipped_support_and_independent_guard();
    continuous_turns();
    clipped_flank_speed();
    prepare_for_caps();
    follow_and_pass();
    disabled_diagnostics();
    measured_opposing_retreat();
    measured_goal_face();
    visible_traffic_frontiers();
    missing_crossing_brake(TrackKind::Pedestrian);
    missing_crossing_brake(TrackKind::Vehicle);
    crossing_and_sight();
}
