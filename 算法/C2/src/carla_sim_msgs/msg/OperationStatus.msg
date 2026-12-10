uint8 QUEUED=0
uint8 APPLYING=1
uint8 SUCCEEDED=2
uint8 FAILED=3

std_msgs/Header header
string operation_id
uint8 state
uint64 scene_epoch
string error_code
string message
geometry_msgs/PoseStamped effective_pose
string report_path
string object_id
uint64 actor_id
string motion_id
