uint16 id
string name
uint8 plan_type # 0:route plan   1:free plan  2:file plan
uint8 control_type # 0:auto   1:pursuit  3:dwa  4:mpc
uint8 direct #行走方向 1:前进 2:后退
uint8 chassistype #10:diff_wheel_robot  20:vehicle
uint8 obstype #0:避停  1:自由绕障 2:路网绕障
uint8 left_lanenum #起点到终点为方向，左侧车道线数量
uint8 right_lanenum #起点到终点为方向，右侧车道线数量
float64 lanewidth #两个车道线之间的距离
uint8 runtype #0：正向走，朝向为正，1：正向走，朝向为负，2：反向走，朝向为正，3：反向走，朝向为负


#for vehicle
float64 maxthrottle
float64 minthrottle

float64 maxbrake
float64 minbrake

float64 maxsteer
float64 minsteer

uint8 maxgear
uint8 mingear

#for robot
float64 maxspeed
float64 minspeed

float64 maxtheta
float64 mintheta

float64 rotatevel #原地旋转速度

float64 xy_tolerance
float64 theta_tolerance

float64 slowdis #减速距离 
float64 followdis #跟点的距离
float64 obscost #

float64 obstime
float64 replantime

string pathfile
string type
string linetype

sta_common_msgs/SelfDefine[] other



