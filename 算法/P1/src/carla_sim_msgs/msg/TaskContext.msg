std_msgs/Header header

uint8 IDLE=0
uint8 TASK_ACCEPTED=1
uint8 GLOBAL_PLANNING=2
uint8 WAITING_LOCAL_TRAJECTORY=3
uint8 CONTROLLER_ACTIVE=4
uint8 VEHICLE_MOVING=5
uint8 OBSTACLE_STOPPED=6
uint8 STOPPING=7
uint8 SUCCEEDED=8
uint8 FAILED=9
uint8 CANCELED=10
uint8 PAUSING=11
uint8 PAUSED=12

uint64 scene_epoch
string task_id
bool control_allowed
string action_goal_uuid
geometry_msgs/PoseStamped goal
uint8 phase_code
string phase
float32 phase_elapsed_seconds
string phase_detail
