// Regression for native ET8 static-04 message7110. corner-input.csv contains
// reference XY/yaw, reconstructed raw offsets, and original faulty output XY.
// The retained prefix through index78 is the unchanged old path; the rest is
// the old linear candidate. Only that retained prefix supplies derivatives.
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include "local_path_planner/local_path_planner.h"
#include "local_path_planner/offset_transition.hpp"

namespace {
using LP=local_path_planner::LocalPathPlanner;
using Poses=std::vector<geometry_msgs::msg::PoseStamped>;
template<class Tag,auto Member> struct Access {friend auto access(Tag){return Member;}};
#define MEMBER(Tag,Name) struct Tag {friend auto access(Tag);}; template struct Access<Tag,&LP::Name>
MEMBER(Connect,checkAvoidanceConnection);
MEMBER(Geometry,checkOffsetGeometry);
MEMBER(Back,creatBackLine);
MEMBER(Grid,gridmapCallback);
MEMBER(Current,current_pose_);
MEMBER(Active,global_plan_);
MEMBER(Near,point_index_nearest);
MEMBER(Chassis,chassistype_);
struct Check {friend auto access(Check);};
template struct Access<Check,static_cast<bool(LP::*)(const Poses&,std::vector<double>&,Poses&,int,int)>(&LP::check_line_ok)>;
void require(bool value,const char*message){if(!value)throw std::runtime_error(message);}
double maximumCurvature(const Poses&path){
  double result=0;
  for(size_t i=1;i+1<path.size();++i){
    auto a=path[i-1].pose.position,b=path[i].pose.position,c=path[i+1].pose.position;
    double ux=b.x-a.x,uy=b.y-a.y,vx=c.x-b.x,vy=c.y-b.y;
    double divisor=std::hypot(ux,uy)*std::hypot(vx,vy)*std::hypot(ux+vx,uy+vy);
    require(divisor>1e-12,"degenerate output geometry");
    result=std::max(result,2*std::abs(ux*vy-uy*vx)/divisor);
  }
  return result;
}
}  // namespace

void runAvoidanceRegression(){
  // Pure boundary contract: nonuniform samples and nonzero initial tangent.
  std::vector<double> arc{0,0.03,0.1,0.2,0.5,1,2,3,5,8,10};
  std::vector<double> old;for(double x:arc)old.push_back(0.2+0.1*x+0.02*x*x);
  std::vector<double> connected;
  require(local_path_planner::connectOffset(arc,old,3,9,2.4,connected),"valid polynomial rejected");
  for(int i=0;i<=3;++i)require(connected[i]==old[i],"retained prefix changed");
  require(connected[9]==2.4&&connected[10]==2.4,"constant tail not preserved");
  auto saved=connected;auto invalid=arc;invalid[5]=invalid[4];
  require(!local_path_planner::connectOffset(invalid,old,3,9,2.4,connected)&&connected==saved,
    "invalid arc changed result");

  Poses reference;std::vector<double> previous;
  std::ifstream file(std::filesystem::path(__FILE__).parent_path()/"corner-input.csv");
  require(bool(file),"recorded geometry fixture missing");std::string line;std::getline(file,line);
  while(std::getline(file,line)){
    for(auto&c:line) {
      if(c==',') c=' ';
    }
    std::istringstream row(line);
    double x,y,yaw,d,ex,ey;require(bool(row>>x>>y>>yaw>>d>>ex>>ey),"bad geometry fixture");
    geometry_msgs::msg::PoseStamped p;p.pose.position.x=x;p.pose.position.y=y;
    tf2::Quaternion q;q.setRPY(0,0,yaw);p.pose.orientation=tf2::toMsg(q);
    reference.push_back(p);previous.push_back(d);
  }
  require(reference.size()==300,"fixture size changed");
  rclcpp::NodeOptions options;
  options.parameter_overrides({rclcpp::Parameter("dynamic_decision_adapter.enabled",false),
    rclcpp::Parameter("narrow_adapter.enabled",false),rclcpp::Parameter("vehicle.chassis_type",20),
    rclcpp::Parameter("vehicle.wheel_base",3.004646),rclcpp::Parameter("vehicle.vehicle_width",2.163450),
    rclcpp::Parameter("vehicle.vehicle_length",4.791780),rclcpp::Parameter("vehicle.base_link2back",1.009484)});
  auto node=std::make_shared<rclcpp::Node>("et8_avoidance_fixture",options);
  auto tf=std::make_shared<tf2_ros::Buffer>(node->get_clock());LP planner;
  planner.initialize("et8_avoidance_fixture",node,tf);
  LP::Curve route;route.type=1;route.resolution=0.05;route.limit.direct=3;
  route.limit.obstype=1;route.limit.maxspeed=0.5;route.limit.lanewidth=3.0;
  route.limit.left_lanenum=2;route.limit.right_lanenum=2;
  for(auto&p:reference){route.points.push_back(p.pose.position);route.orientations.push_back(p.pose.orientation);
    route.curs.push_back(0);route.vels.push_back(0.5);route.llanenum.push_back(2);route.rlanenum.push_back(2);route.lanewidth.push_back(3);}
  require(planner.setPlan(route),"recorded reference route rejected");
  planner.*access(Current{})=reference.front().pose;planner.*access(Near{})=0;
  auto grid=std::make_shared<nav_msgs::msg::OccupancyGrid>();grid->header.frame_id="base_link";
  grid->info.width=800;grid->info.height=800;grid->info.resolution=0.1;
  grid->info.origin.position.x=-40;grid->info.origin.position.y=-40;grid->info.origin.orientation.w=1;
  grid->data.assign(640000,0);(planner.*access(Grid{}))(grid);
  const double bound=std::tan(0.758)/3.004646;
  Poses result;std::vector<double> offsets;
  for(double sign:{1.0,-1.0}){
    auto seed=previous;for(auto&d:seed)d*=sign;
    require((planner.*access(Connect{}))(reference,seed,sign*2.4,78,180,offsets,result),
      "recorded opposite-tangent candidate could not generate a feasible connection");
    require(result.size()==300&&offsets.front()==seed.front()&&offsets[180]==sign*2.4,
      "connection changed points/indices/endpoints");
    require(maximumCurvature(result)<=bound+1e-8,"connection exceeds vehicle steering geometry");
    std::cout<<"PASS native opposite-tangent connection sign="<<sign<<" max_curvature="<<maximumCurvature(result)<<std::endl;
  }
  // Collision check must still reject a real occupied cell at a generated pose.
  const auto p=result[140].pose.position;const auto origin=reference.front().pose.position;
  const double yaw=tf2::getYaw(reference.front().pose.orientation);
  double dx=p.x-origin.x,dy=p.y-origin.y;
  int cx=static_cast<int>((std::cos(yaw)*dx+std::sin(yaw)*dy+40)/0.1);
  int cy=static_cast<int>((-std::sin(yaw)*dx+std::cos(yaw)*dy+40)/0.1);
  require(cx>0&&cy>0&&cx<800&&cy<800,"collision fixture outside grid");
  grid->data[cy*800+cx]=100;(planner.*access(Grid{}))(grid);
  Poses rejected;auto copy=offsets;
  require(!(planner.*access(Check{}))(reference,copy,rejected,180,300),"new path bypassed original collision check");
  grid->data.assign(640000,100);(planner.*access(Grid{}))(grid);
  auto saved_offsets=offsets;auto saved_path=result;
  require(!(planner.*access(Connect{}))(reference,previous,2.4,78,180,offsets,result),"blocked candidate reported success");
  require(offsets==saved_offsets&&result==saved_path,"failed connection overwrote prior result");
  grid->data.assign(640000,0);(planner.*access(Grid{}))(grid);
  require(!(planner.*access(Connect{}))(reference,previous,20,78,180,offsets,result),"lateral overshoot accepted");
  require(!(planner.*access(Connect{}))(reference,previous,2.4,2,3,offsets,result),"too-short car transition accepted");
  // Actual return generator must recover to zero while keeping its clearance prefix.
  offsets.assign(300,2.4);
  require((planner.*access(Back{}))(reference,offsets,result)==1,"native return did not generate a feasible path");
  require(offsets.front()==2.4&&offsets.back()==0&&maximumCurvature(result)<=bound+1e-8,
    "return endpoints or geometry invalid");
  // Window slide on an already feasible constant-offset prefix: retain the
  // previously driven point and extend the next window with a feasible route.
  auto active=result;planner.*access(Active{})=active;planner.*access(Near{})=1;
  Poses shifted(reference.begin()+1,reference.end());
  auto last=reference.back();auto prev=reference[reference.size()-2];
  last.pose.position.x+=last.pose.position.x-prev.pose.position.x;
  last.pose.position.y+=last.pose.position.y-prev.pose.position.y;shifted.push_back(last);
  std::vector<double> shifted_offset(offsets.begin()+1,offsets.end());shifted_offset.push_back(0);
  require((planner.*access(Geometry{}))(shifted,shifted_offset),"sliding window lost prefix continuity");
  planner.*access(Chassis{})=10;
  require((planner.*access(Geometry{}))(reference,previous),"car radius incorrectly imposed on differential chassis");
  std::cout<<"PASS native collision rejection, blocked result preservation, finite geometry, return and window-prefix checks"<<std::endl;
}
