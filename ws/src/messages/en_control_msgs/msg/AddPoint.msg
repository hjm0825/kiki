# 消息头
std_msgs/Header header

# 点位类型标识
bool is_site          # 停靠点
bool is_corner        # 拐点
bool is_charge_room   # 充电站
bool is_charge_pile   # 充电桩
bool is_free_point    # 自由导航点

# 点位坐标信息（单位：米，弧度）
float64 x             # 到达该点的x坐标（单位：米）
float64 y             # 到达该点的y坐标（单位：米）
float64 yaw           # 到达该点的朝向角（单位：弧度）