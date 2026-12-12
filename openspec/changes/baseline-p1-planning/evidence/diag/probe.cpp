#include <iostream>
using namespace et7_diagnostics;
const std::string id = "move_base";
auto start() {
    rclcpp::Node node;
    return Source::create(node,id,{});
}
auto snapshot(uint64_t delta=0) {
    clock_ns+=delta;
    return snapshots(*state).at(0);
}
void check(std::string name, std::string expected, std::string actual) {
    std::cout << name << '\t' << expected << '\t' << actual << std::endl;
}
std::string n(uint64_t value) {return std::to_string(value);}
int main() {
    auto source=start();
    Work cycle(source,id,"CONTROL_CYCLE",0,true,1.5);
    auto h=snapshot(500000000);
    check("heartbeat_without_completion","UNKNOWN/1/0",h.health+"/"+n(h.snapshot_sequence)+"/"+n(h.work_completed_sequence));
    cycle.complete("DEGRADED","DEPENDENCY_TIMEOUT","MB","9","timeout",{{"elapsed_ms","500"}},false,"planning_response");
    snapshot();
    h=snapshot();
    check("planning_timeout","DEGRADED/DEPENDENCY_TIMEOUT/3/1/0",h.health+"/"+h.request_result+"/"+n(h.snapshot_sequence)+"/"+n(h.work_completed_sequence)+"/"+n(h.output_sequence));
    auto a=h.issues.at(0), b=h.issues.at(1);
    check("active_and_completed","MB/9/1/0/source/elapsed_ms/500",a.code_namespace+"/"+a.code+"/"+n(a.active)+"/"+n(b.active)+"/"+b.evidence_keys.back()+"/"+b.evidence_values.back());
    Work(source,id,"OTHER",1).complete("OK","other");
    h=snapshot();
    check("unrelated_success","DEGRADED/1",h.health+"/"+n(h.issues.at(0).active));
    Work(source,id,"CONTROL_CYCLE",1).complete("OK","CYCLE_COMPLETED","","","",{},true,"planning_response");
    h=snapshot();
    check("rechecked","UNKNOWN/recovered_monotonic_ns/1",h.health+"/"+h.issues.at(1).evidence_keys.back()+"/"+n(h.output_sequence));
    snapshot(1000000000);
    check("two_seconds_three_samples","UNKNOWN",snapshot(1000000000).health);
    check("two_seconds_four_samples","OK",snapshot().health);
    check("gap_equal_limit","OK",snapshot(1500000000).health);
    check("gap_above_limit","UNKNOWN",snapshot(1500000001).health);
    snapshot(500000000);
    snapshot(500000000);
    check("four_samples_before_two_seconds","UNKNOWN",snapshot(999999999).health);
    check("four_plus_samples_at_two_seconds","OK",snapshot(1).health);
    auto &m=state->modules.at(id);
    Work(source,id,"cycle",1).complete("OK","done");
    m.cyclic_budget=1000000000;
    h=snapshot(1000000000);
    check("cyclic_equal_budget","OK",h.health);
    auto late=snapshot(1);
    check("heartbeat_without_progress","FAULT/1/0/WORK_PROGRESS_STALE",late.health+"/"+n(late.snapshot_sequence-h.snapshot_sequence)+"/"+n(late.work_completed_sequence-h.work_completed_sequence)+"/"+late.issues.at(0).code);
    Work(source,id,"cycle",1).complete("OK","done");
    check("completion_restarts_window","UNKNOWN",snapshot().health);
    m.cyclic_budget=0;
    Work call(source,id,"first",0.5,true,1);
    check("stage_equal_budget","0",n(snapshot(500000000).issues.at(0).active));
    h=snapshot(1);
    check("stage_above_budget","FAULT/move_base/call/6",h.health+"/"+h.issues.at(0).scope);
    call.phase("second",1);
    h=snapshot(499999999);
    check("stage_progress_whole_budget_equal","UNKNOWN/second",h.health+"/"+h.work_phase);
    h=snapshot(1);
    check("stage_progress_whole_budget_exceeded","FAULT/move_base/whole_call/6",h.health+"/"+h.issues.at(0).scope);
    call.complete("OK","done");
    check("overrun_history","WORK_BUDGET_EXCEEDED",m.history.at(m.history.size()-2).code);
    source=start();
    auto &d=state->modules.at(id);
    source->condition(id,"input",false,"HEALTH","INPUT_OBSERVATION_UNAVAILABLE","missing");
    source->condition(id,"input",false,"HEALTH","INPUT_OBSERVATION_UNAVAILABLE","again");
    check("dedup","1/0",n(state->event_sequence)+"/"+n(d.history.size()));
    Work(source,id,"cycle",1).complete("OK","done");
    check("unassessed_input","UNKNOWN",snapshot().health);
    source->condition(id,"input",false,"HEALTH","X","bad",{},2);
    h=snapshot();
    check("replace_fault","FAULT/superseded_monotonic_ns",h.health+"/"+d.history.at(0).evidence_keys.back());
    for(int i=0;i<255;i++) retain(d,Issue{});
    check("history_full","FAULT",snapshot().health);
    retain(d,Issue{});
    h=snapshot();
    check("history_loss","UNKNOWN/256/1/1",h.health+"/"+n(d.history.size())+"/"+n(d.losses)+"/"+n(h.limitations.size()));
    source=start();
    for(int i=0;i<17;++i) Work(source,id,n(i),1).complete("OK","done");
    auto &cache=state->modules.at(id);
    check("phase_cache_loss","UNKNOWN/16/1",snapshot().health+"/"+n(cache.completed_phases.size())+"/"+n(cache.completed_evidence_losses));
    source=start();
    Work(source,id,"broken",-1);
    check("invalid_budget","1/UNKNOWN",n(state->broken)+"/"+snapshot().health);
    source=start();
    try {Work w(source,id,"throw",1); throw 1;}
    catch(int) {
        h=snapshot();
        check("exception_propagates","FAULT/EXCEPTION_PROPAGATING", h.health+"/"+h.request_result);
    }
}
