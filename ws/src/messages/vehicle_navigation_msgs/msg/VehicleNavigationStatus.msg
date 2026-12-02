# VehicleNavigationStatus.msg
std_msgs/Header header    # 标准头，包含时间戳和坐标系
uint8 status     # 枚举值，对应五种状态
string task_id   # 当前运行的任务ID（在NAV_RUNNING状态下有效）
string error_code # 故障代码（在NAV_FAULT状态下有效）

# 状态枚举定义
uint8 NAV_OFF=0
uint8 NAV_STANDBY=1
uint8 NAV_PREPARING=2
uint8 NAV_FAULT=3
uint8 NAV_RUNNING=4
