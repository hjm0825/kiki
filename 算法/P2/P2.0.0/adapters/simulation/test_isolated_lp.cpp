// Linux-only adapter tests. All business input is fixture data. The worker,
// CLOCK_MONOTONIC cutoff, IPC, process exit and late results are real.
#include "isolated_lp.hpp"
#include "lp_message.hpp"
#include "../../core/ld/product_fixture.hpp"
#include <check.hpp>
#include <cerrno>
#include <iostream>
#include <time.h>
#include <unistd.h>

using namespace product_fixture;
using namespace p2::simulation;
namespace {
SceneTime read_clock() {
    timespec ts{};
    CHECK(::clock_gettime(CLOCK_MONOTONIC,&ts)==0);
    return ts.tv_sec*1000000000LL+ts.tv_nsec;
}
void until(SceneTime at) {
    timespec ts{static_cast<time_t>(at/1000000000LL),static_cast<long>(at%1000000000LL)};
    int status;
    do status=::clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&ts,nullptr);
    while (status==EINTR);
    CHECK(!status);
}
template<class F>
void rejects(F action,const std::string& why) {
    try {action();}
    catch (const std::exception& error) {
        CHECK(std::string(error.what())==why);
        return;
    }
    throw std::runtime_error("expected rejection: "+why);
}
void advance(World& w) {
    w.control=StopEvidence{header(w,"c1"),w.permission.grant,true,false};
    tick(w);
    w.ego.pose.x+=w.ego.speed*.05;
}
struct Fixture {
    World w{make()};
    Rules rules;
    IsolatedLP port;
    explicit Fixture(bool trial=true,bool restart=false) {
        w.ego.speed=1.2;
        if (trial) port.initialize(w.permission.context,1,restart,true);
        else port.initialize(w.permission.context,1,restart);
        port.prepare(0,false);
    }
    void normal() {
        auto limits=rules.evaluate(w);
        CHECK(limits.valid && !limits.stop);
        auto plan=port.evaluate(w,limits);
        CHECK(plan.accepted && plan.result==PlanStatus::Success && !plan.request_stop);
        CHECK(!plan.trajectory.points.empty() && plan.trajectory.points.front().speed>0.);
        CHECK(plan.trajectory.header.sequence==w.ego.header.sequence);
        CHECK(plan.trajectory.grant==w.permission.grant);
        advance(w);
    }
};

void installation_checks() {
    const std::string sha=executable_sha256();
    const std::string params(64,'a');
    nlohmann::json base={{"planner",{{"registration","P2Product_Planning"},{"version","P2.0.0"},
                         {"build_sha256",sha},{"parameters_sha256",params}}},
                         {"controller",{{"registration","C1_Control"},{"version","C1.0.0"},
                         {"build_sha256",std::string(64,'b')},{"parameters_sha256",params}}},
                         {"speed","envelope.v1"}};
    auto deployment=install(base,"test");
    CHECK(registration(deployment)==base);
    auto changed=base;
    changed["planner"]["build_sha256"]=std::string(64,'f');
    rejects([&]{install(changed,"test");},"planner_executable_changed");
    changed=base; changed["speed"]="speed.unknown";
    rejects([&]{install(changed,"test");},"speed_not_installed");
    changed=base; changed["controller"]["registration"]="C1Product_Control";
    rejects([&]{install(changed,"test");},"invalid_package_identity");
    changed=base; changed["speed"]="envelope.capped.v1";
    auto other=install(changed,"test");
    CHECK(other.selected.id!=deployment.selected.id &&
          other.selected.parameters_sha256!=deployment.selected.parameters_sha256 &&
          other.native.path.id==deployment.native.path.id &&
          other.native.behavior.id==deployment.native.behavior.id);
    changed=base;
    changed["planner"]["registration"]="P2_Planning";
    rejects([&]{install(changed,"test");},"invalid_package_identity");
    changed=base;
    changed["controller"]["version"]="C2.0.0";
    rejects([&]{install(changed,"test");},"invalid_package_identity");
    changed=base;
    changed["resume_minimum_m"]=12.;
    rejects([&]{install(changed,"test");},"unsupported_resume_strategy");
    changed["resume_minimum_m"]=80.;
    auto challenge=install(changed,"test");
    CHECK(registration(challenge)==changed && challenge.resume_speed &&
          challenge.resume_speed->id==other.selected.id &&
          challenge.resume_speed->parameters_sha256!=other.selected.parameters_sha256);
    changed["resume_minimum_m"]=0.;
    auto allowed=install(changed,"test");
    CHECK(registration(allowed)==changed && allowed.resume_speed &&
          allowed.resume_speed->parameters_sha256==other.selected.parameters_sha256 &&
          allowed.native.path.parameters_sha256==challenge.native.path.parameters_sha256);
    changed["speed"]="envelope.capped.v1";
    rejects([&]{install(changed,"test");},"unsupported_resume_strategy");
    auto w=make();
    auto actual=install(base,w.permission.context.task);
    Installed binding(actual);
    Outcome solved;
    solved.permission=w.permission;
    solved.permission.move=true;
    solved.permission.grant=2;
    solved.validation.ok=true;
    auto& trace=solved.composition.emplace();
    trace.context=w.permission.context;
    trace.active=RunningComposition{trace.context,actual.native,actual.process,"fixture-control",1,{}};
    trace.state=SwitchState::Continued;
    trace.grant=2;
    trace.status.ok=true;
    auto& feedback=solved.feedback.emplace();
    feedback.evaluated=true;
    feedback.status.evidence.ok=true;
    feedback.status.progress=Progress::VerifyGoal;
    nlohmann::json receipt;
    report(receipt,solved,&binding);
    CHECK(receipt.at("composition").at("active").at("grant")==2);
    solved.permission={trace.context,3,Phase::Arrived,false,"pose_and_stop_confirmed"};
    report(receipt,solved,&binding);
    const auto& finished=receipt.at("composition");
    CHECK(finished.at("attempt").at("grant")==2 && finished.at("active").is_null() &&
          finished.at("published")==false);
    solved.permission.move=true;
    report(receipt,solved,&binding);
    CHECK(receipt.at("composition").at("active").is_null());
    solved.trajectory.emplace();
    rejects([&]{report(receipt,solved,&binding);},"unattributed_trajectory");
    solved.permission.grant=2;
    ++solved.permission.context.route;
    rejects([&]{report(receipt,solved,&binding);},"unattributed_trajectory");
    IsolatedLP worker;
    worker.initialize(w.permission.context,1,false,false,&actual);
    CHECK(worker.endpoint() && worker.trace().at("planner_sha256")==sha &&
          worker.trace().at("worker_instance")!=actual.process &&
          worker.trace().at("last_active_instance")==0);
    worker.prepare(0,false);
    RunningComposition crossing{w.permission.context,actual.native,"prior-process",
                                "fixture-control",1,{}};
    rejects([&]{worker.compute(w,Rules{}.evaluate(w),crossing,
                {read_clock,read_clock()+100000000},true);},"lp_unverified_deployment");
    crossing.planner_instance=actual.process;
    crossing.actual.speed=other.selected;
    rejects([&]{worker.compute(w,Rules{}.evaluate(w),crossing,
                {read_clock,read_clock()+100000000},true);},"lp_unverified_deployment");
    crossing.actual.speed=actual.selected;
    crossing.actual.speed.parameters="{}";
    rejects([&]{worker.compute(w,Rules{}.evaluate(w),crossing,
                {read_clock,read_clock()+100000000},true);},"lp_unverified_deployment");
    IsolatedLP forbidden;
    rejects([&]{forbidden.initialize(w.permission.context,1,true,false,&challenge);},
            "lp_incompatible_resume");
    rejects([&]{forbidden.initialize(w.permission.context,1,false,true,&challenge);},
            "lp_incompatible_resume");
}
void unchanged(bool trial) {
    Fixture f(trial);
    for (int i=0;i<10;++i) {
        if (i) f.port.prepare(i*50,false);
        f.normal();
        auto h=f.port.trace();
        CHECK(h.at("generation")==1 && h.at("plans")==i+1 && h.at("reply_seq")==i+1);
        if (trial) CHECK(h.at("timeout").at("state")=="ready");
        else CHECK(!h.contains("timeout") && h.at("protocol")=="local-lp-v1");
    }
}

void exit_case(bool restart) {
    Fixture f(false,restart);
    f.normal();
    auto first=f.port.trace();
    f.port.prepare(50,true);
    auto lost=f.port.trace();
    CHECK(!f.port.available() && lost.at("exit_status")==75 && lost.at("exit_ms")==50);
    CHECK(lost.at("old_pid")==first.at("pid") && lost.at("old_start_ticks")==first.at("start_ticks"));
    for (int t=100;t<=1000;t+=50) {
        f.port.prepare(t,false);
        CHECK(!f.port.available());
    }
    f.port.prepare(1050,false);
    CHECK(f.port.available()==restart);
    if (restart) {
        auto next=f.port.trace();
        CHECK(next.at("generation")==2 && next.at("pid")!=first.at("pid"));
        CHECK(next.at("restart_ms")==1050 && next.at("plans")==0);
        auto v=make();
        tick(v,1050);
        v.permission.move=false; v.permission.phase=Phase::Held;
        ++v.permission.grant;
        stopped(v);
        Rules rules;
        auto result=f.port.evaluate(v,rules.evaluate(v));
        CHECK(result.accepted && result.state==MotionState::Holding && result.trajectory.behavior==Behavior::Stop);
        CHECK(f.port.trace().at("reply_seq")==v.ego.header.sequence);
    }
}

template<class F>
void bad_input(F change) {
    Fixture f;
    f.normal();
    f.port.prepare(50,false,true);
    auto c=f.rules.evaluate(f.w);
    change(f.w);
    rejects([&]{f.port.evaluate(f.w,c);},"lp_delay_precondition");
    auto h=f.port.trace();
    CHECK(h.at("plans")==1 && h.at("timeout").at("state")=="invalid" && !h.at("input_bytes").get<int>());
}

void scope() {
    IsolatedLP raw;
    rejects([&]{raw.initialize(make().permission.context,1,true,true);},"invalid_lp_reset");
    Fixture no(false);
    no.normal();
    rejects([&]{no.port.prepare(50,false,true);},"lp_delay_scope");
    no.port.prepare(50,false);
    no.normal();
    Fixture f;
    rejects([&]{f.port.prepare(50,false,true);},"lp_delay_scope");
    f.normal();
    rejects([&]{f.port.prepare(50,true,true);},"lp_incompatible_exit");
    rejects([&]{f.port.prepare(50,true);},"lp_incompatible_exit");
    rejects([&]{f.port.prepare(100,false,true);},"lp_unordered_tick");
    f.port.prepare(50,false,true);
    rejects([&]{f.port.prepare(100,false);},"lp_trial_unconfirmed");
    bad_input([](World& w){w.control.reset();});
    bad_input([](World& w){w.control->header.source="fake";});
    bad_input([](World& w){w.control->header.instance="other";});
    bad_input([](World& w){++w.control->header.version;});
    bad_input([](World& w){w.control->measured=false;});
    bad_input([](World& w){w.control->stopped=true;});
    bad_input([](World& w){++w.control->grant;});
    bad_input([](World& w){++w.route.header.context.route;});
    bad_input([](World& w){w.observations.header.instance="other";});
    bad_input([](World& w){++w.control->header.sequence;});
    bad_input([](World& w){w.control->header.expires_ms=50;});
    bad_input([](World& w){++w.control->header.context.epoch;});
    bad_input([](World& w){w.ego.speed=0.;});
    bad_input([](World& w){w.ego.measured=false;});
    bad_input([](World& w){++w.permission.grant;});
    bad_input([](World& w){w.permission.move=false;});
    bad_input([](World& w){w.stop_requested=true;});
    bad_input([](World& w){w.observations.complete=false;});
    Fixture occupied;
    occupied.normal();
    occupied.port.prepare(50,false,true);
    auto limits=occupied.rules.evaluate(occupied.w);
    occupied.w.observations.objects.push_back(fixture::Inputs{}.obstacle);
    rejects([&]{occupied.port.evaluate(occupied.w,limits);},"isolated_lp_invalid_message");
}

void real_deadline() {
    Fixture f;
    f.normal();
    auto previous=f.port.trace();
    f.port.prepare(50,false,true);
    CHECK(f.port.trace().at("timeout").at("state")=="armed");
    auto limits=f.rules.evaluate(f.w);
    auto started=read_clock();
    auto result=f.port.evaluate(f.w,limits);
    auto stopped_at=read_clock();
    CHECK(!result.accepted && result.result==PlanStatus::Timeout && result.request_stop);
    CHECK(result.reason=="lp_worker_timeout" && result.state==MotionState::Stopping);
    CHECK(result.trajectory.behavior==Behavior::Invalid && result.trajectory.points.empty() && result.timed.empty());
    CHECK(result.trajectory.grant==0 && result.source_ns==result.expires_ns);
    CHECK(stopped_at-started<32000000);
    auto pending=f.port.trace().at("timeout");
    CHECK(pending.at("state")=="pending" && pending.at("clock")=="CLOCK_MONOTONIC");
    CHECK(pending.at("pid")==previous.at("pid") && pending.at("parent")==::getpid());
    CHECK(pending.at("start_ticks")==previous.at("start_ticks") && pending.at("generation")==1);
    CHECK(pending.at("previous_expiry_ms")==100);
    CHECK(pending.at("at_ms")==50 && pending.at("seq")==2 && pending.at("grant")==f.w.permission.grant);
    CHECK(pending.at("task")==f.w.permission.context.task && pending.at("commit")==1);
    CHECK(pending.at("expirations")==1 && pending.at("checkpoint")==3 && pending.at("entry_bytes")>0);
    CHECK(pending.at("late_result").is_null() && pending.at("late_accepted").is_null());
    CHECK(pending.at("returned_ns")==0 && pending.at("discarded_ns")==0);
    auto stamp=[](const nlohmann::json& j,const char* key){return j.at(key).get<SceneTime>();};
    auto a=stamp(pending,"request_ns"),b=stamp(pending,"sent_ns"),c=stamp(pending,"entered_ns");
    auto d=stamp(pending,"entry_read_ns"),e=stamp(pending,"deadline_ns"),g=stamp(pending,"expired_ns");
    CHECK(started<=a && a<=b && b<=d && a<=c && c<=d && d<e && e<=g && g<=stopped_at);
    CHECK(e-a==16000000 && pending.at("budget_ns")==e-a && pending.at("delay_ns")==150000000);
    CHECK(f.port.available() && f.port.trace().at("plans")==1 && f.port.trace().at("reply_seq")==1);
    rejects([&]{f.port.evaluate(f.w,limits);},"lp_after_timeout");
    rejects([&]{f.port.prepare(100,false,true);},"lp_delay_scope");
    until(a+50000000);
    auto start_poll=read_clock();
    f.port.prepare(100,false);
    CHECK(read_clock()-start_poll<16000000 && f.port.trace().at("timeout")==pending);
    advance(f.w);
    f.w.observations.objects.push_back(fixture::Inputs{}.obstacle);
    rejects([&]{f.port.evaluate(f.w,limits);},"lp_after_timeout");
    f.port.prepare(150,false);
    until(c+170000000);
    f.port.prepare(200,false);
    auto late=f.port.trace().at("timeout");
    CHECK(late.at("state")=="discarded" && late.at("late_result")=="solver_timeout");
    CHECK(late.at("late_accepted")==false && late.at("late_points")==0 && late.at("late_bytes")>0);
    auto r=stamp(late,"resumed_ns"),s=stamp(late,"returned_ns"),u=stamp(late,"discarded_ns");
    CHECK(g<r && r>=c+150000000 && r<=s && s<=u && u<=read_clock());
    CHECK(f.port.trace().at("plans")==1 && f.port.trace().at("reply_seq")==1);
    f.port.prepare(250,false);
    CHECK(f.port.trace().at("timeout")==late);
    f.w.now_ns=250*scene_ms;
    rejects([&]{f.port.evaluate(f.w,limits);},"lp_after_timeout");
    std::cout<<"timeout "<<late.dump()<<"\n";
}
} // namespace

int main() {
    try {
        installation_checks();
        unchanged(false);
        unchanged(true);
        exit_case(false);
        exit_case(true);
        scope();
        real_deadline();
        std::cout<<"isolated_lp checks passed\n";
    } catch (const std::exception& error) {
        std::cerr<<error.what()<<"\n";
        return 1;
    }
}
