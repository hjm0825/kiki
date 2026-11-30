int32 NONE=0
int32 POINTS=1
int32 LINE=2
int32 ARC=3

int32 type
uint8 id
geometry_msgs/Point[] points
geometry_msgs/Quaternion[] orientations
string name
float32 resolution

sta_common_msgs/Node startnode

sta_common_msgs/Node endnode

float64[] params

sta_common_msgs/NavLimit limit