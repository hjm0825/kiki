#include <gtest/gtest.h>
#include <route_planner_core/planner.hpp>
#include <route_planner/core_conversion.hpp>
#include <route_map.h>

#include <chrono>
#include <filesystem>
#include <fstream>
#include <sstream>

namespace {
using namespace gp_core;
using Code = planning_fault::PlanErrorCode;

Pose pose(double x, double y = 0, double yaw = 0) {
    Pose p;
    p.position.x=x; p.position.y=y;
    p.orientation.z=std::sin(yaw/2); p.orientation.w=std::cos(yaw/2);
    return p;
}

GeometryGraph roads(double angle=0) {
    GeometryGraph g;
    for (auto p : {pose(0),pose(10),pose(10+10*std::cos(angle),10*std::sin(angle))}) {
        Node n;
        n.id=std::string(1,'A'+g.nodes.size());
        n.point=p.position;
        g.nodes.push_back(n);
    }
    for (int i=0;i<2;++i) {
        Edge e;
        e.id=g.nodes[i].id+g.nodes[i+1].id;
        e.start_node_id=i; e.end_node_id=i+1;
        e.start_id=g.nodes[i].id; e.end_id=g.nodes[i+1].id;
        e.limit.direct=108; e.limit.lanewidth=2; e.weight=10; e.type=2;
        g.edges.push_back(e);
    }
    return g;
}

class P1Core: public testing::Test {
protected:
    Planner planner;
    RouteRequest req;
    RouteResponse result;
    GeometryGraph g=roads();

    void SetUp() override {
        req.plantype=10; req.start=pose(0); req.goal=pose(20);
        planner.chassistype_=20;
    }
    bool plan(const char* key) {
        bool ok=planner.route(req,g,result);
        std::ostringstream obs;
        obs << (ok?result.routepath.header.frame_id:planner.current_fault_.label());
        for (const auto& c : result.routepath.curves)
            obs << ' ' << c.id << '/' << static_cast<int>(c.limit.direct);
        RecordProperty(key,obs.str());
        return ok;
    }
};

TEST_F(P1Core, SameNodeAndOffRoad) {
    req.goal=pose(0);
    ASSERT_TRUE(plan("same"));
    EXPECT_EQ("same_mode",result.routepath.header.frame_id);
    EXPECT_TRUE(result.routepath.curves.empty());
    req.goal=pose(20.001);
    EXPECT_FALSE(plan("beyond_end"));
    EXPECT_EQ(Code::GP4002_GOAL_OFF_GRAPH,planner.current_fault_.code());
    req.goal=pose(20);
    req.start=pose(-0.001);
    EXPECT_FALSE(plan("before_start"));
    EXPECT_EQ(Code::GP4001_START_OFF_GRAPH,planner.current_fault_.code());
}

TEST_F(P1Core, StartYawBoundary) {
    req.start=pose(0,0,0.999999);
    ASSERT_TRUE(plan("below"));
    req.start=pose(0,0,1.000001);
    EXPECT_FALSE(plan("above"));
    EXPECT_EQ(Code::GP6004_ACKERMANN_START_YAW_MISMATCH,planner.current_fault_.code());
}

TEST_F(P1Core, TurnVsAdditionalWaypoint) {
    g=roads(1.569999);
    req.goal.position=g.nodes[2].point;
    ASSERT_TRUE(plan("below"));
    g=roads(1.570001);
    req.goal.position=g.nodes[2].point;
    EXPECT_FALSE(plan("above"));
    EXPECT_EQ(Code::GP6003_ACKERMANN_TURN_CONSTRAINT_BLOCKED,planner.current_fault_.code());
    req.plantype=40;
    req.points={pose(0),pose(10),req.goal};
    EXPECT_TRUE(plan("via_B"));
}

TEST_F(P1Core, ReplanWithWorkingCopy) {
    req.plantype=11;
    EXPECT_FALSE(plan("no_history"));
    EXPECT_EQ(Code::GP2010_REPLAN_WITHOUT_HISTORY,planner.current_fault_.code());
    req.plantype=10;
    ASSERT_TRUE(plan("initial"));
    req.plantype=11;
    planner.obs_points_={Geolib::Point(5,0)};
    EXPECT_FALSE(plan("blocked"));
    EXPECT_EQ(Code::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES,planner.current_fault_.code());
    auto copy=g;
    ASSERT_TRUE(planner.updatepointcloudobstacle(copy,{},req.start));
    EXPECT_DOUBLE_EQ(copy.edges[0].weight,1e13);
    EXPECT_DOUBLE_EQ(copy.edges[1].weight,10);
    EXPECT_DOUBLE_EQ(g.edges[0].weight,10);
    RecordProperty("weights","AB 10->1e13, BC 10->10");
    planner.obs_points_.clear();
    ASSERT_TRUE(plan("clear"));
    req.plantype=10;
    EXPECT_TRUE(plan("new_request"));
}

TEST_F(P1Core, RuleFailureStillLeavesHistory) {
    planner.replanRulers_.push_back({"AB","BC","missing"});
    ASSERT_FALSE(plan("rule_failure"));
    EXPECT_EQ(Code::GP7002_RULE_ADD_NODE_MISSING,planner.current_fault_.code());
    planner.replanRulers_.clear();
    req.plantype=11;
    EXPECT_TRUE(plan("replan_after_rule_failure"));
}

TEST_F(P1Core, ViaPointRule) {
    Node d; d.id="D"; d.point=pose(10,5).position;
    g.nodes.push_back(d);
    auto ad=g.edges[0], dc=g.edges[1];
    ad.id="AD"; ad.end_node_id=3; ad.end_id="D"; ad.weight=12;
    dc.id="DC"; dc.start_node_id=3; dc.start_id="D"; dc.weight=12;
    g.edges.push_back(ad); g.edges.push_back(dc);
    ASSERT_TRUE(plan("ordinary"));
    ASSERT_EQ(result.routepath.curves[0].id,"AB");
    planner.replanRulers_.push_back({"AB","BC","D"});
    ASSERT_TRUE(plan("via_D"));
    ASSERT_EQ(result.routepath.curves.size(),2u);
    EXPECT_EQ(result.routepath.curves[0].id,"AD");
    EXPECT_EQ(result.routepath.curves[1].id,"DC");
}

TEST_F(P1Core, SnapThreshold) {
    for(double x:{.099999,.1,.100001}) {
        auto copy=g; int node=-1;
        ASSERT_TRUE(planner.updateGraph(copy,pose(x),node,true));
        RecordProperty("x_"+std::to_string(x),node);
        EXPECT_EQ(node,x<=.1?0:3);
    }
}

TEST_F(P1Core, TspFilteredIdObservation) {
    Area area; area.type=2;
    for (auto p:{pose(9,-1),pose(11,-1),pose(11,1),pose(9,1),pose(9,-1)})
        area.points.push_back(p.position);
    g.areas.push_back(area);
    TspRequest q;
    q.points={pose(0),pose(10),pose(20)};
    q.id={"A","B","C"};
    std::string ids;
    for (int i=0;i<5;++i) {
        TspResponse answer;
        ASSERT_TRUE(planner.sortWaypoints(q,g,answer));
        ASSERT_EQ(answer.id.size(),1u);
        ASSERT_EQ(answer.tsppath.size(),1u);
        EXPECT_DOUBLE_EQ(answer.tsppath[0].position.x,20);
        ids+=answer.id[0];
    }
    RecordProperty("expected_if_aligned","CCCCC");
    RecordProperty("actual",ids);
    RecordProperty("returned_x","20");
    // 现状刻画。修复后应将本测试改为校验原始点位 ID。
    EXPECT_EQ(ids,"BBBBB");
}

class P1Map: public testing::Test {
protected:
    const std::string file="fixture.json";
    void write(std::string content) {
        std::ofstream(file) << content;
    }
    std::string tiny(std::string target="b",std::string weight="2.5"){
        return R"({"features":[
          {"geometry":{"type":"LineString","coordinates":[[0,0],[10,0]]},
           "properties":{"startid":"a","endid":")"+target+R"(","name":"weight30","id":"ab",
           "selfDefine":{"weight":")"+weight+R"("},"direct":108,"lanewidth":2.5,"leftlanenum":0,"rightlanenum":0}},
          {"geometry":{"type":"Point","coordinates":[0,0]},"properties":{"id":"a","name":"a","yaw":0.0}},
          {"geometry":{"type":"Point","coordinates":[10,0]},"properties":{"id":"b","name":"b","yaw":0.0}}
        ]})";
    }
    void TearDown() override {std::filesystem::remove(file);}
};

TEST_F(P1Map, InvalidInitialFiles) {
    for(const auto& body:{"","{","{\"name\":\"missing\"}"}){
        write(body);
        RouteMap map("test",file);
        EXPECT_FALSE(map.isLoaded());
        EXPECT_TRUE(map.getMapData().graph.nodes.empty());
    }
}

TEST_F(P1Map, MissingEndpointRejectedByPlanner) {
    write(tiny("missing"));
    RouteMap map("test",file);
    ASSERT_TRUE(map.isLoaded());
    const auto graph=route_planner::toCore(map.getMapData().graph);
    ASSERT_EQ(graph.edges.size(),1u);
    EXPECT_EQ(graph.edges.front().end_node_id,65535);
    Planner p; RouteRequest q; RouteResponse reply;
    q.plantype=10; q.goal=pose(10);
    EXPECT_FALSE(p.route(q,graph,reply));
    RecordProperty("fault",p.current_fault_.label());
    EXPECT_EQ(p.current_fault_.code(),Code::GP3005_EDGE_ENDPOINT_OUT_OF_RANGE);
}

TEST_F(P1Map, ValidDamagedRecoveredDeletedRecreated) {
    namespace fs=std::filesystem;
    write(tiny());
    auto t=fs::last_write_time(file);
    RouteMap map("test",file);
    auto state=[&](auto key,bool loaded,size_t nodes,size_t edges) {
        const auto& g=map.getMapData().graph;
        RecordProperty(key, std::to_string(map.isLoaded())+"/"+std::to_string(g.nodes.size())+"/"+std::to_string(g.edges.size()));
        EXPECT_EQ(map.isLoaded(),loaded);
        EXPECT_EQ(g.nodes.size(),nodes);
        EXPECT_EQ(g.edges.size(),edges);
    };
    state("initial",true,2,1);
    write("{");
    fs::last_write_time(file,t+std::chrono::seconds(2));
    map.checkFileChange();
    state("damaged",false,2,1);
    ASSERT_FALSE(map.getError().empty());
    fs::copy_file("src/route_map_server/test/map4.json",file,fs::copy_options::overwrite_existing);
    fs::last_write_time(file,t+std::chrono::seconds(4));
    map.checkFileChange();
    const size_t n=map.getMapData().graph.edges.size();
    EXPECT_GT(n,0u);
    state("recovered",true,27,n);
    fs::remove(file);
    map.checkFileChange();
    state("deleted",false,0,0);
    write(tiny());
    map.checkFileChange();
    state("recreated",true,2,1);
}

TEST_F(P1Map, CityStyleShapeAndWeightOverride) {
    write(tiny());
    RouteMap map("test",file);
    ASSERT_TRUE(map.isLoaded());
    auto graph=route_planner::toCore(map.getMapData().graph);
    ASSERT_EQ(graph.edges.size(),1u);
    EXPECT_DOUBLE_EQ(graph.edges[0].weight,25);
    Planner p; RouteRequest q; RouteResponse reply;
    q.plantype=10; q.goal=pose(10);
    ASSERT_TRUE(p.route(q,graph,reply));
    ASSERT_EQ(reply.routepath.curves.size(),1u);
    const auto& limit=reply.routepath.curves[0].limit;
    EXPECT_EQ(limit.right_lanenum,0);
    EXPECT_EQ(limit.left_lanenum,0);
    EXPECT_EQ(limit.direct,3);
    EXPECT_DOUBLE_EQ(limit.lanewidth,2.5);
    RecordProperty("edge_summary","ab: weight=25, L=0, R=0, lane=2.5, direct=3");
}
}  // namespace
