uint8 PLANNING_STAGE=0
uint8 CONTROL_STAGE=1

int32 ERROR_NONE=0
int32 ERROR_PATH_OR_LOCALIZATION=3
int32 ERROR_OBSTACLE_STOP=4
int32 ERROR_LOCALIZATION_JUMP=12
int32 ERROR_GRIDMAP_TIMEOUT=14
int32 ERROR_EMERGENCY_STOP=18
int32 ERROR_INTERNAL_COMPUTE=100

std_msgs/Header header
uint8 result_stage
bool goal_reached
int32 error_code
int32 plan_status
float64 plan_speed
nav_msgs/Path local_path
int32 vehicle_point_index
int32 obstacle_index
float64 obstacle_distance
bool is_bypass
bool compute_result_valid
bool compute_success
builtin_interfaces/Time compute_stamp
uint64 compute_sequence
