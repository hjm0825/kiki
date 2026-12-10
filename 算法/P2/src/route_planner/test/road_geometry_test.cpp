#include <gtest/gtest.h>
#include <route_planner/road_geometry.h>
#include <route_planner/route_planner.h>
#include <route_planner/plan_validation.h>
#include <route_planner/diagnostic_classification.h>
#include <limits>
using namespace route_planner;
namespace {
geometry_msgs::msg::Point point(double x,double y,double z=0) {
  geometry_msgs::msg::Point p;p.x=x;p.y=y;p.z=z;return p;
}
sta_nav_msgs::msg::GeometryGraph graph(int type=2) {
  sta_nav_msgs::msg::GeometryGraph g;
  sta_nav_msgs::msg::Node a,b;a.id="a";b.id="b";a.point=point(0,0);b.point=point(10,0);
  a.orientation.w=b.orientation.w=1;g.nodes={a,b};
  sta_nav_msgs::msg::Edge e;e.id="road";e.type=type;e.start_node_id=0;e.end_node_id=1;
  e.limit.direct=108;e.limit.lanewidth=2;e.weight=100;
  if(type==1){e.points={a.point,point(4,0),b.point};e.orientations={a.orientation,a.orientation,b.orientation};}
  g.edges={e};return g;
}
TEST(RoadGeometry, NewMapFaultsAreDegraded) {
  EXPECT_STREQ(diagnosticHealth(planning_fault::PlanErrorCode::GP3015_INVALID_ROAD_WIDTH),"DEGRADED");
  EXPECT_STREQ(diagnosticHealth(planning_fault::PlanErrorCode::GP3016_DEGENERATE_ROAD_GEOMETRY),"DEGRADED");
}
TEST(RoadGeometry, FiniteAsymmetricRoadAndBoundary) {
  auto g=graph();g.edges[0].limit.left_lanenum=1;
  EXPECT_TRUE(projectRoad(g,g.edges[0],point(5,3)).valid);
  EXPECT_TRUE(projectRoad(g,g.edges[0],point(5,-1)).valid);
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(5,3.000001)).valid);
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(5,-1.000001)).valid);
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(-0.001,0)).valid);
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(10.001,0)).valid);
  std::swap(g.edges[0].start_node_id,g.edges[0].end_node_id);
  EXPECT_TRUE(projectRoad(g,g.edges[0],point(5,-3)).valid);
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(5,2)).valid);
}
TEST(RoadGeometry, InternalBendUsesFiniteSegmentUnion) {
  auto g=graph(1);g.nodes[1].point=point(1,1);
  g.edges[0].points={point(0,0),point(1,0),point(1,1)};
  auto q=projectRoad(g,g.edges[0],point(1.1,-.1));
  EXPECT_FALSE(q.valid); // neither finite strip contains this outer corner
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(1.8,-.8)).valid);
  EXPECT_TRUE(projectRoad(g,g.edges[0],point(.9,.1)).valid);
}
TEST(RoadGeometry, DenseSamplesCannotExtendTrueEndpoints) {
  auto g=graph(1);g.nodes[1].point=point(1,0);
  g.edges[0].points={point(0,0),point(.1,0),point(.9,0),point(1,0)};
  g.edges[0].orientations.resize(4);
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(-.1,0)).valid);
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(1.1,0)).valid);
  EXPECT_TRUE(projectRoad(g,g.edges[0],point(0,1)).valid);
}
TEST(RoadGeometry, SplittingPreservesFiniteStripUnion) {
  auto before=graph(1);before.nodes[1].point=point(1,1);
  before.edges[0].points={point(0,0),point(1,0),point(1,1)};
  auto after=before;auto cut=projectRoad(after,after.edges[0],point(1,0));
  ASSERT_TRUE(cut.valid);attachRoad(after,0,cut,.1);
  for(double x:{-.1,0.,.5,1.,1.1}) for(double y:{-.1,0.,.5,1.,1.1}) {
    auto p=point(x,y);
    EXPECT_EQ(projectRoad(before,before.edges[0],p).valid,
              projectRoad(after,after.edges[0],p).valid || projectRoad(after,after.edges[1],p).valid);
  }
}
TEST(RoadGeometry, ContinuousSamplesAndWeightConservation) {
  auto g=graph(1);auto q=projectRoad(g,g.edges[0],point(2,0.5));ASSERT_TRUE(q.valid);
  EXPECT_DOUBLE_EQ(q.point.x,2);EXPECT_NEAR(q.fraction,0.2,1e-12);
  ASSERT_EQ(attachRoad(g,0,q,0.1),2);
  EXPECT_DOUBLE_EQ(g.edges[0].weight,20);EXPECT_DOUBLE_EQ(g.edges[1].weight,80);
  EXPECT_EQ(g.edges[0].points.size(),2u);EXPECT_EQ(g.edges[1].points.size(),3u);
  EXPECT_DOUBLE_EQ(g.edges[1].points.front().x,2);
  EXPECT_TRUE(validateRouteMap(g,"split").ok());
  q=projectRoad(g,g.edges[1],point(7,0));ASSERT_TRUE(q.valid);attachRoad(g,1,q,0.1);
  EXPECT_DOUBLE_EQ(g.edges[0].weight+g.edges[1].weight+g.edges[2].weight,100);
}
TEST(RoadGeometry, SampleVertexSplitHasNoDuplicatedEndpoint) {
  auto g=graph(1);auto q=projectRoad(g,g.edges[0],point(4,0));attachRoad(g,0,q,0.1);
  EXPECT_EQ(g.edges[0].points.size(),2u);EXPECT_EQ(g.edges[1].points.size(),2u);
  EXPECT_DOUBLE_EQ(g.edges[0].weight,40);EXPECT_DOUBLE_EQ(g.edges[1].weight,60);
}
TEST(RoadGeometry, ArcUsesSignedSweepAndArcLength) {
  auto g=graph(3);g.nodes[0].point=point(10,0);g.nodes[1].point=point(0,10);g.edges[0].params={0,0,10};
  auto q=projectRoad(g,g.edges[0],point(9*std::cos(M_PI/6),9*std::sin(M_PI/6)));
  ASSERT_TRUE(q.valid);EXPECT_NEAR(q.fraction,1.0/3,1e-12);EXPECT_NEAR(q.yaw,2*M_PI/3,1e-12);
  EXPECT_FALSE(projectRoad(g,g.edges[0],point(10,-0.1)).valid);
  attachRoad(g,0,q,0.1);EXPECT_NEAR(g.edges[0].weight,100.0/3,1e-10);
  EXPECT_DOUBLE_EQ(g.edges[0].weight+g.edges[1].weight,100);
  auto cw=graph(3);cw.nodes[0].point=point(0,10);cw.nodes[1].point=point(10,0);cw.edges[0].params={0,0,-10};
  auto r=projectRoad(cw,cw.edges[0],point(11/std::sqrt(2.0),11/std::sqrt(2.0)));
  ASSERT_TRUE(r.valid);EXPECT_NEAR(r.fraction,0.5,1e-12);EXPECT_NEAR(r.yaw,-M_PI/4,1e-12);
}
TEST(RoadGeometry, PermanentClosureSurvivesAllSplits) {
  for(int type:{1,2,3}) {
    auto g=graph(type);geometry_msgs::msg::Point p=point(2,0);
    if(type==3){g.nodes[0].point=point(10,0);g.nodes[1].point=point(0,10);g.edges[0].params={0,0,10};p=point(10/std::sqrt(2.0),10/std::sqrt(2.0));}
    g.edges[0].weight=1e13;auto q=projectRoad(g,g.edges[0],p);ASSERT_TRUE(q.valid);
    attachRoad(g,0,q,0.1);EXPECT_DOUBLE_EQ(g.edges[0].weight,1e13);EXPECT_DOUBLE_EQ(g.edges[1].weight,1e13);
  }
}
TEST(RoadGeometry, SnapUsesEuclideanDistanceAndNearestEndpoint) {
  auto g=graph();g.nodes[1].point=point(1,1);auto q=projectRoad(g,g.edges[0],point(.08,.08));
  EXPECT_EQ(attachRoad(g,0,q,.1),2); // old per-axis square would incorrectly snap
  auto shortg=graph();shortg.nodes[1].point=point(.15,0);
  q=projectRoad(shortg,shortg.edges[0],point(.09,0));EXPECT_EQ(attachRoad(shortg,0,q,.1),1);
  q=projectRoad(shortg,shortg.edges[0],point(.075,0));EXPECT_EQ(attachRoad(shortg,0,q,.1),0);
}
TEST(RoadGeometry, WidthAndDegenerateSamplesFailExplicitly) {
  for(double w:{0.0,-1.0,std::numeric_limits<double>::quiet_NaN()}) {
    auto g=graph();g.edges[0].limit.lanewidth=w;
    EXPECT_EQ(validateRouteMap(g,"test").code(),planning_fault::PlanErrorCode::GP3015_INVALID_ROAD_WIDTH);
  }
  auto g=graph(1);g.edges[0].points={point(0,0),point(0,0)};g.edges[0].orientations.resize(2);
  EXPECT_EQ(validateRouteMap(g,"test").code(),planning_fault::PlanErrorCode::GP3016_DEGENERATE_ROAD_GEOMETRY);
}
class Attachment : public ::testing::Test {
 protected:
  static void SetUpTestSuite(){int argc=0;char** argv=nullptr;rclcpp::init(argc,argv);}
  static void TearDownTestSuite(){rclcpp::shutdown();}
};
TEST_F(Attachment, TiesFollowTraversalAnd104YawIsPreserved) {
  RoutePlanner planner("r1_attachment");planner.chassistype_=20;planner.update_edge_dis_=0.1;
  auto g=graph();auto second=g.edges[0];second.id="second";second.limit.direct=109;
  g.edges[0].limit.direct=104;g.edges.push_back(second);
  geometry_msgs::msg::Pose p;p.position=point(2,.5);p.orientation.z=1;p.orientation.w=0;
  int node=-1;ASSERT_TRUE(planner.updateGraph(g,p,node,true));EXPECT_EQ(planner.current_edge_index_,0);
  auto h=graph();h.edges.push_back(h.edges[0]);h.edges[1].id="duplicate";
  p.orientation.z=0;p.orientation.w=1;ASSERT_TRUE(planner.updateGraph(h,p,node,true));EXPECT_EQ(planner.current_edge_index_,0);
}
TEST_F(Attachment, ScoreRetainedAndNoNearestNodeBypass) {
  RoutePlanner planner("r1_score");planner.chassistype_=20;planner.update_edge_dis_=0.1;
  auto g=graph();g.edges[0].limit.direct=104;
  auto second=g.edges[0];second.limit.direct=108;second.start_node_id=2;second.end_node_id=3;
  auto a=g.nodes[0],b=g.nodes[1];a.point.y=b.point.y=.5;g.nodes.push_back(a);g.nodes.push_back(b);g.edges.push_back(second);
  geometry_msgs::msg::Pose p;p.position=point(2,.1);p.orientation.w=1;int node=-1;
  ASSERT_TRUE(planner.updateGraph(g,p,node,true));EXPECT_EQ(planner.current_edge_index_,1);
  auto h=graph();p.position=point(-.01,0);EXPECT_FALSE(planner.updateGraph(h,p,node,true));
}
TEST_F(Attachment, ObstacleClosesOnlyAttachedWorkingSegmentsAndAllOverlaps) {
  RoutePlanner planner("r1_obstacle");auto g=graph(1);
  auto q=projectRoad(g,g.edges[0],point(2,0));attachRoad(g,0,q,.1);
  q=projectRoad(g,g.edges[1],point(7,0));attachRoad(g,1,q,.1);
  planner.obs_points_={Geolib::Point(8,.9)};
  ASSERT_TRUE(planner.updatepointcloudobstacle(g,{},{}));
  EXPECT_LT(g.edges[0].weight,1e7);EXPECT_LT(g.edges[1].weight,1e7);EXPECT_GE(g.edges[2].weight,1e7);
  auto h=graph();h.edges.push_back(h.edges[0]);planner.obs_points_={Geolib::Point(5,1)};
  ASSERT_TRUE(planner.updatepointcloudobstacle(h,{},{}));EXPECT_GE(h.edges[0].weight,1e7);EXPECT_GE(h.edges[1].weight,1e7);
}
}
