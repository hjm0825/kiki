string id

string name
string category
float64 safety_distance
float64 height
uint16 stage #静态障碍物生效条件，0: 默认，不起作用；1：以此为终点时生效，2:通过时生效，

uint16 type #0：无效区域，1:可行区域，2：禁行区域 ,3:路口范围， 4：限速区域

geometry_msgs/Point[] points
geometry_msgs/Quaternion[] orientations

sta_nav_msgs/SelfDefine[] other
