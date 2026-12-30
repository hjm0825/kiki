#include <p2/navigation.hpp>
#include "check.hpp"

namespace {
using namespace p2;
const Context id{"T100","test",1,2,3,4,5,6,7,8};
const RouteRequest request{{id,"nav",id.task,3,0,1000},"A","B",{},{10,0,0}};
const Header commit{id,"gp",id.task,3,0,1000};
const Readiness ready{id,true,"ready"};
Event command(Command cmd, Revision seq, Millis t, const std::string& source = "ui") {
    return {{id,source,id.task,seq,t,t+100},cmd,"operator"};
}
Receipt status(Revision grant, Revision seq, Millis t, bool stop=false, bool goal=false) {
    return {{id,"c1",id.task,seq,t,t+100},grant,true,stop,goal};
}
Navigation activated() {
    Navigation nav;
    CHECK(nav.start(request,commit,ready,ready,0).ok);
    CHECK(nav.permission().phase == Phase::Running && nav.permission().move && nav.permission().grant==1);
    return nav;
}
void activation() {
    for (int i=0; i<5; ++i) {
        auto gp = commit;
        switch (i) {
        case 0: ++gp.context.route; break;
        case 1: ++gp.sequence; break;
        case 2: ++gp.expires_ms; break;
        case 3: gp.source = "ld"; break;
        default: gp.instance = "another_run";
        }
        Navigation nav;
        CHECK(!nav.start(request,gp,ready,ready,0).ok);
        CHECK(!nav.permission().move && nav.permission().phase == Phase::Rejected);
        CHECK(!nav.start(request,commit,ready,ready,0).ok);
    }
    auto wrong = ready;
    ++wrong.context.composition;
    Navigation nav;
    CHECK(!nav.start(request,commit,wrong,ready,0).ok && !nav.permission().move);
    Navigation denied;
    CHECK(denied.reject(request,"no_route",0).ok && denied.permission().reason=="no_route");
    Navigation delayed;
    CHECK(delayed.start(request,commit,ready,ready,25).ok);
    CHECK(delayed.step(25,ready,ready,std::nullopt).move);
    CHECK(delayed.step(75,ready,ready,status(1,1,0,true,true)).phase==Phase::Fault);
    Navigation arrived = activated();
    CHECK(arrived.step(0,ready,ready,std::nullopt).move);
    CHECK(arrived.step(50,ready,ready,status(1,1,0,true,false)).move);
    CHECK(arrived.step(100,ready,ready,status(1,2,50,false,true)).move);
    const auto done = arrived.step(150,ready,ready,status(1,3,100,true,true));
    CHECK(done.phase == Phase::Arrived && done.grant==2 && !done.move);
    CHECK(arrived.step(200,ready,ready,std::nullopt).phase == Phase::Arrived);
}
void pause() {
    auto nav = activated();
    auto a = command(Command::Pause,1,50);
    auto b = command(Command::Pause,1,50,"dispatch");
    const auto ack = nav.event(a,50);
    CHECK(ack.ok && nav.event(a,50).reason == ack.reason);
    CHECK(nav.event(b,50).ok && nav.pause_count()==2 && nav.pause_reasons().size()==2);
    CHECK(!nav.permission().move && nav.permission().grant==2);
    auto conflict = a;
    conflict.command = Command::Cancel;
    CHECK(!nav.event(conflict,50).ok);
    CHECK(nav.step(50,ready,ready,status(1,1,0,true,true)).phase==Phase::Stopping);
    CHECK(!nav.event(command(Command::Resume,2,100),100).ok);
    CHECK(nav.step(100,ready,ready,status(2,2,50)).phase==Phase::Stopping);
    CHECK(nav.step(150,ready,ready,status(2,3,100,true)).phase==Phase::Held);
    CHECK(!nav.event(command(Command::Resume,1,200,"wrong"),200).ok);
    CHECK(nav.event(command(Command::Resume,3,200),200).ok && nav.pause_count()==1);
    CHECK(nav.step(200,ready,ready,status(2,4,150,true)).phase==Phase::Held);
    CHECK(nav.event(command(Command::Resume,2,250,"dispatch"),250).ok && nav.pause_count()==0);
    CHECK(!nav.permission().move);
    const auto run = nav.step(250,ready,ready,status(2,5,200,true));
    CHECK(run.move && run.phase==Phase::Running && run.grant==3);
    CHECK(nav.event(a,250).ok && nav.pause_count()==0); // prior acknowledgement, no new effect
    CHECK(nav.step(300,ready,ready,status(2,6,250,true,true)).phase==Phase::Fault);
}
void cancel() {
    auto nav = activated();
    const auto stop = command(Command::Cancel,1,50);
    CHECK(nav.event(stop,50).ok);
    CHECK(nav.step(50,ready,ready,status(1,1,0,true,true)).phase==Phase::Cancelling);
    CHECK(nav.event(stop,100).ok && !nav.event(command(Command::Resume,2,100),100).ok);
    CHECK(nav.step(100,ready,ready,status(2,2,50)).phase==Phase::Cancelling);
    const auto end = nav.step(150,ready,ready,status(2,3,100,true,true));
    CHECK(!end.move && end.grant==2 && end.phase==Phase::Cancelled);
    CHECK(nav.event(stop,250).ok);
    auto stale = activated();
    CHECK(stale.event(stop,50).ok);
    CHECK(stale.step(50,ready,ready,status(1,1,0)).phase==Phase::Cancelling);
    CHECK(stale.step(100,ready,ready,status(2,2,40,true)).phase==Phase::Fault);
    auto loss = activated();
    CHECK(loss.event(stop,50).ok);
    CHECK(loss.step(50,ready,ready,status(1,1,0)).phase==Phase::Cancelling);
    CHECK(loss.step(100,ready,ready,std::nullopt).phase==Phase::Fault);
    CHECK(loss.step(150,ready,ready,status(2,3,100,true,true)).phase==Phase::Fault);
}
void invalid_inputs() {
    for (int i=0; i<9; ++i) {
        auto nav = activated();
        auto r = status(1,1,0,true,true);
        switch (i) {
        case 0: ++r.header.context.epoch; break;
        case 1: r.header.context.ego = "other"; break;
        case 2: r.header.instance = "wrong"; break;
        case 3: r.header.source = "lp"; break;
        case 4: r.header.expires_ms = 50; break;
        case 5: r.accepted = false; break;
        case 6: ++r.grant; break;
        case 7: r.header.stamp_ms = 50; break;
        default: r.header.stamp_ms = 60;
        }
        const auto p = nav.step(50,ready,ready,r);
        CHECK(p.phase==Phase::Fault && !p.move && !p.reason.empty());
    }
    auto nav = activated();
    auto wrong = command(Command::Pause,1,50);
    ++wrong.header.context.stage;
    CHECK(!nav.event(wrong,50).ok && nav.permission().move);
    CHECK(!nav.event(command(Command::Pause,1,0),100).ok);
    CHECK(nav.step(100,ready,ready,status(1,1,50)).move);
    CHECK(nav.step(125,ready,ready,status(1,1,50)).phase==Phase::Fault);
    nav = activated();
    CHECK(nav.step(50,ready,ready,status(1,1,0)).move);
    CHECK(nav.step(40,ready,ready,status(1,2,10)).phase==Phase::Fault);
    nav = activated();
    CHECK(nav.step(1000,ready,ready,status(1,1,950,true,true)).phase==Phase::Fault);
    nav = activated();
    CHECK(nav.step(50,ready,{id,false,"lp_exit"},status(1,1,0,true,true)).phase==Phase::Fault);
    nav = activated();
    CHECK(nav.event(command(Command::Pause,3,50),50).ok);
    CHECK(!nav.event(command(Command::Resume,2,50),50).ok);
    CHECK(!nav.event(command(Command::Resume,4,25),50).ok);
    CHECK(nav.event(command(Command::Resume,4,25),50).reason=="event_stamp_regressed");
    CHECK(!nav.event(command(Command::Pause,3,50),40).ok && nav.permission().phase==Phase::Fault);
    nav = activated();
    CHECK(!nav.event(command(Command::Pause,1,1000),1000).ok && nav.permission().phase==Phase::Fault);
    nav = activated();
    CHECK(nav.fault("lost").phase==Phase::Fault && !nav.permission().move);
    CHECK(!nav.event(command(Command::Resume,1,0),0).ok);
}
} // namespace
int main() {
    activation();
    pause();
    cancel();
    invalid_inputs();
}
