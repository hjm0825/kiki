std_msgs/Header header

uint8 type #1:robot 2:vehicle
# 非负数，单位km/h
float64 throttle

# 比例值 0~1
float64 brake

# 左正右负，单位弧度
float64 steer

uint8 NO_COMMAND=0 #无命令
uint8 NEUTRAL=1 #空挡
uint8 FORWARD=2 #前进
uint8 REVERSE=3 #后退
uint8 gears

geometry_msgs/Twist cmd_vel

