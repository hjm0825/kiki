#include "check.hpp"
#include <p2/road.hpp>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <iterator>

using namespace p2;
using namespace p2::product;
namespace {
const std::string geo = R"({
 "type":"FeatureCollection",
 "features":[
 {"type":"Feature","properties":{"id":"A"},"geometry":{"type":"Point","coordinates":[0,0]}},
 {"type":"Feature","properties":{"id":"B"},"geometry":{"type":"Point","coordinates":[10,0]}},
 {"type":"Feature","properties":{"id":"G7","startid":"A","endid":"B","maxspeed":1.5,
 "direct":108,"lanewidth":3,"leftlanenum":0,"rightlanenum":0,"name":"weight25","selfDefine":{"weight":"1.25","ext":"保留"}},
 "geometry":{"type":"LineString","coordinates":[[0,0],[10,0]]}}]})";
const std::string xodr = R"(<OpenDRIVE><road id="7" name="G7" length="10"><planView>
<geometry s="0" x="0" y="0" hdg="0" length="10"><line/></geometry></planView>
<lanes><laneOffset s="0" a="1.5" b="0" c="0" d="0"/><laneSection s="0">
<center><lane id="0" type="none"/></center>
<right><lane id="-1" type="driving"><width sOffset="0" a="3" b="0" c="0" d="0"/>
<speed sOffset="0" max="5.4" unit="km/h"/></lane></right></laneSection></lanes></road></OpenDRIVE>)";
std::string replace(std::string s, const std::string& a, const std::string& b) {
    const auto i = s.find(a);
    CHECK(i != std::string::npos);
    return s.replace(i,a.size(),b);
}
std::string read_file(const std::string& path) {
    std::ifstream in(path,std::ios::binary);
    CHECK(in.good());
    return {std::istreambuf_iterator<char>(in),std::istreambuf_iterator<char>()};
}
void pilot(const std::string& dir) {
    MapStore a,b;
    SceneConfig scene;
    scene.widths["taper_in"]={{0,1.75,1.75},{1,1.1,1.1}};
    scene.widths["taper_out"]={{0,1.1,1.1},{1,1.75,1.75}};
    auto ga = a.load(MapFormat::GeoJson,read_file(dir+"/effective.json"),scene);
    auto xb = b.load(MapFormat::OpenDrive,read_file(dir+"/roads.xodr"),scene);
    if (!ga.ok || !xb.ok) std::cerr << ga.reason << " / " << xb.reason << '\n';
    CHECK(ga.ok && xb.ok);
    const auto g = a.snapshot(), x = b.snapshot();
    CHECK(g->graph.edges.size()==128 && x->graph.edges.size()==128);
    std::size_t turns = 0;
    const auto close = [](double measured,double expected){return std::abs(measured-expected)<1e-6;};
    for (const auto& e : g->graph.edges) {
        const auto i=std::find_if(x->graph.edges.begin(),x->graph.edges.end(),
            [&](const Edge& other){return other.id==e.id;});
        CHECK(i!=x->graph.edges.end());
        CHECK(distance(i->center.front(),e.center.front())<1e-6);
        CHECK(distance(i->center.back(),e.center.back())<1e-6);
        CHECK(close(i->speed_limit,e.speed_limit));
        const auto& t=g->traits.at(e.id);
        const auto& u=x->traits.at(i->id);
        CHECK(t.extra_left==u.extra_left && t.extra_right==u.extra_right);
        CHECK(!t.reverse && !u.reverse && !t.against && !u.against);
        CHECK(!u.lane_id.empty() && !u.road_id.empty());
        for (double r : {0.,.375,1.}) {
            const auto w=road_width(e,t,r),v=road_width(*i,u,r);
            CHECK(close(w.left,v.left) && close(w.right,v.right));
        }
        if (e.center.size()>2) ++turns;
    }
    std::cout << "pilot roads=" << x->graph.edges.size() << " curves=" << turns
              << " nodes=" << g->graph.nodes.size() << "/" << x->graph.nodes.size()
              << " map=" << g->graph.map << "/" << x->graph.map << " scene=" << g->graph.scene << '\n';
    CHECK(turns==34);
}
} // namespace

namespace {
void updates() {
    MapStore s;
    CHECK(!s.snapshot() && !s.load(MapFormat::GeoJson,"").ok);
    CHECK(s.status().state==MapState::Unavailable && !s.status().map && !s.snapshot());
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,R"("endid":"B")",R"("endid":"C")")).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,R"("id":"B")",R"("id":"A")")).ok);
    CHECK(s.load(MapFormat::GeoJson,geo).ok);
    const auto m=s.snapshot();
    const auto revision=s.status().notification;
    CHECK(m && s.status().state==MapState::Ready && !s.changed_since(revision));
    CHECK(s.check_active(m->graph.map,m->graph.scene).ok);
    CHECK(!s.load(MapFormat::GeoJson,"{garbage").ok);
    CHECK(s.snapshot()==m && s.status().state==MapState::UpdateFailed && s.changed_since(revision));
    CHECK(s.status().candidate_map!=s.status().map && !s.check_active(m->graph.map,m->graph.scene).ok);
    CHECK(s.load(MapFormat::GeoJson,geo).ok && s.status().map==m->graph.map);
    CHECK(s.load(MapFormat::GeoJson,replace(geo,"1.5","1.7")).ok);
    CHECK(s.status().map!=m->graph.map && s.status().scene==m->graph.scene);
    CHECK(s.snapshot()->graph.edges.front().speed_limit==1.7 && m->graph.edges.front().speed_limit==1.5);
    CHECK(!s.check_active(m->graph.map,m->graph.scene).ok);
    CHECK(!s.load(MapFormat::GeoJson,{}).ok);
    CHECK(s.load(MapFormat::GeoJson,geo).ok && s.status().map==m->graph.map);
    auto bad=*m;
    bad.graph.edges.front().center[1].x+=.05;
    CHECK(!s.install(bad).ok);
    CHECK(s.snapshot()->graph.map==m->graph.map);
}
void attributes() {
    MapStore s;
    CHECK(s.load(MapFormat::GeoJson,geo).ok);
    const auto t=s.snapshot()->traits.at("G7");
    CHECK(t.base_width==3 && t.weight==1.25 && t.properties.at("selfDefine").find("保留")!=std::string::npos);
    CHECK(s.load(MapFormat::GeoJson,replace(geo,R"("weight":"1.25",)","")).ok);
    CHECK(s.snapshot()->traits.at("G7").weight==2.5);
    CHECK(s.load(MapFormat::GeoJson,replace(geo,"1.25","0")).ok);
    CHECK(s.snapshot()->traits.at("G7").weight==0.);
    for (const std::string bad : {"-1","10000.01","1,25","NaN","1e1000","1e3x",""})
        CHECK(!s.load(MapFormat::GeoJson,replace(geo,"1.25",bad)).ok);
    for (const std::string bad : {"0","null","1e1000","-1","true","NaN"})
        CHECK(!s.load(MapFormat::GeoJson,replace(geo,R"("lanewidth":3)",R"("lanewidth":)"+bad)).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,R"("lanewidth":3,)","")).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,R"("direct":108)",R"("direct":108,"direct":104)")).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,"108","101.1")).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,"108","116")).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,"108","99")).ok);
    CHECK(s.load(MapFormat::GeoJson,replace(geo,"108","115")).ok);
    CHECK(s.snapshot()->graph.edges.size()==4);
    CHECK(s.snapshot()->traits.at("G7@back:R").against && s.snapshot()->traits.at("G7@back:R").reverse);
    CHECK(s.load(MapFormat::GeoJson,replace(geo,"108","100")).ok);
    CHECK(s.snapshot()->graph.edges.front().closed);
    CHECK(s.load(MapFormat::GeoJson,replace(geo,"108","104")).ok);
    CHECK(s.snapshot()->traits.at("G7").reverse && !s.snapshot()->traits.at("G7").against);
    const auto decoded=replace(geo,"保留",R"(\u4fdd\u7559)");
    CHECK(s.load(MapFormat::GeoJson,decoded).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,"保留",R"(\ud800)")).ok);
    CHECK(!s.load(MapFormat::GeoJson,geo+"abc").ok);
    CHECK(!s.load(MapFormat::GeoJson,std::string(70,'[')+std::string(70,']')).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(geo,"保留",std::string("\xc0\xab"))).ok);
}
void geometry() {
    MapStore s;
    const auto arc=replace(geo,R"("direct":108)",R"("direct":108,"radius":6)");
    CHECK(s.load(MapFormat::GeoJson,arc).ok);
    const auto e=s.snapshot()->graph.edges.front();
    CHECK(e.center.size()>100 && e.center[e.center.size()/2].y<0.);
    CHECK(s.load(MapFormat::GeoJson,replace(arc,R"("radius":6)",R"("radius":-6)")).ok);
    CHECK(s.snapshot()->graph.edges.front().center[e.center.size()/2].y>0.);
    CHECK(!s.load(MapFormat::GeoJson,replace(arc,R"("radius":6)",R"("radius":4)")).ok);
    const auto multi=replace(geo,"[[0,0],[10,0]]","[[0,0],[5,2],[10,0]]");
    CHECK(s.load(MapFormat::GeoJson,multi).ok && s.snapshot()->graph.edges[0].center.size()==3);
    CHECK(s.load(MapFormat::GeoJson,replace(multi,"LineString","MultiPoint")).ok);
    CHECK(s.snapshot()->graph.edges[0].center.size()>100);
    CHECK(!s.load(MapFormat::GeoJson,replace(multi,"[5,2]","[0,0]")).ok);
    const auto boundary=replace(geo,"\"features\":[",R"("features":[
        {"type":"Feature","properties":{"id":"B1","linetype":"boundary"},
         "geometry":{"type":"LineString","coordinates":[[1,0],[1,1]]}},)");
    CHECK(s.load(MapFormat::GeoJson,boundary).ok);
    CHECK(s.snapshot()->graph.edges.size()==1 && s.snapshot()->boundaries.count("B1"));
    const auto area=replace(geo,"\"features\":[",R"("features":[
        {"type":"Feature","properties":{"id":"Z1","category":"nocheck","type":1},
         "geometry":{"type":"Polygon","coordinates":[[[1,-1],[2,-1],[2,1],[1,1],[1,-1]]]}},)");
    CHECK(s.load(MapFormat::GeoJson,area).ok);
    CHECK(s.snapshot()->areas[0].unresolved && s.snapshot()->areas[0].edges==std::vector<std::string>{"G7"});
    CHECK(!s.load(MapFormat::GeoJson,replace(area,"[1,1],[1,-1]","[1,1]")).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(area,"[1,1],[1,-1]","[1,1],[1,-1]],[[1,0]")).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(area,"[2,-1],[2,1]","[2,1],[2,-1]")).ok);
    CHECK(!s.load(MapFormat::GeoJson,replace(area,"nocheck","platform")).ok);
    SceneConfig scene;
    scene.verified_legacy["Z1"]=RoadEventType::Stop;
    CHECK(!s.load(MapFormat::GeoJson,area,scene).ok);
    scene.verified_legacy["Z1"]=RoadEventType::Traffic;
    CHECK(s.load(MapFormat::GeoJson,area,scene).ok && !s.snapshot()->areas[0].unresolved);
    CHECK(!s.load(MapFormat::GeoJson,geo,scene).ok);
}
void business() {
    MapStore s;
    SceneConfig sc;
    RoadRule rule;
    rule.id="W"; rule.edge="G7"; rule.type=RoadEventType::Wait; rule.fraction=.5; rule.wait_ns=3000000000LL;
    sc.rules.push_back(rule);
    sc.widths["G7"]={{0,1.5,1.5},{.5,1.25,1.75},{1,1.,2.}};
    sc.permissions["G7"]={true,false,true,false};
    CHECK(s.load(MapFormat::GeoJson,geo,sc).ok);
    const auto m=s.snapshot();
    CHECK(m->graph.edges[0].borrow_left && !m->graph.edges[0].borrow_right);
    CHECK(road_width(m->graph.edges[0],m->traits.at("G7"),.25).left==1.375);
    CHECK(road_width(m->graph.edges[0],m->traits.at("G7"),1.1).left==0.);
    sc.rules[0].fraction=.75;
    CHECK(s.load(MapFormat::GeoJson,geo,sc).ok);
    CHECK(s.status().map==m->graph.map && s.status().scene!=m->graph.scene);
    CHECK(m->rules[0].fraction==.5 && s.snapshot()->rules[0].fraction==.75);
    CHECK(!s.check_active(m->graph.map,m->graph.scene).ok);
    sc.rules[0].edge="unknown";
    CHECK(!s.load(MapFormat::GeoJson,geo,sc).ok);
    sc.rules[0].edge="G7";
    sc.frame="odom";
    CHECK(!s.load(MapFormat::GeoJson,geo,sc).ok);
    sc.frame="map";
    sc.rules.push_back(rule);
    CHECK(!s.load(MapFormat::GeoJson,geo,sc).ok);
    sc.rules.clear();
    rule.wait_ns=0;
    rule.type=RoadEventType::Localization;
    rule.mode="navigation";
    sc.rules.push_back(rule);
    rule.id="W2"; rule.mode="docking";
    sc.rules.push_back(rule);
    CHECK(!s.load(MapFormat::GeoJson,geo,sc).ok);
    sc.rules.clear();
    sc.widths["G7"][1].fraction=0.;
    CHECK(!s.load(MapFormat::GeoJson,geo,sc).ok);
    sc.widths.clear();
    sc.permissions["missing"]={};
    CHECK(!s.load(MapFormat::GeoJson,geo,sc).ok);
}
void xodr_checks() {
    MapStore s;
    CHECK(s.load(MapFormat::OpenDrive,xodr).ok);
    const auto x=s.snapshot();
    CHECK(s.load(MapFormat::GeoJson,geo).ok);
    const auto g=s.snapshot();
    const auto& a=x->graph.edges[0];
    const auto& b=g->graph.edges[0];
    CHECK(a.left==b.left && a.right==b.right && a.speed_limit==b.speed_limit);
    CHECK(distance(a.center.front(),b.center.front())==0 && distance(a.center.back(),b.center.back())==0);
    CHECK(x->traits.at(a.id).lane_id=="-1" && x->traits.at(a.id).road_id=="7");
    CHECK(x->graph.map!=g->graph.map && x->graph.scene==g->graph.scene);
    CHECK(!s.load(MapFormat::OpenDrive,replace(xodr,"km/h","unknown")).ok);
    CHECK(!s.load(MapFormat::OpenDrive,replace(xodr,"<line/>","<spiral/>")).ok);
    CHECK(!s.load(MapFormat::OpenDrive,replace(xodr,"<line/>","<line/><line/>")).ok);
    CHECK(!s.load(MapFormat::OpenDrive,replace(xodr,"<line/>","<line>")).ok);
    CHECK(!s.load(MapFormat::OpenDrive,replace(xodr,"<width","<missing")).ok);
    CHECK(!s.load(MapFormat::OpenDrive,replace(xodr,"<road ","<road rule='LHT' ")).ok);
    CHECK(!s.load(MapFormat::OpenDrive,replace(xodr,"<road ","<road id='2' ")).ok);
    CHECK(!s.load(MapFormat::OpenDrive,replace(xodr,"G7","&other;")).ok);
    CHECK(!s.load(MapFormat::OpenDrive,"<!DOCTYPE OpenDRIVE>"+xodr).ok);
    CHECK(!s.load(MapFormat::OpenDrive,xodr+"<x/>").ok);
    CHECK(s.load(MapFormat::OpenDrive,replace(xodr,"<line/>","<arc curvature='0.1'/>")).ok);
    CHECK(s.snapshot()->graph.edges[0].center.size()>100);
    CHECK(s.load(MapFormat::OpenDrive,replace(xodr,"<laneOffset s=\"0\" a=\"1.5\" b=\"0\" c=\"0\" d=\"0\"/>","")).ok);
    CHECK(s.snapshot()->graph.edges[0].center[0].y==-1.5);
}
void blockage() {
    MapStore s;
    CHECK(s.load(MapFormat::GeoJson,geo).ok);
    const auto m=s.snapshot();
    BlockageBook b;
    RoadBlockage a{"x","G7","object",m->graph.map,.25,.5,10,"observation"};
    CHECK(!b.confirm(*m,a,9).ok);
    CHECK(b.confirm(*m,a,10).ok && !b.confirm(*m,a,11).ok);
    CHECK(!b.hint("x",9).ok && b.hint("x",100000000000LL).ok);
    CHECK(b.active().size()==1);
    a.id="y";
    CHECK(b.confirm(*m,a,100000000000LL).ok);
    CHECK(!b.clear("x","",100000000001LL).ok && b.clear("x","operator",100000000001LL).ok);
    CHECK(!b.clear("x","operator",100000000001LL).ok);
    CHECK(b.active().size()==1 && b.active()[0].id=="y");
    CHECK(b.shutdown(100000000002LL).ok && b.active().empty() && b.log().size()==5);
    CHECK(b.log()[3].actor=="operator" && b.log()[1].action==BlockAction::Hint);
    CHECK(!b.confirm(*m,a,100000000003LL).ok);
    BlockageBook new_host;
    CHECK(new_host.active().empty() && new_host.confirm(*m,a,10).ok);
}
} // namespace

int main(int argc, char** argv) {
    if (argc==2) { pilot(argv[1]); return 0; }
    updates(); attributes(); geometry(); business(); xodr_checks(); blockage();
    MapStore a,b;
    CHECK(a.load(MapFormat::GeoJson,geo).ok);
    CHECK(b.load(MapFormat::OpenDrive,xodr).ok);
    CHECK(a.snapshot()->graph.edges.front().left==1.5);
    CHECK(b.snapshot()->graph.edges.front().speed_limit==1.5);
    CHECK(!a.load(MapFormat::GeoJson,replace(geo,"108","116")).ok);
    CHECK(a.status().state==MapState::UpdateFailed);
    return 0;
}
