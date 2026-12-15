#include <fstream>
#include <thread>
#include <nlohmann/json.hpp>

using J = nlohmann::json;
void set_clock(rclcpp::Node &node, int64_t ms) {
  auto clock = node.get_clock()->get_clock_handle();
  if (rcl_set_ros_time_override(clock, ms * 1000000LL) != RCL_RET_OK ||
      node.now().nanoseconds() != ms * 1000000LL) throw std::runtime_error("clock");
}
template<class Msg>
auto receiver(rclcpp::Node &node, const std::shared_ptr<rclcpp::Publisher<Msg>> &pub) {
  auto sub = node.create_subscription<Msg>(pub->get_topic_name(), 10,
      [](const typename Msg::SharedPtr){});
  for (int i=0; i<200 && !sub->get_publisher_count(); i++)
    std::this_thread::sleep_for(std::chrono::milliseconds(5));
  if (!sub->get_publisher_count()) throw std::runtime_error(pub->get_topic_name());
  return sub;
}
template<class Msg>
bool poll_msg(const std::shared_ptr<rclcpp::Subscription<Msg>> &sub, Msg &msg, int wait_ms=1000) {
  rclcpp::MessageInfo info;
  for (int i=0; i<wait_ms; ++i) {
    if (sub->take(msg, info)) return true;
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
  }
  return false;
}
