#include <p2/lp.hpp>
#include <p2/validator.hpp>
#include "check.hpp"
#include "../ld/test_data.hpp"

#include <algorithm>
#include <limits>

using namespace p2;
namespace {
struct Case : fixture::Inputs {
    LP lp;
    Trajectory plan() { return lp.plan(ego, car, route, scene, permit, now); }
};
}

int main() {
    {
        Case f;
        f.ego.pose.x = 154.05423718522582;
        f.ego.speed = 1.2010454443648448;
        Object clip{"1073741825", {179.0271185926129,330.,0.},
                    0.05423718522534671,1.9999999999740607,0.,0.,false};
        f.scene.objects = {clip};
        CHECK(f.plan().behavior == Behavior::AvoidLeft);
        f.tick();
        f.ego.pose.x = 154.11428876926198;
        clip.pose.x = 179.057144384631;
        clip.length = 0.11428876926150622;
        clip.width = 1.99999999998769;
        f.scene.objects = {clip};
        const auto growing = f.plan();
        CHECK(growing.behavior == Behavior::AvoidLeft);
        CHECK(validate(growing, f.ego, f.car, f.route, f.scene, f.permit, f.now).ok);
        f.tick();
        f.obstacle.id = clip.id;
        f.scene.objects = {f.obstacle};
        const auto full = f.plan();
        CHECK(full.behavior == Behavior::AvoidLeft);
        f.tick();
        clip.length = 0.05;
        clip.pose.x = 180.97;
        clip.width = 1.7;
        f.scene.objects = {clip};
        const auto leaving = f.plan();
        CHECK(leaving.reason.find("retained_footprint") != std::string::npos);
        CHECK(leaving.points.size() == full.points.size());
        for (std::size_t i = 0; i < full.points.size(); ++i)
            CHECK(distance(full.points[i].pose, leaving.points[i].pose) < 1e-9);
        f.tick();
        f.route.samples[272].borrow_left = false;
        CHECK(f.plan().reason == "bypass_not_authorized"); // union's full return segment
    }
    for (int fault = 0; fault < 6; ++fault) {
        Case f;
        f.scene.objects = {f.obstacle};
        CHECK(f.plan().behavior == Behavior::AvoidLeft);
        f.tick();
        auto& o = f.scene.objects.front();
        if (fault == 0) o.dynamic = true;
        if (fault == 1) o.pose.x += 0.03;
        if (fault == 2) o.pose.yaw = 0.02;
        if (fault == 3) o.pose.y += 0.10;
        if (fault == 4) { o.pose.x += 0.5; o.length = 5.; }
        if (fault == 5) { o.id = "unexpected"; }
        const auto rejected = f.plan();
        CHECK(rejected.behavior == Behavior::Invalid && rejected.points.empty());
        CHECK(rejected.reason == (fault == 5 ? "multiple_obstacles_no_solution" : "bypass_object_changed"));
    }

    {
        Case f;
        f.scene.stop_before_s = 16.;
        f.ego.speed = 1.2;
        f.ego.pose.x = 152.;
        f.scene.reason = "crossing:ped";
        f.crossing.pose.x = 160.;
        f.scene.objects = {f.crossing};
        const auto t = f.plan();
        CHECK(t.reason == "approach_stop:crossing:ped");
        CHECK(t.points.front().speed < f.ego.speed && t.points.front().speed > 0.);
        CHECK(t.points.back().pose.x == 156. && t.points.back().speed == 0.);
        f.tick();
        f.ego.pose.x = 155.;
        CHECK(f.plan().behavior == Behavior::Stop);
        f.tick();
        f.ego.pose.x = 155.9;
        CHECK(f.plan().behavior == Behavior::Invalid); // stop no longer provable
        f.tick();
        f.scene.stop_before_s = std::numeric_limits<double>::quiet_NaN();
        CHECK(f.plan().behavior == Behavior::Invalid);
    }
    {
        Case f;
        CHECK(f.lp.ready(f.route, f.id, 0).ready);
        const auto t = f.plan();
        CHECK(t.behavior == Behavior::Follow && t.points.front().speed > 0.);
        CHECK(t.header.expires_ms == 100 && t.header.sequence == 1 && t.grant == 1);
        for (const auto& p : t.points)
            CHECK(p.speed <= 1.5 && (p.pose.x < 220. || p.speed == 0.));
        CHECK(f.plan().behavior == Behavior::Invalid);
        f.tick();
        f.scene.speed_limit = 0.;
        const auto zero = f.plan();
        CHECK(zero.behavior == Behavior::Stop);
        for (const auto& p : zero.points) CHECK(!p.speed);
        f.tick();
        f.scene.speed_limit = 1.5;
        f.permit = {f.id, 2, Phase::Held, false, "user_pause"};
        CHECK(f.plan().reason == "permission_revoked:user_pause");
        f.tick();
        f.permit = {f.id, 1, Phase::Running, true, "old_grant"};
        CHECK(f.plan().behavior == Behavior::Invalid);
        f.tick();
        f.permit = {f.id, 2, Phase::Running, true, "same_grant"};
        CHECK(f.plan().behavior == Behavior::Invalid);
        f.tick();
        f.permit = {f.id, 3, Phase::Running, true, "resumed"};
        CHECK(f.plan().behavior == Behavior::Follow);
    }
    {
        Case f;
        f.ego.pose.x = 155.;
        f.scene.objects = {f.obstacle};
        const auto pass = f.plan();
        CHECK(pass.behavior == Behavior::AvoidLeft);
        const auto at = std::min_element(pass.points.begin(), pass.points.end(),
            [](const Point& a, const Point& b) {
                return std::abs(a.pose.x - 180.) < std::abs(b.pose.x - 180.);
            });
        CHECK(at->pose.y > 332.3 && at->pose.y < 333.);
        CHECK(pass.points.back().pose.y == 330.);
        f.tick();
        f.ego.pose = at->pose;
        f.scene.objects.clear();
        const auto retained = f.plan();
        CHECK(retained.behavior == Behavior::AvoidLeft);
        CHECK(retained.reason.find("retained_footprint") != std::string::npos);
        CHECK(distance(retained.points.front().pose, f.ego.pose) < 0.01);
        f.tick();
        f.ego.pose = {200.,330.,0.};
        CHECK(f.plan().behavior == Behavior::Follow);
    }
    {
        Case f;
        f.scene.objects = {f.obstacle};
        f.route.samples[242].borrow_left = false;
        CHECK(f.plan().reason == "bypass_not_authorized");
        f.tick();
        f.route.samples[242].borrow_left = true;
        f.ego.pose.x = 169.;
        CHECK(f.plan().reason == "insufficient_bypass_distance");
        f.tick();
        f.scene.stop = true;
        f.scene.reason = "road_blocked:18";
        CHECK(f.plan().reason == "scene_stop:road_blocked:18");
    }
    {
        Case f;
        f.route.samples.clear();
        // A quarter-circle with deliberately nonuniform station spacing.
        const double k = 1. / 12.;
        Pose prev = f.ego.pose;
        double s = 0;
        for (int i = 0; i <= 120; ++i) {
            const double a = (i / 120.) * 1.57079632679 + (i % 2 ? 0.004 : 0.);
            const Pose q{140. + std::sin(a) / k, 330. + (1. - std::cos(a)) / k, a};
            s += distance(q, prev);
            f.route.samples.push_back({q,s,1.5,1.5,1.0,false,false,"road"});
            prev = q;
        }
        f.route.goal = prev;
        CHECK(f.plan().behavior == Behavior::Follow);
        f.tick();
        f.ego.pose = f.route.samples[60].pose;
        CHECK(f.plan().behavior == Behavior::Follow);
        f.tick();
        f.ego.pose = f.route.goal;
        CHECK(f.plan().reason == "goal_hold");
    }
    {
        Case f;
        f.ego.pose.x = 219.90;
        const auto approach = f.plan();
        CHECK(approach.behavior == Behavior::Follow && approach.points.front().speed > 0);
        CHECK(approach.points.back().pose.x > 220.5 && approach.points.back().speed == 0);
        f.tick();
        f.ego.pose.x = 219.93;
        CHECK(f.plan().reason == "goal_hold");
        f.tick();
        f.ego.speed = 1.2;
        CHECK(f.plan().behavior == Behavior::Invalid); // cannot stop inside goal tolerance
        f.tick();
        f.ego.speed = 0.;
        f.ego.pose.x = 220.10;
        CHECK(f.plan().behavior == Behavior::Invalid);
        f.tick();
        f.scene.header.sequence++;
        CHECK(f.plan().behavior == Behavior::Invalid);
        f.scene.header.sequence--;
        f.ego.header.context.ego = "other";
        CHECK(f.plan().behavior == Behavior::Invalid);
        f.ego.header.context = f.id;
        f.scene.header.expires_ms = f.now;
        CHECK(f.plan().behavior == Behavior::Invalid);
        f.scene.header.expires_ms += 100;
        f.scene.speed_limit = std::numeric_limits<double>::quiet_NaN();
        CHECK(f.plan().behavior == Behavior::Invalid);
    }
}
