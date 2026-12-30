#include <p2/navigator.hpp>
#include <check.hpp>
using namespace p2;
using namespace p2::product;
namespace {
Origin at(const Context& c,const std::string& source,TimeNs now,Revision s=1) {
    return {c,source,source+"-1",s,now,now+100};
}
RouteSummary summary(Context c) {
    RouteSummary item;
    item.context=c; item.request_id="q"+std::to_string(c.route); item.digest="d"+std::to_string(c.route);
    item.distance_m=10; item.stamp_ns=2; item.expires_ns=100;
    item.segments={{1,"mid",{5,0,0},0,5,false,0,TargetAction::Pass,0},
                   {2,"goal",{10,0,0},5,10,false,0,TargetAction::Finish,0}};
    return item;
}
}
int main() {
    Context c{"A","travel",1,1,1,1,1,1,1,1};
    Navigator n;
    auto a=summary(c);
    CHECK(n.start(c,"q1",0,100).ok && !n.start(c,"q2",0,100).ok);
    CHECK(n.propose(a,2).ok && n.pending());
    auto q=*n.pending(); auto altered=q; altered.request="other";
    CHECK(!n.prepared({at(c,"ld",2),altered,true},2).ok);
    CHECK(n.prepared({at(c,"lp",2),q,true},2).ok);
    CommitEvidence proof{true,true,true,true,true,0,1};
    CHECK(!n.commit(c,proof,2).ok);
    CHECK(n.prepared({at(c,"ld",2),q,true},2).ok);
    CHECK(n.commit(c,proof,2).ok && !n.executable());
    CHECK(!n.control_seen(at(c,"c1",3),0,1,3).ok);
    CHECK(n.control_seen(at(c,"c1",3),1,1,3).ok && n.executable());
    auto replacement=c; ++replacement.route;
    auto b=summary(replacement); b.stamp_ns=4;
    CHECK(n.start(replacement,"q2",4,90).ok && n.propose(b,4).ok);
    auto ticket=*n.pending();
    for (auto source:{"ld","lp"}) CHECK(n.prepared({at(replacement,source,5),ticket,true},5).ok);
    proof.old_authority=1; proof.new_authority=2;
    CHECK(!n.commit(c,proof,5).ok && n.active()->digest==a.digest);
    CHECK(!n.decide({at(replacement,"gp",6),ticket,"auto",true},6).ok);
    CHECK(!n.decide({at(replacement,"operator",6),q,"customer",true},6).ok);
    auto copy=n;
    CHECK(copy.decide({at(replacement,"operator",6),ticket,"customer",false},6).ok);
    CHECK(!copy.pending() && copy.active()->digest==a.digest && !copy.commit(c,proof,7).ok);
    CHECK(n.decide({at(replacement,"operator",6),ticket,"customer",true},6).ok);
    copy=n; auto wrong=c; wrong.vehicle++;
    CHECK(!copy.commit(wrong,proof,7).ok && !copy.executable() && copy.active()->digest==a.digest);
    copy=n; CHECK(!copy.commit(c,proof,90).ok && !copy.pending());
    CHECK(n.commit(c,proof,7).ok && !n.executable());
    CHECK(!n.control_seen(at(c,"c1",8),1,1,8).ok);
    CHECK(n.control_seen(at(replacement,"c1",8),2,2,8).ok);
    Tolerance acceptance{.15,.1,.01,10,true};
    TargetEvidence e{at(replacement,"c1",9,1),"mid",2,2,{4,0,0},5,true,true,{}};
    CHECK(!n.advance_target(e,acceptance,9).ok);
    e.actual.x=5; CHECK(n.advance_target(e,acceptance,9).ok && !n.advance_target(e,acceptance,9).ok);
    ++replacement.segment;
    CHECK(n.control_seen(at(replacement,"c1",10),2,2,10).ok);
    CHECK(n.revoke(2,3).ok && !n.control_seen(at(replacement,"c1",11),2,3,11).ok);
    CHECK(!n.renew(3,3).ok && n.renew(3,4).ok && !n.executable());
    CHECK(n.control_seen(at(replacement,"c1",12),2,4,12).ok);
    e={at(replacement,"c1",90,2),"goal",4,2,{10,0,0},10,true,true,{}};
    CHECK(!n.advance_target(e,acceptance,90).ok);
    e.stop=StopProof{e.origin,4,"goal",true,true,true,0.,25};
    e.actual.yaw=.2; CHECK(!n.advance_target(e,acceptance,90).ok);
    e.actual.yaw=0.; CHECK(n.advance_target(e,acceptance,90).ok && n.done() && !n.executable());
    BlockTimer timer;
    BlockSample obs{at(c,"lp",0),"A","wall",true,false,true,true,false,0,0,.2,.8};
    auto tick=[&](TimeNs ms) {
        auto t=ms*1000000; obs.origin=at(c,"lp",t,obs.origin.sequence+1);
        obs.origin.deadline_ns=t+20000000000LL; return timer.update(obs,t);
    };
    obs.business_wait=true;
    CHECK(tick(0).ok && tick(10000).ok && !timer.since());
    obs.business_wait=false; obs.measured_stop_ns=10050000000LL; obs.confirmed_ns=10000000000LL;
    CHECK(tick(10050).ok && timer.since()==10050000000LL);
    CHECK(tick(10050).ok && tick(20000).ok && !timer.confirmation());
    {
        constexpr TimeNs sample=20010000000LL;
        auto sensor=at(c,"perception",sample);
        sensor.deadline_ns=sample+50000000;
        auto same=timer;
        CHECK(same.confirm_stationary_observation(sensor,"wall",true,sample).ok);
        CHECK(same.since()==timer.since() && !same.confirmation());
        CHECK(!same.confirm_stationary_observation(sensor,"wall",true,sample).ok && !same.since());
        auto changed=timer;
        CHECK(!changed.confirm_stationary_observation(sensor,"other",true,sample).ok && !changed.since());
        changed=timer;
        CHECK(!changed.confirm_stationary_observation(sensor,"wall",false,sample).ok && !changed.since());
    }
    auto clean=timer; auto clear=obs; clear.locally_blocked=false; ++clear.origin.sequence;
    CHECK(clean.update(clear,20050000000LL).ok && !clean.confirmation());
    CHECK(tick(20050).ok && timer.confirmation()->map==c.map);
    const auto initial_closure_id=timer.confirmation()->id;
    CHECK(tick(20100).reason=="already_confirmed" && timer.confirmation()->id==initial_closure_id);
    // Clearing one occurrence cannot make a later blockage by the same object
    // alias the old evidence or grant an old operator ticket a second use.
    timer=BlockTimer{};
    CHECK(tick(20150).ok && tick(30100).ok && !timer.confirmation());
    CHECK(tick(30150).ok && timer.confirmation() && timer.confirmation()->id!=initial_closure_id);
    CHECK(timer.confirmation()->evidence=="wall" && timer.confirmation()->detected_ns==30150000000LL);
    SwitchRecord r{"dock","r1","local",1,1,false,c,0,100}; LocalizationSwitch loc;
    CHECK(!loc.request(r,false,0).ok && loc.request(r,true,0).ok);
    ModeResult old{at(c,"localization",10),r,true,false,true,false,"local"};
    CHECK(loc.accept(old,10).ok && !loc.usable());
    CHECK(!loc.monitor(100,true,false).ok);
    ++r.visit; r.request="r2"; r.begin_ns=100; r.deadline_ns=200;
    CHECK(loc.request(r,true,100).ok && !loc.accept(old,100).ok && !loc.usable());
    auto new_result=old; new_result.request=r; new_result.origin=at(c,"localization",101);
    new_result.confirmed=true;
    CHECK(loc.accept(new_result,101).ok && loc.usable());
    CHECK(!loc.monitor(102,true,true).ok && !loc.usable());
    VisibilityWait wait;
    CHECK(wait.observe(c,"creep",.1,true,false,0,20).ok && !wait.waiting());
    CHECK(wait.observe(c,"creep",.1,true,true,1,20).ok && wait.waiting());
    CHECK(wait.observe(c,"creep",.1,true,true,1,20).ok && wait.remaining_ns()==20);
    CHECK(!wait.observe(c,"creep",.2,true,true,2,20).ok);
    CHECK(wait.observe(c,"creep",.1,true,true,21,20).ok && wait.manual());
    Recovery ok{true,true,true,true,true,false,false,false};
    CHECK(!wait.recover(ok,true).ok);
    ok.confirmed=true; CHECK(wait.recover(ok,true).ok && !wait.waiting());
}
