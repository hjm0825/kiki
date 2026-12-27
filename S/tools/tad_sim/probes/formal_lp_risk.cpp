#include <iostream>
#include <memory>
#include <iomanip>
#include <cstdint>
#define LOG(level) if (false) std::cerr
namespace std_msgs::msg {
template<class T> struct Message {using SharedPtr=std::shared_ptr<Message<T>>; T data;};
using UInt8=Message<uint8_t>;
using UInt16=Message<uint16_t>;
}
struct LocalPathPlanner {
    unsigned risk_first_=0, risk_second_=0, risk_=0;
    struct {int risk_level=0;} control_log;
    bool node_=false,e_stop_=false;
    void riskCallback(const std_msgs::msg::UInt8::SharedPtr);
    void riskAllCallback(const std_msgs::msg::UInt8::SharedPtr);
    void eStopCallback(const std_msgs::msg::UInt16::SharedPtr);
    void updateRiskLevel();
};
#include "risk.inc"
int main() {
    LocalPathPlanner lp;
    using namespace std_msgs::msg;
    auto first=std::make_shared<UInt8>(),second=std::make_shared<UInt8>();
    auto diag=std::make_shared<UInt16>();
    for (unsigned i=0;i<65536;i++) {
        first->data=i/256;
        second->data=i%256;
        diag->data=i;
        lp.riskCallback(first);
        lp.riskAllCallback(second);
        lp.eStopCallback(diag);
        lp.updateRiskLevel();
        std::cout.put(lp.risk_first_).put(lp.risk_second_).put(lp.control_log.risk_level)
                 .put(lp.risk_).put(lp.e_stop_);
    }
}
