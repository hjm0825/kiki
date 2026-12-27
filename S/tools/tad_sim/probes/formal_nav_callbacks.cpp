// 仅保留回调读取的点坐标和三个暂停状态。日志及状态发布接入空接收端。
#include <iostream>
#include <memory>
#define LOG(level) if (false) std::cerr
#define RCLCPP_INFO(...) ((void)0)
namespace geometry_msgs::msg {
struct PointStamped {
    using SharedPtr = std::shared_ptr<PointStamped>;
    struct { double x,y,z; } point;
};
}
using Message = geometry_msgs::msg::PointStamped;
struct MoveBase {
    bool bs_pause_=false, locate_pause_=false, ispause_=false;
    struct State { int run_state=0; } vehicle_state_;
    struct Sink { void publish(const State&) {} } sink;
    Sink* robot_state_pub_=&sink;
    void pause_cb(const Message::SharedPtr);
    void uipause_cb(const Message::SharedPtr);
    void uicontinue_cb(const Message::SharedPtr);
};
#include "callbacks.inc"
int main() {
    MoveBase receiver;
    auto msg=std::make_shared<Message>();
    char op;
    while(std::cin>>op>>msg->point.x>>msg->point.y>>msg->point.z) {
        if(op=='b') receiver.pause_cb(msg);
        else if(op=='p') receiver.uipause_cb(msg);
        else if(op=='c') receiver.uicontinue_cb(msg);
        else return 2;
        std::cout<<receiver.bs_pause_<<receiver.locate_pause_<<receiver.ispause_<<'\n';
    }
}
