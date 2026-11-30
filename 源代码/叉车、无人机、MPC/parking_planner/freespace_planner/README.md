# freespace_planner

Parking planner using Hybrid A* algorithm.

## How to Build

```bash
# In your catkin workspace
cd ~/catkin_ws/src
git clone xxx/freespace_planner.git
cd ../
catkin_make
```

## How to Run

### Parking Planner Service

```bash
# Terminal 1
roslaunch freespace_planner freespace_planner.launch

# Terminal 2
roslaunch freespace_planner parking_simulator.launch
```

## Parameters

* `~planner_type`: Type of planner to use, "hybrid_astar" (default), "hook", or "clamp".
* `~use_rough_astar`: Whether to use rough A* for initial path estimation, true (default) or false.
* `~use_smooth_planner`: Whether to smooth the path, true (default) or false.
* `~use_vel_planner`: Whether to calculate velocity profiles, true (default) or false.
* `~enable_visualization`: Whether to enable visualization, true or false (default).
* `~service_name`: Name of the planning service, "/freespace_planner/plan" (default).

## Services

* `~plan` ([ld_freespace_planning_srvs/GetTrajectory](https://github.com/guyutongxue/ld_freespace_planning_srvs/blob/main/srv/GetTrajectory.srv)): Plan a parking trajectory given start pose, goal pose and obstacle map.

## Visualization

The planner publishes visualization markers to the following topics:

* `/visualization/obstacle_map` ([nav_msgs/OccupancyGrid](http://docs.ros.org/en/api/nav_msgs/html/msg/OccupancyGrid.html)): Obstacle map.
* `/visualization/start_pose` ([geometry_msgs/PoseStamped](http://docs.ros.org/en/api/geometry_msgs/html/msg/PoseStamped.html)): Start pose.
* `/visualization/goal_pose` ([geometry_msgs/PoseStamped](http://docs.ros.org/en/api/geometry_msgs/html/msg/PoseStamped.html)): Goal pose.
* `/visualization/trajectory_path` ([nav_msgs/Path](http://docs.ros.org/en/api/nav_msgs/html/msg/Path.html)): Planned trajectory.
* `/visualization/markers` ([visualization_msgs/MarkerArray](http://docs.ros.org/en/api/visualization_msgs/html/msg/MarkerArray.html)): Comprehensive markers (start arrow, goal arrow, trajectory points, vehicle contour).

To visualize in RViz, set Fixed Frame to "map", and add displays for the topics above.
