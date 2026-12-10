std_msgs/Header header
sta_common_msgs/NavLimit nav_limit
geometry_msgs/Pose robot_pose
bool is_narrow_channel

# 回放支持：携带全局路径数据（has_curve为true时自动调用setPlan）
bool has_curve
sta_nav_msgs/Curve curve

# 用户任务类型
ld_decider_msgs/UserTaskType user_task_type