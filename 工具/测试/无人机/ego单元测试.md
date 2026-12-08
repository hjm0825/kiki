录制bag
rosbag record -O ego_case_01.bag \
  /tf \
  /tf_static \
  /map_generator/global_cloud \
  /pcl_render_node/cloud \
  /grid_map/occupancy \
  /grid_map/occupancy_inflate \
  /planning/bspline \
  /planning/pos_cmd \
  /visual_slam/odom \
  /odom_visualization/path \
  /odom_visualization/robot \
  /ego_planner_node/goal_point \
  /ego_planner_node/global_list \
  /ego_planner_node/init_list \
  /ego_planner_node/optimal_list \
  /ego_planner_node/a_star_list \
  /waypoint_generator/waypoints \
  /waypoint_generator/waypoints_vis \
  /move_base_simple/goal