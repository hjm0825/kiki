# 消息头
std_msgs/Header header

# 遇障状态: 1：正常，0：有障碍物
int8 pavement

# 电池单体电压 (12个单体)
float64[12] bat_cell_vot

# 电池最高温度
float64 bat_max_temp

# 电源状态
int8 power

# 红外状态
int8 infrared

# 箱体温度
float64 box_temp

# 迷航警告; 0：迷航，1：未迷航
int8 stray

# 充电状态; 1：充电，0：未充电
int8 charging