std_msgs/Header header 

string event_code        # 错误码
string event_desc        # 错误描述
int32 event_status       # 错误状态，1错误，0:恢复正常
int32 err_level          # 错误等级，需要定义错误码时候确定
int32 need_store         # 错误数据存储等级（0:不存储数据；1:存储数据）
string from_node         # 故障发送的节点 (获取信息来源)
uint32 sequence          # 发送序列号
