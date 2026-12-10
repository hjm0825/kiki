// Actual diagnostic wrapper and Source over DDS; no MoveBase action or CARLA.
#include "move_base/diagnostic_work_budget.hpp"
#include <module_diagnostics/msg/module_health.hpp>
#include <chrono>
#include <future>
#include <iostream>
#include <stdexcept>
#include <thread>

using Health=module_diagnostics::msg::ModuleHealth;
using namespace std::chrono_literals;
namespace diag=move_base_diagnostics;
static void require(bool value,const char * text) {if (!value) throw std::runtime_error(text);}
int main(int argc,char ** argv) {
  rclcpp::init(argc,argv);
  auto node=std::make_shared<rclcpp::Node>("et7_actual_wait_wrapper_test");
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node);
  std::vector<Health> samples;
  auto subscription=node->create_subscription<Health>("/diagnostics/module_health",100,
    [&](Health::ConstSharedPtr m) {samples.push_back(*m);});
  auto source=et7_diagnostics::Source::create(*node,"move_base",{{"move_base",0.0}});
  unsigned calls=0;
  try {
    require(bool(source),"source creation");
    et7_diagnostics::Work ready(source,"move_base","INITIALIZATION",2.0);
    ready.complete("OK","READY");
    et7_diagnostics::Work parent(source,"move_base","TASK_EXECUTION",diag::local_seconds);
    std::promise<int> pending;
    auto future=pending.get_future();
    const auto start=std::chrono::steady_clock::now();
    auto original=diag::wait(&parent,"TEST_ORIGINAL_SERVICE_RESPONSE",diag::response_seconds,[&] {
      ++calls;
      return future.wait_for(10s); // Exact original response wait; no invented success.
    });
    require(original==std::future_status::timeout && calls==1,"original timeout/result changed");
    require(std::chrono::steady_clock::now()-start>=10s,"original wait shortened");
    executor.spin_some();
    bool observed_response=false;
    for (const auto & m:samples) {
      for (size_t i=0;i<m.evidence_keys.size();++i)
        if (m.evidence_keys[i]=="call/2/stage_budget_ns" && m.evidence_values[i]=="10500000000") observed_response=true;
      for (const auto & issue:m.issues)
        require(issue.code!="WORK_PROGRESS_STALE" && issue.code!="WORK_BUDGET_EXCEEDED","legal response wait became work fault");
    }
    require(observed_response,"no real response stage DDS evidence");
    try {
      diag::wait(&parent,"TEST_TF_EXCEPTION",diag::discovery_seconds,[&]() -> bool {
        ++calls; throw std::runtime_error("original TF failure");
      });
      throw std::runtime_error("original exception swallowed");
    } catch (const std::runtime_error & e) {
      require(std::string(e.what())=="original TF failure","original exception changed");
    }
    auto until=std::chrono::steady_clock::now()+1500ms;
    bool restored=false;
    while (std::chrono::steady_clock::now()<until && !restored) {
      executor.spin_some();
      if (!samples.empty()) {
        const auto & m=samples.back();
        for (size_t i=0;i<m.evidence_keys.size();++i)
          if (m.evidence_keys[i]=="call/2/stage_budget_ns" && m.evidence_values[i]=="2000000000") restored=true;
      }
      std::this_thread::sleep_for(5ms);
    }
    require(restored,"exception did not restore local stage budget");
    // Exercise the same per-iteration .5s gate used in the20/50 original loops.
    for (unsigned i=0;i<70;++i) {
      diag::phase(&parent,i<20 ? "LEGAL_REPLAN_STOP_LOOP" : "LEGAL_PLAN_RETRY_LOOP",diag::loop_seconds);
      std::this_thread::sleep_for(100ms); executor.spin_some();
    }
    parent.phase("TASK_EXECUTION",diag::local_seconds);
    parent.complete("OK","ORIGINAL_TIMEOUT_HANDLED");
    std::this_thread::sleep_for(550ms);executor.spin_some();
    for (const auto & m:samples) for (const auto & issue:m.issues)
      require(issue.code!="WORK_PROGRESS_STALE" && issue.code!="WORK_BUDGET_EXCEEDED","progressing legal loop became work fault");
    require(diag::wait(nullptr,"NO_OBSERVER",diag::response_seconds,[&] {++calls;return 17;})==17,
            "null observer changed original return");
    require(calls==3,"operation executed more than once");
    std::cout<<"PASS_ACTUAL_WAIT_WRAPPER original10sTimeout unchanged; exception unchanged;70loopSteps;DDSsamples="<<samples.size()<<std::endl;
  } catch (const std::exception & e) {
    std::cerr<<e.what()<<std::endl;source.reset();executor.remove_node(node);rclcpp::shutdown();return 1;
  }
  source.reset();executor.remove_node(node);rclcpp::shutdown();return 0;
}
