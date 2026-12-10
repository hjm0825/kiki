// Exact legacy full-raster oracle for the authorized collision-area optimization.
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include "local_path_planner/local_path_planner.h"
namespace {
using LP = local_path_planner::LocalPathPlanner;
using Path = std::vector<geometry_msgs::msg::PoseStamped>;
using Clock = std::chrono::steady_clock;
template<class Tag, auto Member> struct Access {friend auto access(Tag) {return Member;}};
#define MEMBER(Tag, Name) struct Tag {friend auto access(Tag);}; template struct Access<Tag, &LP::Name>
MEMBER(Grid, gridmapCallback);
MEMBER(Map, cv_map_);
MEMBER(XY, XY2map);
MEMBER(Direct, direct_);
MEMBER(Start, check_obs_start_index_);
MEMBER(PointCheck, cv_getPointObs);
MEMBER(PathCheck, cv_checkPathObs);
#undef MEMBER
void require(bool ok, const char *why) {if (!ok) throw std::runtime_error(why);}
double micros(Clock::time_point t) {return std::chrono::duration<double, std::micro>(Clock::now()-t).count();}
struct Timing {double clear=0, draw=0, intersect=0, production=0, reference=0; int checks=0;};
// Deliberately retains the old full-map clear, rasterization, AND and sum.
std::pair<int,bool> reference(LP &p, const Path &path, double left, double right,
                            double length, double back, Timing &time) {
  const auto started = Clock::now();
  const cv::Mat &map = p.*access(Map{});
  cv::Mat canvas = cv::Mat::zeros(map.size(), CV_8U);
  cv::Mat united = cv::Mat::zeros(map.size(), CV_8U), overlap;
  int first=-1;
  for (int i=p.*access(Start{}); i<static_cast<int>(path.size()); i+=10) {
    const auto &pose=path[i].pose;
    if (((p.*access(Direct{})) == 2 ? pose.position.x > 0 : pose.position.x < 0) &&
        std::abs(pose.position.y)<1.0) continue;
    const double yaw=tf2::getYaw(pose.orientation), x=pose.position.x, y=pose.position.y;
    std::vector<cv::Point> pts{
      (p.*access(XY{}))(x,y,yaw,-back,left),
      (p.*access(XY{}))(x,y,yaw,length-back,left),
      (p.*access(XY{}))(x,y,yaw,length-back,-right),
      (p.*access(XY{}))(x,y,yaw,-back,-right)};
    std::vector<std::vector<cv::Point>> contours{pts};
    auto tick=Clock::now(); canvas.setTo(0); time.clear+=micros(tick);
    tick=Clock::now(); cv::drawContours(canvas,contours,-1,cv::Scalar(255),-1);
    time.draw+=micros(tick);
    tick=Clock::now(); cv::bitwise_and(canvas,map,overlap); const double sum=cv::sum(overlap)[0];
    time.intersect+=micros(tick);
    if (first<0 && sum>250) first=i;
    // Separate draws preserve union semantics for overlapping footprints.
    cv::drawContours(united,contours,-1,cv::Scalar(255),-1);
  }
  cv::bitwise_and(united,map,overlap);
  const bool collides=cv::sum(overlap)[0]>250;
  time.reference+=micros(started);
  return {first,collides};
}
void compare(LP &p, const Path &path, double left,double right,Timing &time) {
  const auto expected=reference(p,path,left,right,4.791780,1.009484,time);
  const auto tick=Clock::now();
  const int first=(p.*access(PointCheck{}))(path,left,right,4.791780,1.009484);
  const bool collision=(p.*access(PathCheck{}))(path,left,right,4.791780,1.009484);
  time.production+=micros(tick); ++time.checks;
  require(first==expected.first,"ROI changed first collision index");
  require(collision==expected.second,"ROI changed path collision result");
}
geometry_msgs::msg::PoseStamped point(double x,double y,double yaw) {
  geometry_msgs::msg::PoseStamped p;p.pose.position.x=x;p.pose.position.y=y;
  tf2::Quaternion q;q.setRPY(0,0,yaw);p.pose.orientation=tf2::toMsg(q);return p;
}
void report(const char *name,const Timing &t) {
  std::cout<<"COLLISION_TIMING "<<name<<" checks="<<t.checks
    <<" production_us="<<t.production<<" reference_us="<<t.reference
    <<" legacy_clear_us="<<t.clear<<" legacy_draw_us="<<t.draw
    <<" legacy_and_sum_us="<<t.intersect<<std::endl;
}
}  // namespace
void runCollisionConsistencyRegression() {
  rclcpp::NodeOptions options;options.parameter_overrides({
    rclcpp::Parameter("dynamic_decision_adapter.enabled",false),
    rclcpp::Parameter("narrow_adapter.enabled",false),rclcpp::Parameter("vehicle.chassis_type",20)});
  auto node=std::make_shared<rclcpp::Node>("et8_collision_consistency",options);
  auto tf=std::make_shared<tf2_ros::Buffer>(node->get_clock());LP p;p.initialize("et8_collision_consistency",node,tf);
  auto grid=std::make_shared<nav_msgs::msg::OccupancyGrid>();
  grid->header.frame_id="base_link";grid->info.origin.orientation.w=1;
  grid->info.width=240;grid->info.height=160;grid->info.resolution=0.1;
  grid->info.origin.position.x=-8;grid->info.origin.position.y=-8;
  Timing finite;
  for (int occupancy : {0,1,2}) {
    grid->data.assign(240*160,0);
    if (occupancy==1) {
      // Includes clipped border footprints and small interior obstacles.
      for(int row=0;row<160;++row) grid->data[row*240]=100;
      for(int col=0;col<240;++col) grid->data[159*240+col]=100;
      for(int row=75;row<85;++row) for(int col=100;col<103;++col) grid->data[row*240+col]=100;
    }
    if (occupancy==2) for(size_t i=0;i<grid->data.size();++i) grid->data[i]=(i%173==0)?100:((i%31==0)?-1:0);
    (p.*access(Grid{}))(grid);
    for(int direction : {1,2}) for(int start : {0,3}) for(double yaw : {0.0,0.37,1.5707963267948966}) {
      p.*access(Direct{})=direction;p.*access(Start{})=start;
      Path path;for(int i=0;i<51;++i) path.push_back(point(-10+i*0.55,-8+i*0.31,yaw));
      compare(p,path,1.18,0.98,finite);
      compare(p,{},0.07,0.07,finite);
      Path clipped{point(100,100,yaw)};compare(p,clipped,0.07,0.07,finite);
    }
  }
  // A single occupied pixel in the intersection must survive repeated draws.
  grid->data.assign(240*160,0);grid->data[80*240+80]=100;
  (p.*access(Grid{}))(grid);p.*access(Direct{})=1;p.*access(Start{})=0;
  Path overlapping(11,point(0,0,0));
  compare(p,overlapping,1.18,0.98,finite);
  require((p.*access(PointCheck{}))(overlapping,1.18,0.98,4.791780,1.009484)==0 &&
    (p.*access(PathCheck{}))(overlapping,1.18,0.98,4.791780,1.009484),
    "overlapping footprints erased the only occupied intersection pixel");
  report("finite_empty_occupied_clipped_rotated_forward_reverse",finite);
  if(const char *file=std::getenv("ET8_COLLISION_FIXTURE")) {
    std::ifstream in(file);require(bool(in),"recorded collision fixture missing");
    in>>grid->info.width>>grid->info.height>>grid->info.resolution
      >>grid->info.origin.position.x>>grid->info.origin.position.y;
    require(grid->info.width>0&&grid->info.height>0&&grid->info.width<=4000&&grid->info.height<=4000,"fixture grid bounds");
    grid->data.resize(static_cast<size_t>(grid->info.width)*grid->info.height);
    for(auto &v:grid->data){int value;in>>value;v=static_cast<int8_t>(value);}
    size_t n;in>>n;require(n<=1000,"fixture path bound");Path path;
    for(size_t i=0;i<n;++i){double x,y,yaw;in>>x>>y>>yaw;path.push_back(point(x,y,yaw));}
    require(bool(in),"truncated recorded fixture");(p.*access(Grid{}))(grid);
    p.*access(Direct{})=1;p.*access(Start{})=0;Timing recorded;
    for(int repeat=0;repeat<12;++repeat) {
      compare(p,path,1.181725,1.181725,recorded);
      compare(p,path,0.07,0.07,recorded);
    }
    report("recorded_static07_grid_path",recorded);
  }
  std::cout<<"PASS legacy full-raster parity: collision bool and first index"<<std::endl;
}
