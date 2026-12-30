#include <p2/gp.hpp>
#include "check.hpp"
#include <algorithm>
#include <cmath>
#include <limits>

namespace {
using namespace p2;
const Context id{"T100","test",1,2,3,4,5,6,7,8};
const Vehicle vehicle{4,1,1.2,1.0,3,.55,2.5,1};
const Pose a{0,0,0}, b{10,0,0}, c{20,0,0};
const RouteRequest request{{id,"nav",id.task,3,0,1000},"A","C",a,c};
const MapSnapshot straight{3,4,{{"A",a},{"B",b},{"C",c}},
    {{"first","A","B",{a,b},2,3,3,true,false,false},
     {"second","B","C",{b,c},3,2,1,false,true,false}}};

void connected() {
    std::string reason = "previous";
    const auto plan = plan_route(straight,request,vehicle,0,reason);
    CHECK(plan && reason.empty() && plan->header.source=="gp");
    CHECK(plan->header.instance==id.task && plan->header.context==id);
    CHECK(plan->header.sequence==3 && plan->header.stamp_ms==0 && plan->header.expires_ms==1000);
    CHECK(plan->edges==std::vector<std::string>{"first","second"} && plan->samples.size()==101);
    CHECK(plan->samples.front().speed_limit==vehicle.max_speed);
    CHECK(plan->samples.front().borrow_left && !plan->samples.front().borrow_right);
    const auto& join = plan->samples[50];
    CHECK(join.edge=="second" && join.pose.x==10 && join.speed_limit==1);
    CHECK(join.left==3 && join.right==2 && !join.borrow_left && join.borrow_right);
    CHECK(std::abs(plan->samples.back().s-20.)<1e-10);
    auto alt = straight;
    alt.edges.push_back({"direct","A","C",{a,c},1.1,2,3,false,false,false});
    CHECK(plan_route(alt,request,vehicle,0,reason)->edges==plan->edges);
    alt.edges.back().left = 2;
    alt.edges.back().closed = true;
    CHECK(plan_route(alt,request,vehicle,0,reason)->edges==plan->edges);
    alt.edges.back().closed = false;
    std::reverse(alt.edges.begin(),alt.edges.end());
    CHECK(plan_route(alt,request,vehicle,0,reason)->edges==std::vector<std::string>{"direct"});
}
void curved() {
    std::string reason;
    for (const double initial : {0.,3.0}) {
        std::vector<Pose> center;
        for (int i=0; i<=20; ++i) {
            const double t = initial + .05*i;
            center.push_back({20.*(std::sin(t)-std::sin(initial)),
                              20.*(std::cos(initial)-std::cos(t)),wrap(t)});
        }
        auto r = request;
        r.measured_start = center.front();
        r.destination = center.back();
        const MapSnapshot curve{3,4,{{"A",center.front()},{"C",center.back()}},
                               {{"arc","A","C",center,2,2,2,false,false,false}}};
        auto p = plan_route(curve,r,vehicle,25,reason);
        CHECK(p && p->header.stamp_ms==25 && p->samples.size()==101);
        for (std::size_t i=0; i<center.size(); ++i) {
            CHECK(distance(p->samples[i*5].pose,center[i])<1e-8);
            CHECK(std::abs(wrap(p->samples[i*5].pose.yaw-center[i].yaw))<1e-8);
        }
        for (std::size_t i=1; i<p->samples.size(); ++i) {
            const double ds = p->samples[i].s - p->samples[i-1].s;
            CHECK(ds>.15 && ds<.25 && std::abs(wrap(p->samples[i].pose.yaw-p->samples[i-1].pose.yaw))<.02);
        }
    }
}
void refused() {
    std::string reason;
    const auto rejects = [&](const MapSnapshot& map, const RouteRequest& r) {
        CHECK(!plan_route(map,r,vehicle,0,reason) && !reason.empty());
    };
    auto map = straight;
    ++map.scene;
    rejects(map,request);
    map = straight;
    ++map.map;
    rejects(map,request);
    map = straight;
    map.edges[1].closed = true;
    rejects(map,request);
    CHECK(reason.find("closed:second")!=std::string::npos);
    map.edges[1] = straight.edges[1];
    map.edges[1].right = .99;
    rejects(map,request);
    map.edges.clear();
    rejects(map,request);
    map = straight;
    map.edges[0].center.insert(map.edges[0].center.begin()+1,Pose{5,5,0});
    rejects(map,request);
    auto r = request;
    std::swap(r.start,r.goal);
    std::swap(r.measured_start,r.destination);
    rejects(straight,r);
    r = request;
    r.goal = r.start;
    rejects(straight,r);
    CHECK(reason.find("no_topological_segment")==0);
    r = request;
    r.destination.x += .16;
    rejects(straight,r);
    r = request;
    r.measured_start.yaw = .14;
    rejects(straight,r);
    r = request;
    r.header.source = "ui";
    rejects(straight,r);
    r = request;
    r.header.instance = "other";
    rejects(straight,r);
    CHECK(!plan_route(straight,request,vehicle,1000,reason));
    CHECK(!plan_route(straight,request,Vehicle{},0,reason));
    map = straight;
    map.nodes.back().pose.x = 1e100;
    map.edges[1].center.back().x = 1e100;
    r = request;
    r.destination = map.nodes.back().pose;
    rejects(map,r);
}
} // namespace
int main() {
    connected();
    curved();
    refused();
}
