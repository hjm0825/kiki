# 消息头
std_msgs/Header header

# 机器人位姿（相对坐标系）
geometry_msgs/PoseStamped vehicle_pose

# 位置和方向信息
float64 x
float64 y
float64 car_direction

# 速度信息（单位：mm/s，非负数）
float64 car_speed
float64 fl_speed
float64 fr_speed
float64 rl_speed
float64 rr_speed

# 轮胎比例值 0~1
float64 fl_tire
float64 fr_tire
float64 rl_tire
float64 rr_tire

# 控制模式
int8 mode

# 地图名称
string map_name

# 电气信息
float64 voltage
float64 odometry
float64 current