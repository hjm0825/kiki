#include <p2/contracts.hpp>
#include "check.hpp"
#include <cmath>
#include <limits>

int main() {
    using namespace p2;
    const Context c{"Ego_001", "A", 4,1,2,3,4,5,6,7};
    Header h{c,"S","run",1,0,100};
    CHECK(fresh(h,c,0));
    CHECK(!fresh(h,c,-1) && !fresh(h,c,100));
    auto other = c;
    other.ego = "Ego_002";
    CHECK(!fresh(h,other,1));
    for (auto rev : {&Context::epoch,&Context::stage,&Context::map,&Context::scene,
                     &Context::vehicle,&Context::route,&Context::segment,&Context::composition}) {
        other = c;
        ++(other.*rev);
        CHECK(!fresh(h,other,1));
    }
    h.version++;
    CHECK(!fresh(h,c,0));
    CHECK(!valid(Context{}) && !valid(Vehicle{}) && !valid(Object{}));
    CHECK(!valid(Pose{0,0,std::numeric_limits<double>::quiet_NaN()}));
    CHECK(distance({0,0,0},{3,4,0}) == 5);
    CHECK(std::abs(wrap(6.283185307179586)) < 1e-12);
    CHECK(std::string(name(Behavior::Stop)) == "stop");
}
