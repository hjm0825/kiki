std_msgs/Header header

# 位置信息
float64 x
float64 y

# 车辆方向
float64 car_direction

# 车辆速度（非负数，单位：mm/s）
float64 car_speed

# 控制模式
int8 mode

# 地图名称
string map_name

# 里程计信息
float64 odom

# 障碍物状态
bool obs