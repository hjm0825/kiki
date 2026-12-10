uint8 LEVEL_INFO  = 0
uint8 LEVEL_WARN  = 1
uint8 LEVEL_ERROR = 2

std_msgs/Header header
# 日志等级,参见LEVEL_*
uint8 level
# 消息来源, eq. "底盘通讯节点"; eq. "route_planner"
string from
# 消息内容, eq. "编码器故障"
string msg
