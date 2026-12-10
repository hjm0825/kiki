std_msgs/Header header	#消息头	

geometry_msgs/PoseStamped vehicle_pose	#机器人位姿（相对坐标系）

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

# 线速度(有正负)，单位 m/s
float64 speed_line

# 角速度，单位 rad/s
float64 speed_theta

#uint8 battery_left	#电量	百分比
#float32 battery_votagle	#电压	单位：V
#float32 battery_current	#放电总电流	单位：A
#uint8 battery_healthy	#电池健康状态	暂时不用

uint8 run_state #行走状态 1:行走 2:暂停 3:停止

float64 lat	#纬度	北纬，单位：度
float64 lon	#经度	东经，单位：度
float32 alt #高度   单位：m
float32 base_len #基线长度  单位：m
float32 heading	#方向角	单位：度  真北坐标系
int16 sat_cnt	#卫星数	
int16 loc_status	#定位状态: GPS状态， -1纯激光定位， 0初始化， 1单点定位， 2码差分， 3无效PPS， 4固定解，
                      # 5浮点解， 6正在估算 7，人工输入固定值， 8模拟模式， 9WAAS差分
