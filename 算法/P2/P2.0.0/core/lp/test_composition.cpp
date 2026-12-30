#include <p2/composition.hpp>
#include "path_detail.hpp"
#include "../ld/product_fixture.hpp"
#include <check.hpp>
#include <algorithm>
#include <functional>
#include <stdexcept>

using namespace product_fixture;
void feedback_checks();

namespace {
// Synthetic installation boundary only. No test receipt or package digest
// here is a release/vehicle observation. The solvers, Rules, Orders, and
// independent trajectory/vehicle checks below are production implementations.
std::string token(char c) { return std::string(64,c); }
Composition installed() {
    return {{"P2Product_Planning","P2.0.0",token('a'),token('b')},
            {"C1_Control","C1.0.0",token('c'),token('d')},
            {"p2.motion.v1","p2.behavior/1","1",token('a'),"{}",token('e')},
            {"offset.v1","p2.path/1","1",token('a'),"{}",token('e')},
            {"envelope.v1","p2.speed/1","1",token('a'),"{}",token('e')}};
}
PluginIdentity limited() {
    return {"test.limited","p2.speed/1","1",token('f'),"cap_mps=0.6",token('0')};
}
enum class Fault { None, Missing, Incompatible, Init, BadOutput, Drift, Throw };
struct Runtime;
struct Limited final : SpeedPlugin {
    explicit Limited(const Runtime& r):owner(r) {}
    const Runtime& owner;
    bool initialized{};
    mutable bool drifted{};
    std::string identity() const override { return limited().id; }
    PluginIdentity resolved() const override {
        auto value=limited();
        if (drifted) value.parameters="cap_mps=0.7";
        return value;
    }
    Check supports(const World&,const Constraints&) const override;
    Check initialize(const World&,const Constraints&) override;
    Check solve(const MotionProblem&,const std::vector<Pose>&,std::vector<TimedPoint>&) const override;
};
struct Runtime final : MotionRuntime {
    RuntimeBinding live;
    Fault fault{};
    mutable unsigned loaded{}, initialized{}, solves{};
    std::function<void()> on_solve;
    RuntimeBinding observe() const override { return live; }
    std::unique_ptr<SpeedPlugin> open_speed(const std::string& id) const override {
        if (fault==Fault::Missing || id!=limited().id) return {};
        ++loaded;
        return std::make_unique<Limited>(*this);
    }
};
Check Limited::supports(const World& w,const Constraints&) const {
    if (owner.fault==Fault::Incompatible || w.direction!=1) return {false,"unsupported_direction"};
    return {true,{}};
}
Check Limited::initialize(const World&,const Constraints&) {
    if (owner.fault==Fault::Init) return {false,"init_failed"};
    ++owner.initialized;
    initialized=true;
    return {true,{}};
}
Check Limited::solve(const MotionProblem& p,const std::vector<Pose>& path,std::vector<TimedPoint>& points) const {
    if (!initialized) return {false,"not_initialized"};
    ++owner.solves;
    if (owner.on_solve) owner.on_solve();
    if (owner.fault==Fault::Throw) throw std::runtime_error("plugin");
    auto problem=p;
    problem.cap=std::min(problem.cap,.6);
    auto ok=motion_detail::speed_profile(problem,{},path,points);
    if (ok.ok && owner.fault==Fault::BadOutput) points.at(1).pose.y+=8.;
    if (owner.fault==Fault::Drift) drifted=true;
    return ok;
}

SceneTime clock_ns=0;
ComputeBudget budget() { return {[](){return clock_ns;},50*scene_ms}; }
struct Run {
    World w{make()};
    Runtime runtime;
    Orders orders{w.permission.context.ego};
    MotionHost host{runtime,orders};
    Constraints ld;
    StopProof stop;
    Revision serial{};
    Run() {
        clock_ns=0;
        const auto& c=w.permission.context;
        VehicleProfile profile;
        profile.model="T100"; profile.chassis=Chassis::Tractor; profile.drive=Drive::Ackermann;
        profile.revision=c.vehicle; profile.parts={{"head",w.vehicle,{},0.,0.}};
        w.profile=profile;
        WorkStep first; first.id="first"; first.target=w.route.goal; first.position_m=.05;
        auto second=first; second.id="second"; second.target.x+=80.;
        CHECK(orders.submit({c.task,{first,second},{},200*scene_second},Submit::Queue,0).ok);
        CHECK(orders.dispatch({c,1,true,true,true,true,true,true},0).ok);
        runtime.live.installed=installed();
        runtime.live.planner_instance="planner/1";
        runtime.live.controller_instance="control/1";
        runtime.live.automatic=true;
        update(1000);
    }
    void update(Millis dt=50) {
        tick(w,dt);
        const auto& c=w.permission.context;
        for (auto* h:{&w.ego.header,&w.observations.header,&w.route.header}) h->context=c;
        w.control=StopEvidence{header(w,"c1"),w.permission.grant,true,w.ego.speed<=.005};
        const auto now=w.now_ns;
        w.body=BodyState{c,now,now+100*scene_ms,{{"head",w.ego.pose,w.vehicle,0.}},true,{}, {0.}};
        runtime.live.control={w.control->header,w.control->grant,true,w.control->stopped,false};
        runtime.live.grant=w.permission.grant;
        runtime.live.authority={c,"nav",c.task,w.ego.header.sequence,now,now+100*scene_second};
        stop={{c,"c1",c.task,w.control->header.sequence,now,now+100*scene_ms},
             w.permission.grant,"exchange",true,w.control->stopped,true,w.ego.speed,scene_second};
        ld=Rules{}.evaluate(w);
        CHECK(ld.valid);
    }
    SwitchRequest request(bool external,bool switching=false) {
        SwitchRequest r;
        r.origin=runtime.live.authority;
        r.origin.sequence=++serial;
        r.target=w.permission.context;
        r.requested=installed();
        if (external) r.requested.speed=limited();
        r.reason=switching?"next_navigation_stage":"startup";
        if (switching) {
            ++r.target.composition; ++r.target.stage; ++r.target.route;
            r.stop_id=stop.stop_id;
        }
        return r;
    }
    PlannedCycle start(bool external=false) {
        auto proposal=request(external);
        const auto trial=host.prepare(w,ld,proposal,budget());
        CHECK(trial.status.ok && trial.state==SwitchState::Prepared && !trial.active && trial.trial);
        auto result=host.run(w,ld,budget());
        CHECK(result.output && result.trace.state==SwitchState::Activated && result.trace.active);
        return result;
    }
    void next_stage(const SwitchRequest& r) {
        // Advance the real Orders state using goal evidence. The next route
        // starts at that measured pose, with a newly committed generation.
        tick(w,65000);
        w.ego.pose=w.route.goal;
        auto o=runtime.live.authority;
        o.source_ns=w.now_ns; ++o.sequence;
        StageEvidence e{o,w.permission.grant,"first",true,true,true,false,false,
                        w.ego.pose,"first",w.now_ns-scene_second};
        auto bad=e; bad.stopped=false;
        CHECK(!orders.finish(bad,w.now_ns).ok);
        CHECK(orders.finish(e,w.now_ns).ok);
        ++w.permission.grant; w.permission.context=r.target;
        CHECK(orders.dispatch({r.target,w.permission.grant,true,true,true,true,true,true},w.now_ns).ok);
        for (auto& s:w.route.samples) s.pose.x+=80.;
        w.route.goal.x+=80.;
        ++w.route.header.sequence;
        update();
    }
};

double peak(const MotionResult& m) {
    double value=0.;
    for (const auto& p:m.timed) value=std::max(value,p.speed);
    return value;
}
void replacement() {
    Run a,b;
    const auto native=a.start(), external=b.start(true);
    const auto& first=*native.output;
    const auto& second=*external.output;
    CHECK(first.path_algorithm==second.path_algorithm && first.path_algorithm=="offset.v1");
    CHECK(first.speed_algorithm=="envelope.v1" && second.speed_algorithm==limited().id);
    CHECK(native.trace.active->actual.behavior.id==external.trace.active->actual.behavior.id);
    CHECK(peak(second)<=.6 && peak(second)>0. && peak(second)<peak(first));
    CHECK(first.timed.size()==second.timed.size());
    for (std::size_t i=0;i<first.timed.size();++i) {
        CHECK(distance(first.timed[i].pose,second.timed[i].pose)<1e-9);
        CHECK(first.timed[i].pose.yaw==second.timed[i].pose.yaw);
    }
    CHECK(b.runtime.initialized==1 && b.runtime.solves>=2);
    CHECK(!b.host.run(b.w,b.ld,budget()).output);
    b.update(); b.runtime.fault=Fault::BadOutput;
    CHECK(!b.host.run(b.w,b.ld,budget()).output);
}

void archive() {
    Run r;
    const auto started=r.start(true);
    const auto archived=started.trace;
    CHECK(reproduction(archived,r.runtime).ok);
    r.runtime.fault=Fault::Missing;
    CHECK(reproduction(archived,r.runtime).reason=="speed_not_installed");
    CHECK(archived.active->actual.speed.id==limited().id);
    r.runtime.fault=Fault::None;
    for (int change=0;change<9;++change) {
        auto altered=archived;
        auto& other=altered.active->actual;
        switch(change) {
        case 0: other.planner.registration="P2_Planning"; break;
        case 1: other.controller.registration="C2_Control"; break;
        case 2: other.controller.build_sha256[0]='e'; break;
        case 3: other.planner.parameters_sha256[0]='e'; break;
        case 4: other.speed.version="2"; break;
        case 5: other.speed.parameters="cap_mps=1.2"; break;
        case 6: other.speed.parameters_sha256[0]='f'; break;
        case 7: other.path.api="p2.path/2"; break;
        case 8: other.planner.version="latest"; break;
        }
        CHECK(!reproduction(altered,r.runtime).ok);
        Run startup;
        auto requested=startup.request(true);
        requested.requested=other;
        CHECK(!startup.host.prepare(startup.w,startup.ld,requested,budget()).status.ok);
        CHECK(!startup.host.run(startup.w,startup.ld,budget()).output);
    }
    auto trial=archived;
    trial.state=SwitchState::Prepared; trial.trial=true;
    CHECK(!reproduction(trial,r.runtime).ok);
    auto changed=archived;
    changed.active->motion.max_jerk-=1.;
    CHECK(!reproduction(changed,r.runtime).ok);
    r.update();
    r.runtime.live.installed.controller.registration="C2_Control";
    CHECK(!r.host.run(r.w,r.ld,budget()).output);
}
void stage_switch() {
    Run r;
    auto initial=r.start();
    r.update();
    auto next=r.request(true,true);
    auto previous=r.w;
    auto ld=r.ld;
    auto insufficient=r.stop; --insufficient.stable_ns;
    CHECK(!r.host.prepare(r.w,r.ld,next,budget(),&insufficient).status.ok);
    auto stale=r.stop; --stale.origin.sequence;
    next=r.request(true,true);
    CHECK(!r.host.prepare(r.w,r.ld,next,budget(),&stale).status.ok);
    next=r.request(true,true);
    auto trial=r.host.prepare(r.w,r.ld,next,budget(),&r.stop);
    CHECK(trial.status.ok && trial.candidate && !trial.active && trial.previous);
    CHECK(trial.candidate->instance!=initial.trace.active->instance);
    CHECK(trial.previous->actual.speed.id==initial.output->speed_algorithm);
    const auto count=r.runtime.solves;
    CHECK(count>0);
    r.next_stage(next);
    const auto activated=r.host.run(r.w,r.ld,budget(),&r.stop);
    CHECK(activated.output && activated.trace.state==SwitchState::Activated);
    CHECK(activated.trace.active->context==next.target &&
          activated.trace.active->instance==trial.candidate->instance);
    CHECK(activated.output->trajectory.header.context==next.target &&
          activated.output->trajectory.grant==r.w.permission.grant &&
          activated.output->speed_algorithm==limited().id);
    CHECK(r.runtime.solves>count && activated.output->source_ns==r.w.now_ns);
    CHECK(!r.host.run(previous,ld,budget(),&r.stop).output);
    r.update();
    CHECK(r.host.run(r.w,r.ld,budget()).trace.state==SwitchState::Continued);
    r.update();
    r.runtime.live.planner_instance="planner/2";
    CHECK(!r.host.run(r.w,r.ld,budget()).output);
    r.update();
    r.runtime.live.planner_instance="planner/1";
    auto returned=r.host.run(r.w,r.ld,budget());
    CHECK(!returned.output && returned.trace.status.reason=="retired_deployment");
}
void rejection_and_fallback() {
    for (auto fault:{Fault::Missing,Fault::Init,Fault::Incompatible,Fault::BadOutput,Fault::Drift,Fault::Throw}) {
        Run r;
        auto active=r.start();
        r.update();
        r.runtime.fault=fault;
        const auto proposal=r.request(true,true);
        const auto failed=r.host.prepare(r.w,r.ld,proposal,budget(),&r.stop);
        CHECK(!failed.status.ok && failed.previous && !failed.active);
        if (fault==Fault::Init || fault==Fault::Incompatible || fault==Fault::Missing)
            CHECK(!r.runtime.solves);
        else CHECK(r.runtime.solves);
        auto next=r.host.run(r.w,r.ld,budget());
        CHECK(next.output && next.trace.state==SwitchState::Continued);
        CHECK(next.output->source_ns!=active.output->source_ns &&
              next.trace.active->instance==active.trace.active->instance &&
              next.output->speed_algorithm==active.output->speed_algorithm);
    }
    Run unsafe;
    unsafe.start();
    unsafe.update();
    unsafe.runtime.fault=Fault::Init;
    CHECK(!unsafe.host.prepare(unsafe.w,unsafe.ld,unsafe.request(true,true),budget(),&unsafe.stop).status.ok);
    unsafe.w.body->payload_kg={1.};
    CHECK(!unsafe.host.run(unsafe.w,unsafe.ld,budget()).output);
    Run moving;
    moving.start(); moving.w.ego.speed=.7; moving.update();
    auto proposed=moving.request(true,true);
    CHECK(!moving.host.prepare(moving.w,moving.ld,proposed,budget(),&moving.stop).status.ok);
    CHECK(moving.runtime.solves==0);
}
void loss_of_authority() {
    Run old;
    old.start();
    auto stale_control=old.runtime.live.control;
    auto stale_stop=old.w.control;
    old.update();
    old.runtime.live.control=stale_control;
    old.w.control=stale_stop;
    CHECK(!old.host.run(old.w,old.ld,budget()).output);
    old.update();
    old.runtime.live.automatic=false;
    CHECK(!old.host.run(old.w,old.ld,budget()).output);
    old.runtime.live.automatic=true;
    old.update();
    auto replay=old.host.run(old.w,old.ld,budget());
    CHECK(!replay.output && replay.trace.status.reason=="fresh_grant_required");
    Run unbound;
    unbound.start();
    unbound.update();
    --unbound.runtime.live.control.header.sequence;
    CHECK(!unbound.host.run(unbound.w,unbound.ld,budget()).output);
    Run takeover;
    takeover.start(); takeover.update();
    takeover.runtime.on_solve=[&] {
        if (!takeover.orders.manual()) CHECK(takeover.orders.takeover("operator",takeover.w.ego.pose).ok);
    };
    auto request=takeover.request(true,true);
    auto result=takeover.host.prepare(takeover.w,takeover.ld,request,budget(),&takeover.stop);
    CHECK(result.trial && !result.status.ok && takeover.orders.manual());
    CHECK(!takeover.host.run(takeover.w,takeover.ld,budget()).output);
    Run timeout;
    timeout.start(); timeout.update();
    timeout.runtime.on_solve=[] {clock_ns=50*scene_ms;};
    auto expired=timeout.host.prepare(timeout.w,timeout.ld,timeout.request(true,true),budget(),&timeout.stop);
    CHECK(!expired.status.ok && expired.trial && timeout.runtime.solves);
    CHECK(!timeout.host.run(timeout.w,timeout.ld,budget()).output);

    Run late;
    late.start(); late.update();
    auto proposal=late.request(true,true);
    proposal.origin.deadline_ns=late.w.now_ns+50*scene_ms;
    CHECK(late.host.prepare(late.w,late.ld,proposal,budget(),&late.stop).status.ok);
    late.next_stage(proposal);
    CHECK(!late.host.run(late.w,late.ld,budget(),&late.stop).output);
    CHECK(!late.host.run(late.w,late.ld,budget(),&late.stop).output);
    Run revoked;
    revoked.start(); revoked.update();
    auto proposed=revoked.request(true,true);
    CHECK(revoked.host.prepare(revoked.w,revoked.ld,proposed,budget(),&revoked.stop).status.ok);
    revoked.next_stage(proposed);
    revoked.runtime.on_solve=[&] {revoked.runtime.live.automatic=false;};
    CHECK(!revoked.host.run(revoked.w,revoked.ld,budget(),&revoked.stop).output);
    revoked.runtime.live.automatic=true;
    CHECK(!revoked.host.run(revoked.w,revoked.ld,budget(),&revoked.stop).output);
}
} // namespace
int main() {
    feedback_checks();
    replacement();
    archive();
    stage_switch();
    rejection_and_fallback();
    loss_of_authority();
}
