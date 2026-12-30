#include <p2/map.hpp>
#include "check.hpp"
#include <limits>

int main() {
    using namespace p2;
    const Pose a{0,0,0}, b{10,0,0};
    const MapSnapshot map{1,2,{{"A",a},{"B",b}},{{"road","A","B",{a,b},2,2,1,false,false,false}}};
    CHECK(validate_map(map).ok);
    auto changed = map;
    changed.scene = 0;
    CHECK(!validate_map(changed).ok);
    changed = map;
    changed.map = 0;
    CHECK(!validate_map(changed).ok);
    changed = map;
    changed.nodes.push_back(map.nodes.front());
    CHECK(!validate_map(changed).ok);
    changed = map;
    changed.edges.push_back(map.edges.front());
    CHECK(!validate_map(changed).ok);
    changed = map;
    changed.edges[0].closed = true;
    CHECK(validate_map(changed).ok);
    changed.edges.clear();
    CHECK(validate_map(changed).ok); // valid isolated nodes, no route inferred
    const auto rejects = [&](auto mutate) {
        auto input = map;
        mutate(input.edges.front());
        auto result = validate_map(input);
        CHECK(!result.ok && !result.reason.empty());
    };
    rejects([](Edge& e){ e.from = "unknown"; });
    rejects([](Edge& e){ e.to = "unknown"; });
    rejects([](Edge& e){ e.id.clear(); });
    rejects([](Edge& e){ e.center.clear(); });
    rejects([](Edge& e){ e.center.back().x += 0.01; });
    rejects([](Edge& e){ std::swap(e.from,e.to); });
    rejects([](Edge& e){ e.center.insert(e.center.begin(),Pose{}); });
    rejects([](Edge& e){ e.center.front().yaw = std::numeric_limits<double>::infinity(); });
    rejects([](Edge& e){ e.left = 0.; });
    rejects([](Edge& e){ e.right = -1.; });
    rejects([](Edge& e){ e.speed_limit = std::numeric_limits<double>::quiet_NaN(); });
    CHECK(validate_map(map).ok); // rejecting a new snapshot did not mutate the active one
}
