#include <p2/ld.hpp>
#include "check.hpp"
#include "test_data.hpp"

#include <limits>

using namespace p2;
namespace {
struct Case : fixture::Inputs {
    LD ld;
    SceneConstraints read() { return ld.evaluate(ego, obs, route, car, now); }
};
}

int main() {
    {
        // M04 recorded P2 perception, 12.800 s then 12.850 s: the sensor
        // reveals more of the far face without changing the near face.
        Case f;
        f.ego.pose.x = 154.05423718522582;
        f.ego.speed = 1.2010454443648448;
        Object clip{"1073741825", {179.0271185926129,330.,0.},
                    0.05423718522534671,1.9999999999740607,0.,0.,false};
        f.obs.objects = {clip};
        const auto first = f.read();
        CHECK(!first.stop && first.objects.front().length == clip.length);
        f.tick();
        f.ego.pose.x = 154.11428876926198;
        clip.pose.x = 179.057144384631;
        clip.length = 0.11428876926150622;
        clip.width = 1.99999999998769;
        f.obs.objects = {clip};
        const auto second = f.read();
        CHECK(!second.stop && second.objects.front().length >= clip.length - 1e-12);
        CHECK(std::abs(second.objects.front().pose.x - second.objects.front().length / 2. - 179.) < 1e-9);
        for (int i = 3; i <= 40; ++i) {
            f.tick();
            clip.length = 0.05 * i;
            clip.pose.x = 179. + clip.length / 2.;
            clip.width = 2.;
            f.obs.objects = {clip};
            CHECK(!f.read().stop);
        }
        f.tick();
        f.ego.pose = {184.5,332.4,-0.1};
        clip.pose = {180.8,329.9,0.};
        clip.length = 0.35;
        clip.width = 1.4;
        f.obs.objects = {clip};
        const auto cropped = f.read();
        CHECK(cropped.objects.size() == 1 && !cropped.stop);
        CHECK(cropped.objects[0].length >= 2. - 1e-9 && cropped.objects[0].width >= 2. - 1e-9);
        CHECK(f.obs.objects[0].length == 0.35); // raw perception unchanged
        f.tick();
        f.obs.objects.clear();
        const auto retained = f.read();
        CHECK(retained.objects.size() == 1 && retained.reason == "retained_footprint:1073741825");
        f.tick();
        f.ego.pose = {200.,330.,0.};
        CHECK(f.read().objects.empty());
    }
    {
        Case f;
        auto o = f.obstacle;
        o.pose.yaw = 0.3;
        o.length = 0.1;
        f.obs.objects = {o};
        CHECK(!f.read().stop);
        f.tick();
        o.pose.x += 0.05 * std::cos(o.pose.yaw);
        o.pose.y += 0.05 * std::sin(o.pose.yaw);
        o.length = 0.2;
        f.obs.objects = {o};
        CHECK(!f.read().stop); // centred in the object's own rotated axes
        f.tick();
        f.obs.objects[0].pose.y += 0.1;
        const auto jumped = f.read();
        CHECK(jumped.stop && !fresh(jumped.header, f.id, f.now));
        CHECK(jumped.reason == "bypass_object_changed");
    }
    {
        Case f;
        f.obs.objects = {f.obstacle};
        CHECK(!f.read().stop);
        f.tick();
        f.obs.objects.front().dynamic = true;
        const auto changed = f.read();
        CHECK(changed.stop && !fresh(changed.header, f.id, f.now));
    }

    {
        Case f;
        f.ego.speed = 1.2;
        f.ego.pose.x = 155.;
        f.obstacle.pose.y = 331.5;
        f.obstacle.width = 6.;
        f.obs.objects = {f.obstacle};
        const auto far = f.read();
        CHECK(!far.stop && far.stop_before_s && *far.stop_before_s > 36.5 && *far.stop_before_s < 36.6);
        f.tick();
        f.ego.pose.x = 175.;
        const auto urgent = f.read();
        CHECK(urgent.stop && urgent.speed_limit == 0. && urgent.stop_before_s);
        f.obs.objects.clear();
        for (int i = 0; i < 12; ++i) {
            f.tick();
            CHECK(f.read().reason == "static_clear_pending"); // still moving
        }
        f.ego.speed = 0.;
        for (int i = 0; i < 10; ++i) { f.tick(); CHECK(f.read().stop); }
        f.tick(500);
        CHECK(f.read().stop); // gaps reset the dwell period
        f.tick();
        f.obs.objects = {f.obstacle};
        CHECK(f.read().reason == "road_blocked:18");
        f.obs.objects.clear();
        for (int i = 0; i < 10; ++i) { f.tick(); CHECK(f.read().stop); }
        f.tick();
        f.obs.complete = false;
        CHECK(!fresh(f.read().header, f.id, f.now));
        f.obs.complete = true;
        for (int i = 0; i < 10; ++i) { f.tick(); CHECK(f.read().stop); }
        f.tick();
        CHECK(!f.read().stop);
    }
    {
        Case f;
        f.ego.speed = 1.2;
        f.ego.pose.x = 145.;
        f.obs.objects = {f.crossing};
        f.obs.objects[0].pose.x = 160.;
        const auto approach = f.read();
        CHECK(approach.stop_before_s && !approach.stop);
        f.tick();
        f.obs.objects.clear();
        CHECK(f.read().reason == "crossing_unobserved:ped");
    }
    Case baseline;
    CHECK(baseline.ld.ready(baseline.route, baseline.id, 0).ready);
    CHECK(!baseline.ld.ready(baseline.route, baseline.id, 300000).ready);
    CHECK(!LD(0).ready(baseline.route, baseline.id, 0).ready);
    {
        Case f;
        f.id.ego = "other";
        CHECK(!f.ld.ready(f.route, f.id, 0).ready);
        f.route.samples[10].s = 0;
        CHECK(!f.ld.ready(f.route, f.route.header.context, 0).ready);
    }
    {
        Case f;
        const auto scene = f.read();
        CHECK(fresh(scene.header, f.id, 0) && !scene.stop && scene.speed_limit == 1.5);
        CHECK(!fresh(f.read().header, f.id, 0));  // repeated source sample
        f.tick();
        f.obs.objects.push_back(f.obstacle);
        CHECK(!f.read().stop);
        f.tick();
        for (auto& p : f.route.samples) p.borrow_left = false;
        CHECK(f.read().reason == "left_not_permitted:18");
        f.tick();
        for (auto& p : f.route.samples) p.borrow_left = true;
        f.obs.objects[0].width = 6.;
        f.obs.objects[0].pose.y = 331.5;
        const auto changed = f.read();
        CHECK(changed.stop);
    }
    {
        Case f;
        f.obs.objects = {f.obstacle};
        f.obs.objects[0].width = 6.;
        f.obs.objects[0].pose.y = 331.5;
        f.obs.objects.push_back(f.crossing);
        const auto blocked = f.read();
        CHECK(blocked.stop && blocked.speed_limit == 0.);
        CHECK(blocked.reason == "road_blocked:18,crossing:ped");
    }
    {
        Case f;
        f.obs.objects = {f.crossing};
        CHECK(f.read().reason == "crossing:ped");
        f.obs.objects.clear();
        for (int i = 0; i < 20; ++i) {
            f.tick();
            CHECK(f.read().stop);  // never use blind disappearance as proof
        }
        f.crossing.pose.y = 327.;
        f.obs.objects = {f.crossing};
        f.tick();
        CHECK(f.read().reason == "crossing_clear_pending");
        for (int i = 0; i < 9; ++i) { f.tick(); CHECK(f.read().stop); }
        f.tick();
        f.obs.complete = false;
        CHECK(!fresh(f.read().header, f.id, f.now));
        f.obs.complete = true;
        f.tick();
        CHECK(f.read().stop);
        f.tick(500);
        CHECK(f.read().stop); // no credit for gaps
        for (int i = 0; i < 9; ++i) { f.tick(); CHECK(f.read().stop); }
        f.tick();
        CHECK(!f.read().stop);
    }
    {
        Case f;
        f.obs.objects = {f.crossing};
        CHECK(f.read().stop);
        f.tick();
        f.obs.objects.front().pose.y = 327.;
        CHECK(f.read().stop);
        f.tick();
        f.obs.objects.front().pose.y = 330.;
        CHECK(f.read().reason == "crossing:ped");
        f.tick();
        f.obs.objects.front().id = "new";
        f.obs.objects.front().pose.y = 327.;
        CHECK(f.read().reason == "crossing_unobserved:ped");
        CHECK(!baseline.read().stop); // independent run
    }
    {
        Case f;
        f.obs.header.context.composition++;
        CHECK(f.read().reason == "perception_identity_or_time");
        f.obs.header.context = f.id;
        f.obs.header.instance = "other";
        CHECK(f.read().stop);
        f.obs.header.instance = f.id.task;
        f.obs.header.stamp_ms = 1;
        CHECK(f.read().stop);
        f.obs.header.stamp_ms = 0;
        f.obs.objects = {f.obstacle, f.obstacle};
        CHECK(f.read().reason == "perception_incomplete");
        f.obs.objects = {f.obstacle};
        f.obs.objects[0].vx = std::numeric_limits<double>::quiet_NaN();
        CHECK(f.read().stop);
        f.obs.objects.clear();
        f.ego.measured = false;
        CHECK(f.read().reason == "vehicle_invalid");
        f.ego.measured = true;
        f.route.samples[120].speed_limit = 0.;
        CHECK(f.read().reason == "zero_route_limit");
    }
}
