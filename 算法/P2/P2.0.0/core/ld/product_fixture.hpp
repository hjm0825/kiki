#pragma once

#include "test_data.hpp"
#include <p2/rules.hpp>

namespace product_fixture {
using namespace p2;
using namespace p2::product;
inline World make() {
    fixture::Inputs base;
    World w;
    w.ego = base.ego;
    w.route = base.route;
    w.observations = base.obs;
    w.vehicle = base.car;
    w.permission = base.permit;
    return w;
}
inline Header header(const World& w, const std::string& source, Millis ttl = 100) {
    auto h = w.ego.header;
    h.source = source;
    h.expires_ms = h.stamp_ms + ttl;
    return h;
}
inline void tick(World& w, Millis dt = 50) {
    w.now_ns += dt * scene_ms;
    for (auto* h : {&w.ego.header, &w.observations.header}) {
        ++h->sequence;
        h->stamp_ms = w.now_ns / scene_ms;
        h->expires_ms = h->stamp_ms + 100;
    }
}
inline void stopped(World& w) {
    w.control = StopEvidence{header(w, "control"), w.permission.grant, true, true};
}
inline RuleZone zone(RuleKind kind, const std::string& key = "A", double station = 0.) {
    RuleZone z;
    z.kind = kind;
    z.id = key;
    z.first_s = 0.;
    z.last_s = 30.;
    z.stops.push_back({key + "1", "road", station});
    return z;
}
inline VisitSignal reply(const World& w, const VisitStatus& visit, const std::string& source) {
    return {header(w, source, 5000),visit.zone,visit.request,"",visit.visit,true,true,true};
}
} // namespace product_fixture
