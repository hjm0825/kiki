// 真实 ROS CDR 解码和随包 LD 目标转换。仅取转换段，不启动节点或写缓存。
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <rclcpp/serialized_message.hpp>
#include <rclcpp/serialization.hpp>
#include <perception_fuse_msgs/msg/detected_object_array.hpp>
#include "local_decision/dynamic_decision_interface.hpp"
using Array = perception_fuse_msgs::msg::DetectedObjectArray;
namespace local_decision {
#include "stamp.inc"
DynamicDecisionPerceptionInput convert(const Array::ConstSharedPtr msg) {
#include "convert.inc"
    return converted;
}
}
int main(int argc, char **argv) {
    rclcpp::Serialization<Array> serial;
    std::cout << std::setprecision(17);
    for (int i=1; i<argc; ++i) {
        std::ifstream stream(argv[i],std::ios::binary);
        std::string data((std::istreambuf_iterator<char>(stream)), {});
        if (data.empty()) return 2;
        rclcpp::SerializedMessage buffer(data.size());
        auto &raw=buffer.get_rcl_serialized_message();
        std::memcpy(raw.buffer,data.data(),data.size());
        raw.buffer_length=data.size();
        auto message=std::make_shared<Array>();
        serial.deserialize_message(&buffer,message.get());
        auto converted=local_decision::convert(message);
        if (converted.objects.empty()) return 3;
        for (const auto &v:converted.objects) {
            std::cout<<converted.stamp_ns<<" "<<converted.frame_id<<" "<<v.id<<" "<<v.x<<" "<<v.y
                     <<" "<<v.length<<" "<<v.width;
            for (auto &p:v.predicted_trajectory) std::cout<<" "<<p.x<<" "<<p.y;
            std::cout<<"\n";
        }
    }
}
