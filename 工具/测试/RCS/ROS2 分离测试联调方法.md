ros2.0 move_base调试：

杀节点：

pkill -f route_map_server mid_trans_node route_planner route_planner_node route_planner_node_clock

ros2 node list

启动全局规划：

cd /opt/leador/hjm/

source install/setup.bash

ros2 launch route_planner route_planner.launch

启动决策:

cd /opt/leador/hjm/

source install/setup.bash

ros2 launch move_base move_base.launch

启动局部规划:

cd /opt/leador/hjm/

source install/setup.bash

ros2 launch local_path_planner local_path_planner.launch.py debug_enable_1:=0 debug_enable_2:=1

启动mid_trans:

ros2 run mid_trans mid_trans_node

发送目标点（单点）：

ros2 topic pub --once /move_base_simple/goal geometry_msgs/msg/PoseStamped "{header: {frame_id: 'map', stamp: {sec: 0, nanosec: 0}}, pose: {position: {x: 41.398, y: -8.603, z: 0.0}, orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}}}"

ps -ef | grep -E "move_base|ros2 launch" | grep -v grep
ls -l ~/.ros/log/latest
find ~/.ros/log/latest -type f | grep move_base
tail -f ~/.ros/log/latest/*move_base*

tail -f /root/.ros/log/move_base_1051_58141.log
