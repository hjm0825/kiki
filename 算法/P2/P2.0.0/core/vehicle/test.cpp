#include <p2/vehicle.hpp>
#include <check.hpp>
#include <cmath>
#include <limits>
using namespace p2;
using namespace p2::product;
int main() {
    Context c{"Ego_001","load",1,1,1,1,9,1,1,1};
    Vehicle size{2,1,.8,.7,1.1,.45,3,1};
    VehicleProfile t;
    t.model="T100"; t.revision=9; t.chassis=Chassis::Tractor; t.drive=Drive::Ackermann;
    t.parts={{"head",size,{},0,0}};
    std::vector<BodySection> a{{"head",{1.,0.,0.},size,0.}};
    BodyState b;
    b.context=c; b.observed=a; b.payload_kg={0}; b.expires_ns=200; b.measured=true;
    CHECK(body_check(t,b,c,0).ok && !body_check(t,b,c,200).ok);
    CHECK(c1_capability(t,false,false,false).ok);
    CHECK(!c1_capability(t,true,false,false).ok && !c1_capability(t,false,true,false).ok);
    CHECK(!c1_capability(t,false,false,true).ok);
    for (auto kind:{Chassis::Forklift,Chassis::Flatbed}) {
        t.chassis=kind;
        CHECK(profile_check(t).ok && !c1_capability(t,false,false,false).ok);
    }
    CHECK(!project_parts(t,a,{1,1,0},1).status.ok);
    CHECK(!project_parts(t,a,{1,0,.2},1).status.ok);
    t.chassis=Chassis::Train;
    for (int i=1;i<=2;++i) {
        auto id="unit"+std::to_string(i);
        t.parts.push_back({id,size,{1,2,.5,.6},120.,140.});
        a.push_back({id,{1.-3.*i,0,0},size,0});
    }
    b.observed=a; b.payload_kg={0,120,120}; b.locked={true,true};
    CHECK(body_check(t,b,c,0).ok && !c1_capability(t,false,false,false).ok);
    b.locked[1]=false;
    CHECK(!body_check(t,b,c,0).ok);
    b.locked[1]=true; std::swap(b.observed[1],b.observed[2]);
    CHECK(!body_check(t,b,c,0).ok);
    b.observed=a; b.observed.back().articulation_rad=std::numeric_limits<double>::quiet_NaN();
    CHECK(!body_check(t,b,c,0).ok);
    b.observed=a; b.payload_kg[1]=121;
    CHECK(!body_check(t,b,c,0).ok);
    b.payload_kg[1]=120; b.observed.pop_back();
    CHECK(!body_check(t,b,c,0).ok);
    const auto q=project_parts(t,a,{1.4,0,0},.2);
    CHECK(q.status.ok && q.parts.size()==3 && std::abs(q.parts[2].pose.x+4.6)<1e-8);
    CHECK(std::abs(outline(q.parts.back())[2].x+5.6)<1e-8);
    const auto turn=project_parts(t,a,{1.2,.004,.04},.2);
    CHECK(turn.status.ok && turn.parts[2].pose.y!=0.);
    CHECK(!project_parts(t,a,{.9,0,0},.2).status.ok);
    CHECK(!project_parts(t,a,{1.6,0,0},.1).status.ok);
    t.parts[1].hitch.angle_rate_limit=.001;
    CHECK(!project_parts(t,a,{1.2,.004,.04},.2).status.ok);
    t.parts.back().payload_kg=150;
    CHECK(!profile_check(t).ok);
}
