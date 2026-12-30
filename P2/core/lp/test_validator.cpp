#include <p2/validator.hpp>
#include "check.hpp"
#include "../ld/test_data.hpp"

#include <limits>

using namespace p2;

int main() {
    fixture::Inputs f;
    Trajectory straight{{f.id,"lp",f.id.task,1,0,100},1,Behavior::Follow,"test",{}};
    for (const auto& p : f.route.samples)
        straight.points.push_back({p.pose, p.s >= 80. ? 0. : 0.5});
    const auto check = [&](const Trajectory& t) {
        return validate(t, f.ego, f.car, f.route, f.scene, f.permit, f.now).ok;
    };
    CHECK(check(straight));
    auto bad = straight;
    bad.header.source = "gp";
    CHECK(!check(bad));
    bad = straight;
    bad.header.context.route++;
    CHECK(!check(bad));
    bad = straight;
    bad.header.sequence++;
    CHECK(!check(bad));
    bad = straight;
    bad.header.expires_ms++;
    CHECK(!check(bad));
    bad = straight;
    bad.grant++;
    CHECK(!check(bad));
    bad = straight;
    bad.points[398].pose.y += 0.2;
    CHECK(!check(bad)); // return outside initial publication window
    bad = straight;
    bad.points[25].pose.yaw = 0.13;
    CHECK(!check(bad));
    bad = straight;
    bad.points[300].speed = 1.5;
    CHECK(!check(bad)); // infeasible speed change
    bad = straight;
    bad.points[5].speed = std::numeric_limits<double>::infinity();
    CHECK(!check(bad));
    bad = straight;
    bad.points.push_back({{220.2,330.,0.},0.01});
    CHECK(!check(bad));
    bad.points.back().speed = 0.;
    CHECK(check(bad));
    bad = straight;
    bad.points.pop_back();
    CHECK(!check(bad));
    bad = straight;
    bad.behavior = Behavior::Stop;
    CHECK(!check(bad));
    bad.points = {{f.ego.pose,0.}, {{140.1,330.,0.},0.}};
    bad.reason = "goal_hold";
    CHECK(!check(bad));
    bad.reason = "pause";
    CHECK(check(bad));
    f.scene.stop = true;
    CHECK(!check(straight));
    f.scene.stop = false;
    f.scene.objects = {f.crossing};
    CHECK(!check(straight)); // current position is outside, swept prediction intersects
    f.scene.objects = {f.obstacle};
    CHECK(!check(straight));
    f.scene.objects.front().pose = {160.1,330.77,1.57};
    f.scene.objects.front().width = 0.02;
    f.scene.objects.front().length = 0.02;
    CHECK(!check(straight)); // narrow object between points, near left side
    f.scene.objects.clear();
    f.route.samples[318].right = 0.69;
    CHECK(!check(straight));
    f.route.samples[318].right = 1.5;
    f.route.samples[377].speed_limit = 0.4;
    CHECK(!check(straight));
    f.route.samples[377].speed_limit = 1.5;
    f.scene.stop_before_s = 4.;
    f.ego.speed = 1.2;
    CHECK(!check(straight)); // future stop station crossed by unmodified motion
    bad = straight;
    bad.points.resize(21);
    bad.points.back().speed = 0.;
    CHECK(check(bad));
    bad.points[3].speed = 0.51;
    CHECK(!check(bad));
    bad.points[3].speed = 0.5;
    f.scene.stop_before_s = 3.95;
    CHECK(!check(bad));
    f.scene.stop_before_s.reset();
    bad.behavior = Behavior::Stop;
    bad.reason = "goal_hold";
    f.ego.pose.x = 219.93;
    bad.points = {{f.ego.pose, 0.}, {{220.03, 330., 0.}, 0.}};
    CHECK(!check(bad)); // braking distance exceeds arrival tolerance
    f.ego.speed = 0.;
    CHECK(check(bad));
    f.ego.pose.x = 220.10;
    bad.points = {{f.ego.pose, 0.}, {{220.20, 330., 0.}, 0.}};
    CHECK(!check(bad)); // within position radius, beyond C1 overshoot threshold
    f.ego.pose.x = 140.;
    f.now = 100;
    CHECK(!check(straight));
}
