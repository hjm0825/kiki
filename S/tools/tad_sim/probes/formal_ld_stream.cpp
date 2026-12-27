// 从随包源码提取 InputFresh，时间对象使用实际 rclcpp 类型。无节点和通信。
#include "rclcpp/time.hpp"
#include "rclcpp/duration.hpp"
#include "input_fresh.inc"
#include "local_decision/dynamic_decision_interface.hpp"
#include <iostream>
#include <stdexcept>

int main() {
  using namespace local_decision;
  int duration;
  while (std::cin >> duration) {
    DynamicDecisionInterfaceConfig cfg;
    cfg.enabled = true;
    cfg.perception_timeout = 0.5;
    cfg.algorithm.prediction_dt = 0.1;
    DynamicDecisionInterface engine{cfg};
    DynamicDecisionRawInput raw;
    raw.vehicle_state.vehicle_length = 2.;
    raw.vehicle_state.vehicle_width = 1.2;
    raw.vehicle_state.velocity = 1.;
    raw.vehicle_state.gear = GearType::DRIVE;
    raw.vehicle_state_fresh = raw.trajectory.fresh = true;
    raw.trajectory.run_direction = dynamic_decision::RunDirection::FORWARD;
    for (int i = 0; i <= 30; ++i)
      raw.trajectory.points.push_back({double(i), 0., 1.});
    DynamicDecisionObjectInput obj;
    obj.id = "fixed";
    obj.x = 3.;
    obj.y = 0.;
    obj.length = 2.;
    obj.width = 1.;
    rclcpp::Time recv(int64_t{0}, RCL_ROS_TIME);
    for (int ms = 0; ms <= 6500; ms += 50) {
      const rclcpp::Time now(int64_t{1000+ms} * 1000000, RCL_ROS_TIME);
      raw.trajectory.stamp_ns = now.nanoseconds();
      if (ms < 500 || (duration >= 0 && ms >= 500 + duration)) {
        recv = now;
        raw.perception_received = true;
        raw.perception.stamp_ns = recv.nanoseconds();
        raw.perception.objects.clear();
        if (ms < 500) raw.perception.objects.push_back(obj);
      }
      raw.perception_age_s = (now-recv).seconds();
      raw.perception.fresh = InputFresh(raw.perception_received,recv,now,cfg.perception_timeout);
      BehaviorDecision decision;
      dynamic_decision::DynamicDecisionOutput out;
      std::string error;
      const bool ok = engine.Run(raw,ms/50+1,&decision,&out,&error,nullptr,nullptr);
      if (ok && !out.valid) throw std::runtime_error("invalid LD output");
      std::cout << duration << ' ' << ms << ' ' << (now-recv).nanoseconds()/1000000
                << ' ' << raw.perception.objects.size() << ' ' << raw.perception.fresh
                << ' ' << ok << ' ' << (ok ? out.reason : error) << '\n';
    }
  }
}
