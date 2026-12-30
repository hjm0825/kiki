#include <p2/feedback.hpp>
#include <check.hpp>
#include "../ld/product_fixture.hpp"
using namespace product_fixture;

namespace {
struct Frame {
    World w{make()};
    MapStore maps;
    RoutingResult gp;
    Constraints ld;
    MotionResult lp;
    Receipt receipt;
    Inbox bus;
    Frame() {
        auto& c=w.permission.context;
        auto a=w.ego.pose, b=w.route.goal;
        RoadNetwork net;
        net.graph={c.map,c.scene,{{"A",a},{"B",b}},
            {{"road","A","B",{a,b},3.,3.,1.5,true,false,false}}};
        CHECK(maps.install(net).ok);
        RoutingRequest req;
        req.context=c; req.request_id="gp/1"; req.start="A";
        req.measured_start=a; req.expires_ns=10*scene_second;
        RouteTarget goal;
        goal.id=goal.node="B"; goal.pose=b; goal.action=TargetAction::Finish;
        req.targets.push_back(goal);
        gp=plan(*maps.snapshot(),req,w.vehicle,{},0);
        CHECK(gp.status.ok && gp.delivery && gp.delivery->segments.size()==1);
        w.route=gp.delivery->segments.front();
        receipt={header(w,"c1"),w.permission.grant,true,true,false};
        w.control=StopEvidence{receipt.header,receipt.grant,true,true};
        CHECK(bus.bind(c,{c.task,c.task,c.task,c.task,c.task}).ok);
    }
    void notify(Port p,const Header& h,const std::string& ref={}) {
        Message m;
        m.port=p; m.track=TrackType::Business; m.code="update"; m.reference=ref;
        m.origin={h.context,h.source,h.instance,h.sequence,h.stamp_ms*scene_ms,h.expires_ms*scene_ms};
        m.usable=true;
        CHECK(bus.receive(m,w.now_ns).status.ok);
        m.track=TrackType::Health; m.origin.deadline_ns=scene_second;
        CHECK(bus.receive(m,w.now_ns).status.ok);
    }
    Feedback run(MotionSelection s={}) {
        ld=Rules{}.evaluate(w);
        lp=Motion{}.plan(w,ld,s);
        auto map=header(w,"map",1000); map.sequence=maps.status().notification;
        notify(Port::Map,map);
        notify(Port::GP,w.route.header,gp.summary.digest);
        notify(Port::LD,ld.header);
        notify(Port::LP,lp.trajectory.header);
        notify(Port::Control,receipt.header);
        return read();
    }
    Feedback read() const {
        return feedback(bus,maps,gp.summary,*gp.delivery,w,ld,lp,receipt);
    }
};
}

void feedback_checks() {
    Frame clear;
    auto f=clear.run();
    CHECK(f.evidence.ok && f.progress==Progress::Monitor);
    auto old=clear.receipt;
    ++clear.receipt.grant;
    CHECK(!clear.read().evidence.ok);
    clear.receipt=old;
    clear.receipt.header.instance="prior-control";
    CHECK(!clear.read().evidence.ok);
    clear.receipt=old;
    clear.w.route.samples[1].left+=1.;
    CHECK(!clear.read().evidence.ok);
    clear.w.route.samples[1]=clear.gp.delivery->segments.front().samples[1];
    CHECK(clear.read().evidence.ok);
    CHECK(!clear.maps.install({}).ok && !clear.read().evidence.ok);

    Frame wait;
    wait.w.zones={zone(RuleKind::Traffic)};
    f=wait.run();
    CHECK(f.evidence.ok && f.scene==SceneState::Waiting && f.progress==Progress::RuleWait);

    Frame following;
    following.w.observations.objects={{"car",{140.+following.w.vehicle.front+2.,330.,0.},2.,1.5,0.,0.,true}};
    following.w.tracks={{"car",TrackKind::Vehicle,HaltReason::Queue,{},false}};
    f=following.run();
    CHECK(f.evidence.ok && f.result==PlanStatus::Success && f.intent==Intent::Follow &&
          f.motion==MotionState::Holding && f.safety==MotionSafety::Normal &&
          f.progress==Progress::FollowingStop);
    following.receipt.stopped=false;
    CHECK(!following.read().evidence.ok && following.read().progress==Progress::Stop);

    Frame blocked;
    blocked.w.observations.objects={{"left",{180.,331.6,0.},1.,2.,0.,0.,false},
                                     {"right",{180.,328.,0.},1.,2.,0.,0.,false}};
    f=blocked.run();
    CHECK(f.evidence.ok && f.scene==SceneState::Blocked && f.progress==Progress::AssessBlock);

    Frame timeout;
    MotionSelection sel; sel.deadline_ns=1; sel.monotonic_ns=[]()->SceneTime{return 1;};
    f=timeout.run(sel);
    CHECK(f.evidence.ok && f.result==PlanStatus::Timeout && f.progress==Progress::Recover);
    Frame stale;
    CHECK(stale.run().evidence.ok);
    // Current LD and C1 notifications and all five healthy heartbeats. Only
    // LP fails to update before the exclusive end of its business window.
    tick(stale.w,100);
    stale.ld=Rules{}.evaluate(stale.w);
    stale.receipt.header=header(stale.w,"c1");
    stale.notify(Port::LD,stale.ld.header);
    stale.notify(Port::Control,stale.receipt.header);
    f=stale.read();
    CHECK(f.health.ok && !f.business.ok && f.business.reason=="lp_business" &&
          !f.evidence.ok && f.progress==Progress::Stop);
}
