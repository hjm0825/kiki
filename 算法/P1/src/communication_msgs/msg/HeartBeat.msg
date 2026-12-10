std_msgs/Header header
string node_name            # 节点名称（可读名称）
string node_type            # 节点类型（标准化枚举值）
string node_version         # 节点版本号（semantic versioning）
uint64 timestamp            # 心跳发送时间戳（单位：纳秒，与ROS2时间系统对齐）
uint64 sequence             # 心跳序列号（用于检测丢包）
uint32 process_id           # 进程ID
uint32 status               # 节点状态码（枚举类型）
uint64 memory_rss_kb        # 物理内存使用量（Resident Set Size，单位KB）
float32 cpu_percentage      # CPU使用率（多核归一化百分比，0.0-100.0）
