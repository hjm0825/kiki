std_msgs/Header header	#消息头	
float64 lat	#纬度	北纬，单位：度
float64 lat_std	#纬度置信度
float64 lon	#经度	东经，单位：度
float64 lon_std	#经度置信度
float64 alt #高度   单位：m
float64 alt_std	#高度置信度
float64 base_len #基线长度  单位：m
float64 speed	#速度	单位：km/h
float64 speed_std	#速度置信度
float64 heading	#方向角	单位：度  真北坐标系
float64 heading_std	#方向角置信度
float64 pitch	#俯仰角	单位：度
float64 pitch_std	#俯仰角置信度
float64 roll	#横滚角	单位：度
float64 roll_std	#横滚角置信度
int16 sat_cnt	#卫星数	
int16 loc_status	#定位状态: GPS状态， 0初始化， 1单点定位， 2码差分， 3无效PPS， 4固定解，
                      # 5浮点解， 6正在估算 7，人工输入固定值， 8模拟模式， 9WAAS差分
#备用参数
float64 p1
float64 p2
float64 p3
float64 p4
float64 p5
float64 p6

