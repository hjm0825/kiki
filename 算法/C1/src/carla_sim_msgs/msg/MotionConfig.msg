# Scenario motion only; not ego planning. route[0] is initial_pose XY.
string object_id
string kind
string blueprint_id
geometry_msgs/PoseStamped initial_pose
geometry_msgs/Point[] route
float64 initial_speed_mps
float64 acceleration_mps2
float64 maximum_speed_mps
