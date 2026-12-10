std_msgs/Header header

# 1X 路网导航
# 11：路网单点导航。 points第一点
# 12：路网多点导航（不循环）。 points所有点
# 13：路网多点导航（循环）。 points所有点

# 2X 自由导航
# 21：自由单点导航。 points第一点
# 22：自由多点导航（不循环）。 points所有点
# 23：自由多点导航（循环）。 points所有点

# 3X 轨迹导航
# 31：数组存储轨迹。 points所有点
# 32：文件读取轨迹。 filename读取，每一行数据格式为 px py pz yaw

# 4X TSP
# 41：申请TSP全轨迹。
# 42：申请TSP全轨迹（申请完后自动开始按照全轨迹导航）。
# 43：申请TSP全轨迹（申请完后自动开始按照原始TSP轨迹导航）。

int32 type
string filename
geometry_msgs/Pose[] points