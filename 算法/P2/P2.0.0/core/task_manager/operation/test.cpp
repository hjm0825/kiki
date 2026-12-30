#include <p2/operation.hpp>
#include "check.hpp"

int main() {
    using namespace p2;
    const Context c{"T100","run",1,1,1,1,1,1,1,1};
    const Header h{c,"mission",c.task,1,0,100};
    const auto result = request_operation(h,c,"hitch",0);
    CHECK(!result.ok && result.reason == "equipment_executor_unavailable");
    CHECK(request_operation(h,c,"hitch",10).reason == result.reason);
    CHECK(!request_operation(h,c,"",0).ok);
    CHECK(request_operation(h,c,"hitch",100).reason == "invalid_operation_request");
    auto wrong = c;
    ++wrong.stage;
    CHECK(request_operation(h,wrong,"hitch",0).reason == "invalid_operation_request");
    auto foreign = h;
    foreign.source = "navigation";
    CHECK(request_operation(foreign,c,"hitch",0).reason == "invalid_operation_request");
}
