#pragma once

#include <p2/contracts.hpp>
#include <cmath>

namespace fixture {
using namespace p2;
struct Inputs {
    Context id{"Ego_001", "run-1", 1,1,1,1,1,1,1,1};
    Vehicle car{1.7679999393, 0.8194394243, 0.7184267308, 0.7085545819,
                1.1989967077, 0.436332313, 3., 3.};
    RoutePlan route{{id, "gp", id.task, 1, 0, 300000}, {}, {"road"}, {220.,330.,0.}};
    Ego ego{{id, "vehicle", id.task, 1, 0, 100}, {140.,330.,0.}, 0., true};
    Observations obs{{id, "perception", id.task, 1, 0, 100}, {}, true};
    SceneConstraints scene{{id, "ld", id.task, 1, 0, 100}, 1.5, false, "clear", {}};
    Permission permit{id, 1, Phase::Running, true, "active"};
    Object obstacle{"18", {180.,330.,0.}, 2.,2.,0.,0.,false};
    Object crossing{"ped", {150.,334.,0.}, 0.5,0.5,0.,-1.,true};
    Millis now{};

    Inputs() {
        for (int i = 0; i <= 400; ++i)
            route.samples.push_back({{140. + i * 0.2,330.,0.},i * 0.2,4.5,1.5,1.5,true,false,"road"});
    }
    void tick(Millis step = 50) {
        now += step;
        for (auto* h : {&ego.header, &obs.header, &scene.header}) {
            ++h->sequence;
            h->stamp_ms = now;
            h->expires_ms = now + 100;
        }
    }
};
} // namespace fixture
