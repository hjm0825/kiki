string id

string name

uint16 start_node_id

uint16 end_node_id

string start_id

string end_id

float64 weight

float64 roadwidth

float64 radius

# int32 NONE=0
# int32 POINTS=1
# int32 LINE=2
# int32 ARC=3
# int32 pathfile=5
int32 type

geometry_msgs/Point[] points
geometry_msgs/Quaternion[] orientations 

float64[] params # [0]:center.x [1]:center.y [2]:radius of arc

sta_common_msgs/NavLimit limit

