std_msgs/Header header	#消息头	
uint32                          id # 障碍物id
string                          label # 障碍物标签
geometry_msgs/Pose              pose  # 障碍物的位姿
geometry_msgs/Twist             velocity # 速度
sensor_msgs/PointCloud2         pointcloud # 障碍物的点云
geometry_msgs/PolygonStamped    convex_hull # 障碍物的包围框

