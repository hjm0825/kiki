#include <route_planner/route_planner.h>
#include <stdio.h>


int main(int argc, char** argv){
  ros::init(argc, argv, "route_planner_test");
  route_planner::RoutePlanner route_plan;
  tf::TransformListener tf(ros::Duration(10));
  route_plan.initialize("route_planner_test",&tf);
//   move_base::MoveBase move_base( tf );

//   //ros::MultiThreadedSpinner s;
  ros::spin();

  return(0);
}
