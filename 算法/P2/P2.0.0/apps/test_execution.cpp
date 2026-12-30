#include <p2/execution.hpp>
#include <check.hpp>
using namespace p2;
using namespace p2::product;
namespace {
Context c{"Ego_001","order",1,1,1,1,1,1,1,1};
Vehicle v{1.768,.82,.719,.709,1.199,.436,3.,1.6};
Header tag(const char* who,Millis time) {
    return {c,who,c.task,Revision(time/50+1),time,time+100};
}
Check prepare(Execution& e) {
    MapSnapshot map{1,1,{{"A",{}},{"B",{80,0,0}}},{{"static","A","B",{{},{80,0,0}},4.5,1.5,1.5,true,false,false}}};
    RouteRequest r{tag("nav",0),"A","B",{},{80,0,0}};
    r.header.expires_ms=300000;
    return e.prepare(map,r,v,0);
}
Cycle tick(Millis t,Revision grant) {
    Cycle x;
    auto& in=x.input; in.now_ms=t;
    in.ego={tag("vehicle",t),{},0,true};
    in.observations={tag("perception",t),{},true};
    if (t>0) in.receipt=Receipt{tag("c1",t-50),grant,true,false,false};
    return x;
}
// Core-only synthetic credentials. The SDK separately proves the installed
// packages and controller process. No fake deployment is a replay credential.
Composition sample_install() {
    const auto s=[](char c){return std::string(64,c);};
    return {{"P2Product_Planning","P2.0.0",s('a'),s('b')},
            {"C1_Control","C1.0.0",s('c'),s('d')},
            {"p2.motion.v1","p2.behavior/1","1",s('a'),"{}",s('e')},
            {"offset.v1","p2.path/1","1",s('a'),"{}",s('e')},
            {"envelope.v1","p2.speed/1","1",s('a'),"{}",s('e')}};
}
struct SampleBinding final : ExecutionBinding {
    explicit SampleBinding(Composition native=sample_install())
        :ExecutionBinding(native,native.speed,"planner-test") {}
    std::unique_ptr<SpeedPlugin> open_speed(const std::string&) const override {return {};}
};
Cycle runtime_tick(Millis t,Revision g) {
    auto x=tick(t,g);
    x.controller_instance="test-controller";
    x.budget={[]()->TimeNs{return 1;},1000};
    return x;
}
void deployed_feedback() {
    SampleBinding bound;
    Execution e;
    CHECK(e.bind(bound).ok && prepare(e).ok && !e.bind(bound).ok);
    Execution duplicate;
    CHECK(!duplicate.bind(bound).ok);
    auto copied=e;
    CHECK(copied.step(runtime_tick(0,1)).permission.reason=="installation_owner_changed");
    auto first=e.step(runtime_tick(0,1));
    CHECK(!first.trajectory && !first.composition && first.feedback && !first.feedback->evaluated);
    auto start=e.step(runtime_tick(50,1));
    if (!start.trajectory) throw std::runtime_error("deployed dispatch "+start.permission.reason);
    CHECK(start.permission.grant==2 && start.trial && start.trial->trial &&
          start.trial->state==SwitchState::Prepared && !start.trial->active);
    CHECK(start.composition && start.composition->state==SwitchState::Activated &&
          !start.composition->trial && start.composition->active && start.composition->active->instance==1);
    CHECK(start.feedback && start.feedback->evaluated && start.feedback->status.evidence.ok &&
          start.feedback->status.grant==1 && start.feedback->tracks.size()==10);
    for (const auto& a:start.feedback->events)
        CHECK(a.acknowledged && !a.duplicate && a.disposition=="observed" && a.attempts==1);
    auto next=e.step(runtime_tick(100,2));
    CHECK(next.trajectory && next.composition && next.composition->active && !next.trial &&
          next.composition->state==SwitchState::Continued && next.feedback->status.grant==2);
    auto pause=runtime_tick(150,2);
    pause.input.events={{tag("operator",150),Command::Pause,"pause"}};
    auto held=e.step(pause);
    CHECK(!held.trajectory && held.permission.grant==3 && !held.composition);
    for (int i=200;i<=1000;i+=50)
        CHECK(e.step(runtime_tick(i,3)).permission.phase==Phase::Stopping);
    auto stop=runtime_tick(1050,3);
    stop.input.receipt->stopped=true; stop.measured_stationary_ns=1000000000;
    CHECK(e.step(stop).permission.phase==Phase::Held);
    auto resume=runtime_tick(1100,3);
    resume.input.receipt->stopped=true; resume.measured_stationary_ns=1050000000;
    resume.input.events={{tag("operator",1100),Command::Resume,"pause"}};
    auto go=e.step(resume);
    if (!go.trajectory) throw std::runtime_error("deployed resume "+go.permission.reason);
    CHECK(go.permission.grant==4 && go.feedback->status.grant==3 && go.composition->active->instance==1);
    auto departure=runtime_tick(1150,4);
    departure.input.receipt->stopped=true; departure.measured_stationary_ns=1100000000;
    departure.input.ego.speed=.0108;
    auto moved=e.step(departure);
    CHECK(moved.trajectory && moved.validation.ok && !moved.feedback->status.stopped &&
          moved.feedback->status.grant==4);
    auto stale=runtime_tick(1200,4);
    stale.controller_instance="previous-controller";
    auto refused=e.step(stale);
    CHECK(!refused.trajectory && !refused.permission.move &&
          refused.permission.reason=="controller_instance_changed");
    auto old=sample_install();
    old.controller.registration="C1Product_Control"; // adapter is not the physical package
    SampleBinding wrong(old);
    Execution legacy;
    CHECK(legacy.bind(wrong).ok && prepare(legacy).ok);
    legacy.step(runtime_tick(0,1));
    auto invalid=legacy.step(runtime_tick(50,1));
    CHECK(!invalid.trajectory && !invalid.permission.move && invalid.trial && !invalid.trial->status.ok);
    SampleBinding shifted;
    Execution bad;
    CHECK(bad.bind(shifted).ok && prepare(bad).ok);
    bad.step(runtime_tick(0,1));
    auto fake=runtime_tick(50,1);
    ++fake.input.receipt->header.sequence;
    auto unpaired=bad.step(fake);
    CHECK(!unpaired.trajectory && unpaired.permission.reason=="unpaired_control_receipt");
}

// The local LP strategy is immutable at Reset and cannot be selected by a
// speed request while moving. Real SDK process identity is tested separately.
struct ResumeBinding final : ExecutionBinding {
    PluginIdentity alternative;
    bool reject{},busy{};
    mutable unsigned opened{},initialized{};
    static PluginIdentity capped() {
        auto p=sample_install().speed;
        p.id="envelope.capped.v1";
        p.parameters_sha256=std::string(64,'f');
        return p;
    }
    ResumeBinding():ExecutionBinding(sample_install(),sample_install().speed,"planner-test",{},capped()),
                    alternative(capped()) {}
    std::unique_ptr<SpeedPlugin> open_speed(const std::string& id) const override {
        ++opened;
        return id==alternative.id ? make_capped_speed(alternative) : nullptr;
    }
    Check initialize_execution(SpeedPlugin& p,const World& w,const Constraints& ld) const override {
        ++initialized;
        if (auto ok=p.initialize(w,ld); !ok.ok) return ok;
        if (busy) return {false,"late_endpoint"};
        if (reject) return {false,"capped_initialization_distance"};
        return {true,{}};
    }
};
void speed_change() {
    for (int mode=0;mode<5;++mode) {
        ResumeBinding binding;
        binding.reject=mode==1;
        binding.busy=mode==2;
        const auto cause=mode==3 ? "other_hold" : "lp_speed_handover";
        Execution exe;
        CHECK(exe.bind(binding).ok && prepare(exe).ok);
        exe.step(runtime_tick(0,1));
        auto start=exe.step(runtime_tick(50,1));
        CHECK(start.trajectory && start.feedback && start.feedback->evaluated &&
              start.composition->active->instance==1 && !start.handover);
        const auto peak=[](const MotionResult& r) {
            double speed=0.;
            for (const auto& p:r.timed) if (p.speed>speed) speed=p.speed;
            return speed;
        };
        CHECK(peak(*start.motion)>capped_speed_mps);
        auto moving=runtime_tick(100,2);
        moving.input.events={{tag("supervisor",100),Command::Resume,cause}};
        auto no_hold=exe.step(moving);
        CHECK(no_hold.trajectory && !no_hold.event_results.front().ok &&
              !no_hold.handover && !binding.opened);
        auto pause=runtime_tick(150,2);
        pause.input.events={{tag("supervisor",150),Command::Pause,cause}};
        auto revoked=exe.step(pause);
        CHECK(!revoked.trajectory && revoked.permission.grant==3 && !revoked.composition);
        for (int i=200;i<=1000;i+=50) {
            auto still=exe.step(runtime_tick(i,3));
            CHECK(still.permission.phase==Phase::Stopping && !still.trajectory && !still.handover);
        }
        auto stopped=runtime_tick(1050,3);
        stopped.input.receipt->stopped=true; stopped.measured_stationary_ns=1000000000;
        CHECK(exe.step(stopped).permission.phase==Phase::Held);
        auto resume=runtime_tick(1100,3);
        resume.input.receipt->stopped=true;
        resume.measured_stationary_ns=mode==4 ? 999999999 : 1050000000;
        resume.input.events={{tag("supervisor",1100),Command::Resume,cause}};
        auto go=exe.step(resume);
        if (mode>=3) {
            CHECK(!go.trajectory && !go.permission.move && !go.handover && !binding.opened);
            continue;
        }
        if (!go.handover) throw std::runtime_error("missing speed handover "+go.permission.reason);
        const auto& transition=*go.handover;
        CHECK(transition.trial && !transition.active && transition.previous->instance==1 &&
              transition.candidate->instance==2 && transition.speed_used=="envelope.capped.v1" &&
              transition.path_used==start.composition->path_used &&
              binding.opened==2 && binding.initialized==1 && go.trial);
        if (mode==2) {
            CHECK(!go.trajectory && !go.permission.move && !go.composition &&
                  !transition.status.ok && transition.status.reason=="late_endpoint");
            continue;
        }
        if (!go.trajectory) throw std::runtime_error("speed resume failed "+go.permission.reason);
        CHECK(transition.status.ok==!mode && go.feedback->evaluated &&
              go.feedback->status.evidence.ok && go.feedback->status.grant==3 &&
              go.permission.grant==4 && go.composition->grant==4 &&
              go.composition->active->instance==(mode?1u:2u) && !go.composition->trial &&
              go.composition->previous->instance==1 &&
              go.composition->state==(mode?SwitchState::Continued:SwitchState::Activated) &&
              go.composition->speed_used==(mode?"envelope.v1":"envelope.capped.v1") &&
              go.composition->path_used==transition.path_used &&
              go.motion->trajectory.header.sequence==resume.input.ego.header.sequence &&
              go.motion->source_ns==1100000000 && go.motion->trajectory.grant==4 &&
              (peak(*go.motion)>capped_speed_mps)==bool(mode));
        auto after=runtime_tick(1150,4);
        after.input.receipt->stopped=true; after.measured_stationary_ns=1100000000;
        after.input.ego.speed=.0108;
        auto active=exe.step(after);
        CHECK(active.trajectory && !active.handover && !active.trial &&
              active.composition->state==SwitchState::Continued &&
              active.composition->active->instance==go.composition->active->instance &&
              active.composition->speed_used==go.composition->speed_used);
    }
}
class DeadlinePort final: public MotionPort {
public:
    bool available() const override { return true; }
    Revision generation() const override { return 1; }
    bool quarantined() const override { return late; }
    MotionResult evaluate(const World& w,const Constraints& limits) override {
        if (++calls==1) return lp.plan(w,limits);
        CHECK(calls==2);
        MotionResult result;
        result.result=PlanStatus::Timeout;
        result.reason="lp_worker_timeout";
        result.request_stop=true;
        result.source_ns=result.expires_ns=w.now_ns;
        result.observation_sequence=w.observations.header.sequence;
        result.previous_success=w.ego.header.sequence-1;
        result.trajectory.behavior=Behavior::Invalid;
        result.state=MotionState::Stopping;
        if (corrupt) result.trajectory.points.resize(1);
        return result;
    }
    Motion lp;
    int calls{};
    bool corrupt{},late{};
};
void independent_guard_on_timeout(bool corrupt) {
    Execution e;
    CHECK(prepare(e).ok);
    DeadlinePort port;
    port.corrupt=corrupt;
    auto run=[&](Millis t,Revision g) {
        auto step=tick(t,g);
        step.motion_port=&port;
        if (t>=150) {
            step.input.observations.objects.push_back({"intruder",{v.front+.30,0.,0.},.5,.5,0.,0.,false});
            step.input.events.push_back({tag("operator",t),Command::Resume,"lp_worker_timeout"});
        }
        return e.step(step);
    };
    run(0,1);
    auto active=run(50,1);
    CHECK(active.permission.move && active.trajectory);
    auto cut=run(100,2);
    CHECK(!cut.permission.move && !cut.trajectory && cut.permission.grant==3);
    if (corrupt) {
        CHECK(cut.permission.phase==Phase::Fault && cut.permission.reason=="invalid_lp_timeout");
        return;
    }
    CHECK(cut.permission.phase==Phase::Stopping && cut.holds.size()==1);
    CHECK(cut.holds[0].risk==Risk::Recoverable && cut.holds[0].why=="lp_worker_timeout");
    for (Millis t=150;t<=350;t+=50) {
        port.late=t>=300;
        auto red=run(t,3);
        CHECK(!red.permission.move && !red.trajectory && !red.motion && red.guard && red.guard->emergency);
        CHECK(red.permission.grant==3 && red.permission.reason=="red_intrusion" && port.calls==2);
        CHECK(red.event_results.size()==1 && !red.event_results[0].ok);
        CHECK(red.holds.size()==(port.late?2u:1u));
        if (port.late) {
            bool proof=false;
            for (const auto& i:red.holds)
                proof|=i.risk==Risk::Serious && i.why=="lp_generation_quarantined" && !i.cleared;
            CHECK(proof);
        }
    }
}
void arrival_priority() {
    // Advance a real execution instance to a goal-hold trajectory. Only the
    // measured pose and C1 feedback are supplied by this module test.
    Execution active;
    MapSnapshot map{1,1,{{"A",{}},{"B",{5,0,0}}},{{"static","A","B",{{},{5,0,0}},4.5,1.5,1.5,true,false,false}}};
    RouteRequest r{tag("nav",0),"A","B",{},{5,0,0}};
    r.header.expires_ms=300000;
    CHECK(active.prepare(map,r,v,0).ok);
    active.step(tick(0,1));
    CHECK(active.step(tick(50,1)).permission.move);
    Outcome d;
    for (int i=1;i<=228;++i) {
        auto cycle=tick(50+i*50,2);
        // Cruise for six seconds, then brake progressively to a point
        // inside the goal window. Do not teleport a moving ego to rest.
        const double left=i<208?(208-i)/88.:0.;
        cycle.input.ego.pose.x=i<=120?.03*i:4.920001-1.32*left*left;
        cycle.input.ego.speed=i<=120?.6:.6*left;
        d=active.step(cycle);
        if (!d.permission.move || !d.trajectory)
            throw std::runtime_error("arrival preparation "+std::to_string(i)+" "+d.permission.reason);
    }
    CHECK(d.trajectory->reason=="goal_hold");
    auto arrival=tick(11500,2);
    arrival.input.ego.pose.x=4.920001;
    arrival.input.receipt->stopped=arrival.input.receipt->at_goal=true;
    arrival.measured_stationary_ns=1000000000;
    auto complete=active;
    CHECK(complete.step(arrival).permission.phase==Phase::Arrived);
    for (const auto command:{Command::Cancel,Command::Pause}) {
        auto selected=active;
        auto request=arrival;
        request.input.events.push_back({tag("operator",11500),command,"at_finish"});
        auto out=selected.step(request);
        CHECK(!out.permission.move && !out.trajectory && !out.settled && out.event_results.size()==1 &&
              out.event_results.front().ok && out.permission.grant==3);
        CHECK(out.permission.phase==(command==Command::Cancel?Phase::Cancelling:Phase::Stopping));
        auto hold=tick(11550,3);
        hold.input.ego.pose.x=4.920001;
        hold.input.receipt->stopped=true;
        hold.measured_stationary_ns=1050000000;
        CHECK(selected.step(hold).permission.phase==
              (command==Command::Cancel?Phase::Cancelled:Phase::Held));
    }
    for (bool manual:{true,false}) {
        auto selected=active;
        auto request=arrival;
        request.action=OperatorMessage{tag("execution_monitor",11500),"interrupt",
                                      manual?"takeover":"emergency","session",manual?"":"button"};
        auto out=selected.step(request);
        CHECK(out.permission.phase==Phase::Stopping && !out.settled && !out.trajectory &&
              out.intervention && out.intervention->accepted && !out.permission.move);
    }
}
void stationary_switch() {
    Positioning sw;
    World w;
    w.permission={c,2,Phase::Running,true,"tracking"};
    RuleZone z;
    z.kind=RuleKind::Localization; z.id="entry"; z.target_mode="indoor";
    w.zones.push_back(z);
    auto sample=[&](Millis at) {
        w.now_ns=at*1000000;
        w.ego=tick(at,2).input.ego;
        w.control=StopEvidence{tag("c1",at-50),2,true,true};
        w.stop_requested=false;
        w.signals.clear();
        return PositionFix{tag("localization",at),at==50?"outdoor":"indoor",{},true};
    };
    auto first=sample(50);
    CHECK(sw.before(w,first,{}).ok);
    Constraints constraints;
    VisitStatus visit;
    visit.zone=z.id; visit.request="entry-1"; visit.visit=1; visit.inside=visit.complete=true;
    constraints.visits.push_back(visit);
    CHECK(sw.after(w,constraints).ok && sw.state().pending);
    auto fix=sample(100);
    ModeResult reply{{c,"localization",c.task,3,w.now_ns,w.now_ns+100000000},
                      *sw.state().pending,true,true,true,false,"indoor"};
    auto lost=sw;
    w.control->stopped=false;
    CHECK(!lost.before(w,fix,reply).ok && !lost.state().authorized);
    w.control->stopped=true;
    CHECK(sw.before(w,fix,reply).ok && w.stop_requested && sw.state().authorized);
    constraints.visits[0].granted=true;
    CHECK(sw.after(w,constraints).ok);
    auto next=sample(150);
    for (int mode=0;mode<4;++mode) {
        auto wrong=sw; auto bad=w;
        if (mode==0) bad.control.reset();
        if (mode==1) bad.control->stopped=false;
        if (mode==2) bad.control->grant=1;
        if (mode==3) bad.ego.speed=.02;
        CHECK(!wrong.before(bad,next,{}).ok && !wrong.state().authorized);
    }
    CHECK(sw.before(w,next,{}).ok && !w.stop_requested && sw.state().authorized);
    Positioning rolling;
    w.zones[0].moving_switch=true;
    first=sample(50);
    w.ego.speed=.75; w.control->stopped=false;
    CHECK(rolling.before(w,first,{}).ok && !rolling.state().authorized);
    CHECK(w.signals.size()==1 && w.signals.front().header.source=="localization_current" &&
          !w.signals.front().granted && !w.signals.front().visit && w.signals.front().request.empty());
    auto spoof=w; spoof.zones.clear();
    Positioning forged;
    CHECK(!forged.before(spoof,{},{}).ok && spoof.localization_invalid);
    constraints.visits[0].complete=constraints.visits[0].granted=false;
    CHECK(rolling.after(w,constraints).ok && rolling.state().pending);
    fix=sample(100); fix.mode="outdoor"; w.ego.speed=.75; w.control->stopped=false;
    CHECK(rolling.before(w,fix,{}).ok && !rolling.state().authorized && !w.stop_requested);
    CHECK(w.signals.size()==1 && w.signals.front().visit==1 &&
          w.signals.front().request==visit.request && !w.signals.front().granted);
    CHECK(rolling.after(w,constraints).ok);
    next=sample(150); w.ego.speed=.75; w.control->stopped=false;
    reply.request=*rolling.state().pending;
    reply.origin.sequence=next.header.sequence;
    reply.origin.source_ns=w.now_ns;
    CHECK(rolling.before(w,next,reply).ok && rolling.state().authorized && !w.stop_requested);
    CHECK(w.signals.size()==1 && w.signals.front().granted &&
          w.signals.front().header.source=="localization");
}
}
int main() {
    deployed_feedback();
    speed_change();
    independent_guard_on_timeout(false);
    independent_guard_on_timeout(true);
    stationary_switch();
    arrival_priority();
    {
        Execution handover;
        CHECK(prepare(handover).ok);
        handover.step(tick(0,1));
        auto rolling_tick=[](Millis at,Revision grant) {
            auto x=tick(at,grant);
            x.fix=PositionFix{tag("localization",at),"outdoor",{},true};
            RuleZone zone;
            zone.id="in"; zone.kind=RuleKind::Localization; zone.first_s=0.; zone.last_s=25.;
            zone.target_mode="indoor"; zone.moving_switch=true;
            x.scene.zones.push_back(zone);
            return x;
        };
        const auto entering=handover.step(rolling_tick(50,1));
        CHECK(entering.permission.move && entering.positioning && entering.positioning->pending);
        const auto waiting=handover.step(rolling_tick(100,2));
        CHECK(!waiting.permission.move && !waiting.trajectory && waiting.permission.grant==3 &&
              waiting.permission.phase==Phase::Stopping && waiting.positioning->pending);
        auto attempt=rolling_tick(150,3);
        attempt.input.events.push_back({tag("supervisor",150),Command::Resume,"position_handover"});
        const auto denied=handover.step(attempt);
        CHECK(!denied.permission.move && !denied.trajectory && denied.event_results.size()==1 &&
              !denied.event_results.front().ok);
    }
    Execution e;
    auto ok=prepare(e); if (!ok.ok) throw std::runtime_error(ok.reason);
    CHECK(e.route() && !prepare(e).ok);
    auto startup=e;
    auto rolling=tick(0,1); rolling.input.ego.speed=.01;
    CHECK(startup.step(rolling).permission.reason=="initial_motion_not_authorized");
    auto first=e.step(tick(0,1));
    CHECK(!first.permission.move && !first.trajectory);
    auto d=e.step(tick(50,1));
    if (!d.validation.ok) throw std::runtime_error(d.validation.reason);
    CHECK(d.permission.move && d.permission.grant==2 && d.trajectory && d.rules && d.motion && d.guard);
    CHECK(d.motion->accepted && d.commit==1 && !d.settled);
    auto copy=e;
    auto stale=tick(100,1);
    CHECK(copy.step(stale).permission.phase==Phase::Fault);
    copy=e;
    auto jump=tick(100,2); jump.input.ego.pose.x=8.;
    CHECK(copy.step(jump).permission.reason=="route_progress_jump");
    copy=e; auto invalid=tick(100,2); invalid.input.observations.complete=false;
    auto loss=copy.step(invalid);
    CHECK(!loss.trajectory && loss.outage && !loss.permission.move && loss.permission.grant==3);
    for (int i=150;i<=2750;i+=50) {
        auto x=tick(i,3);
        x.input.observations.complete=i>=2250;
        if (i>=1050) {x.input.receipt->stopped=true; x.measured_stationary_ns=(i-50)*1000000LL;}
        if (i==2650) x.input.events={{tag("supervisor",i),Command::Resume,"input_loss"}};
        auto y=copy.step(x);
        CHECK(!y.permission.move && !y.trajectory && y.outage);
        if (i==2650) CHECK(!y.event_results.at(0).ok);
        if (i>=2150) CHECK(y.outage->locked);
    }
    // A serious outage is never released by a normal resume, a stale
    // session, an unsafe environment or a new plan that was not validated.
    const auto stopped_tick=[](int i) {
        auto k=tick(i,3);
        k.input.receipt->stopped=true;
        k.measured_stationary_ns=(i-50)*1000000LL;
        k.fix=PositionFix{tag("localization",i),"outdoor",{},true};
        return k;
    };
    const std::string session="order/input/perception/100";
    for (int mode=0;mode<7;++mode) {
        auto trial=copy;
        auto x=stopped_tick(2800);
        x.action=OperatorMessage{tag("operator",2800),"decision","confirm",session,""};
        if (mode==1) x.action->session+="stale";
        if (mode==2) x.fix.reset();
        if (mode==3) x.measured_stationary_ns=100;
        if (mode==4) x.scene.stop_requested=true;
        if (mode==5) x.action->header.source="execution_monitor";
        if (mode==6) x.input.events={{tag("operator",2800),Command::Pause,"independent"}};
        const auto y=trial.step(x);
        if (mode==3) {
            CHECK(y.permission.phase==Phase::Fault && y.permission.reason=="inconsistent_stop_evidence" &&
                  !y.permission.move && !y.trajectory && !y.intervention && y.outage && y.outage->locked);
            continue;
        }
        if (!y.intervention || y.intervention->accepted!=(mode==0))
            throw std::runtime_error("outage mode "+std::to_string(mode)+": "+y.permission.reason+
                                     " "+(y.intervention?y.intervention->reason:"no_reply"));
        if (!mode) {
            CHECK(y.trajectory && y.permission.move && y.permission.grant==4 &&
                  y.outage && y.outage->released && y.validation.ok && y.pauses.empty());
            const auto z=trial.step(x);
            CHECK(!z.permission.move && !z.trajectory);
        } else CHECK(!y.permission.move && !y.trajectory && y.outage && y.outage->locked);
    }
    {
        auto button=e;
        auto r=tick(100,2);
        r.action=OperatorMessage{tag("execution_monitor",100),"button-A","emergency","button-A","实体急停"};
        r.button=ButtonSample{tag("simulated_button",100),"button-A",true};
        auto event=button.step(r);
        CHECK(event.intervention && event.intervention->accepted && !event.permission.move);
        for (int i=150;i<=1100;i+=50) {
            auto x=tick(i,3);
            x.button=ButtonSample{tag("simulated_button",i),"button-A",true};
            if (i>=1050) {x.input.receipt->stopped=true;x.measured_stationary_ns=(i-50)*1000000LL;}
            if (i==1100) x.action=OperatorMessage{tag("operator",i),"early","reset","button-A",""};
            auto y=button.step(x);
            CHECK(!y.permission.move && !y.trajectory && !y.holds.at(0).cleared);
            if (i==1100) CHECK(y.intervention && !y.intervention->accepted);
        }
        auto release=stopped_tick(1150);
        release.button=ButtonSample{tag("simulated_button",1150),"button-A",false};
        release.action=OperatorMessage{tag("operator",1150),"simultaneous","reset","button-A",""};
        auto released=button.step(release);
        CHECK(released.intervention && !released.intervention->accepted &&
              released.holds.at(0).cleared && !released.permission.move && !released.trajectory);
        for (int mode=0;mode<10;++mode) {
            auto trial=button;
            auto x=stopped_tick(1200);
            x.button=ButtonSample{tag("simulated_button",1200),"button-A",false};
            x.action=OperatorMessage{tag("operator",1200),"manual","reset","button-A",""};
            if (mode==1) x.action->session="button-B";
            if (mode==2) x.action->action="resume";
            if (mode==3) x.action->action="confirm";
            if (mode==4) x.action->id="early";
            if (mode==5) x.button->pressed=true;
            if (mode==6) x.button.reset();
            if (mode==7) x.button->header.source="operator";
            if (mode==8) x.fix.reset();
            if (mode==9) x.scene.stop_requested=true;
            auto y=trial.step(x);
            if (!mode) {
                if (!y.intervention || !y.intervention->accepted)
                    throw std::runtime_error("button recheck: "+y.permission.reason+
                                             " "+(y.intervention?y.intervention->reason:"no_reply"));
                CHECK(y.intervention && y.intervention->accepted && y.permission.move && y.permission.grant==4 &&
                      y.holds.empty() && y.pauses.empty() && y.trajectory && y.validation.ok);
            } else {
                CHECK(!y.permission.move && !y.trajectory && y.holds.size()==1);
                CHECK(!y.intervention || !y.intervention->accepted);
            }
        }
    }
    copy=e;
    for (int i=100;i<=1550;i+=50) {
        auto x=tick(i,i==100?2:3);
        x.input.observations.complete=i>=1050;
        if (i>=1050) {x.input.receipt->stopped=true; x.measured_stationary_ns=(i-50)*1000000LL;}
        auto y=copy.step(x);
        CHECK(y.outage && !y.outage->locked && y.permission.move==(i==1550));
        if (i==1550) CHECK(y.trajectory && y.outage->released && y.permission.grant==4);
    }
    for (bool manual:{false,true}) {
        copy=e;
        auto r=tick(100,2);
        r.action=OperatorMessage{tag("execution_monitor",100),"a",manual?"takeover":"emergency",
                                 "active",manual?"":"button"};
        auto y=copy.step(r);
        CHECK(y.intervention && y.intervention->accepted && y.permission.grant==3 && !y.permission.move);
        CHECK(manual ? bool(y.manual) : y.holds.size()==1);
        for (int i=150;i<=1050;i+=50) {
            auto k=tick(i,3);
            if (i>=1050) {k.input.receipt->stopped=true;k.measured_stationary_ns=1000000000;}
            CHECK(!copy.step(k).permission.move);
        }
        const auto held=[](int i){
            auto k=tick(i,3);
            k.input.receipt->stopped=true;k.measured_stationary_ns=(i-50)*1000000LL;
            return k;
        };
        auto a=held(1100);a.action=OperatorMessage{tag("operator",1100),"b","choice","old","continue"};
        auto deny=copy.step(a);
        CHECK(!deny.permission.move && deny.intervention && !deny.intervention->accepted);
        a=held(1150);
        if (manual) {
            a.action=OperatorMessage{tag("execution_monitor",1150),"c","automatic","active",""};
            auto back=copy.step(a);
            CHECK(back.intervention && back.intervention->accepted && back.manual && back.manual->returned);
            auto delayed=copy;
            auto hold=held(1200);
            hold.action=OperatorMessage{tag("operator",1200),"h","choice","active","hold"};
            auto waiting=delayed.step(hold);
            CHECK(!waiting.permission.move && waiting.intervention->accepted &&
                  waiting.intervention->reason=="customer_held" && waiting.manual && waiting.manual->returned);
            auto wrong=held(1250);
            wrong.input.events={{tag("operator",1250),Command::Resume,"customer"}};
            auto refused=delayed.step(wrong);
            CHECK(!refused.permission.move && !refused.event_results.front().ok);
            auto request=held(1300);
            request.action=OperatorMessage{tag("operator",1300),"wrong","choice","old","continue"};
            CHECK(!delayed.step(request).intervention->accepted);
            request=held(1350);
            request.action=OperatorMessage{tag("operator",1350),"again","choice","active","continue"};
            CHECK(!delayed.step(request).intervention->accepted);
            request=held(1400);
            request.action=OperatorMessage{tag("operator",1400),"confirmed","choice","active","continue"};
            request.fix=PositionFix{tag("localization",1400),"outdoor",{},true};
            auto running=delayed.step(request);
            CHECK(running.permission.move && running.permission.grant==4 &&
                  running.intervention->relocalized && !running.manual && running.trajectory &&
                  running.trajectory->grant==4 && running.pauses.empty());
            a=held(1200);
            a.action=OperatorMessage{tag("operator",1200),"d","choice","active","continue"};
            CHECK(!copy.step(a).permission.move);
            a=held(1250);
            a.action=OperatorMessage{tag("operator",1250),"e","choice","active","continue"};
            a.fix=PositionFix{tag("localization",1250),"outdoor",{},true};
            auto confirmed=copy.step(a);
            CHECK(confirmed.permission.move && confirmed.permission.grant==4 &&
                   confirmed.intervention->relocalized && !confirmed.manual && confirmed.trajectory);
        } else {
            a.action=OperatorMessage{tag("operator",1150),"c","resume","active",""};
            auto locked=copy.step(a);
            CHECK(!locked.permission.move && locked.holds.size()==1 && !locked.intervention->accepted);
        }
    }
    auto pause=tick(100,2); pause.input.events={{tag("operator",100),Command::Pause,"pause"}};
    auto f=e.step(pause);
    if (f.permission.phase!=Phase::Stopping) throw std::runtime_error(f.permission.reason);
    CHECK(!f.permission.move && !f.trajectory && f.permission.grant==3);
    for (int i=150;i<=1000;i+=50) CHECK(e.step(tick(i,3)).permission.phase==Phase::Stopping);
    auto next=tick(1050,3); next.input.receipt->stopped=true; next.measured_stationary_ns=1000000000;
    auto false_stop=next; false_stop.input.ego.speed=.01;
    auto without_stop=e;
    CHECK(without_stop.step(false_stop).permission.reason=="inconsistent_stop_evidence");
    without_stop=e; false_stop=next; false_stop.measured_stationary_ns=1020000000;
    CHECK(without_stop.step(false_stop).permission.reason=="inconsistent_stop_evidence");
    CHECK(e.step(next).permission.phase==Phase::Held);
    auto play=tick(1100,3); play.input.receipt->stopped=true; play.measured_stationary_ns=1050000000;
    play.input.events={{tag("operator",1100),Command::Resume,"pause"}};
    auto go=e.step(play); if (!go.permission.move) throw std::runtime_error(go.permission.reason);
    CHECK(go.permission.grant==4 && go.trajectory);
    auto departure=tick(1150,4); departure.input.receipt->stopped=true;
    departure.measured_stationary_ns=1100000000;
    departure.input.ego.speed=.0108;
    auto moved=e.step(departure);
    CHECK(moved.permission.move && moved.trajectory && moved.validation.ok);
    auto forged=tick(1200,4); forged.input.receipt->stopped=true;
    forged.measured_stationary_ns=1150000000;
    CHECK(e.step(forged).permission.reason=="inconsistent_stop_evidence");
}
