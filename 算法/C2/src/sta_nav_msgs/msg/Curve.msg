int32 NONE=0
int32 POINTS=1
int32 LINE=2
int32 ARC=3

int32 type
string id
geometry_msgs/Point[] points
geometry_msgs/Quaternion[] orientations
float64[] curs #曲率
float64[] vels #速度

uint8[] llanenum #左车道数目
uint8[] rlanenum #右车道数目
float64[] lanewidth #车道线宽度
string name
float32 resolution

sta_nav_msgs/Node startnode

sta_nav_msgs/Node endnode

float64[] params

sta_common_msgs/NavLimit limit
