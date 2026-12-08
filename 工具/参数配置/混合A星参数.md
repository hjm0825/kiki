挑战赛参数
steering_angle:                 90
steering_angle_discrete_num:    6

segment_length:                 4.5
segment_length_discrete_num:    90

state_grid_resolution:          3.0
state_grid_yaw_resolution_deg:  10.0

steering_penalty:               1
steering_change_penalty:        1
reversing_penalty:              1.25

shot_distance:                  100.0
max_iterations:                 50000000










厂房参数
# --- 车辆几何参数 (三种任务共用) ---

vehicle_length: 3.0              # 车辆总长 (m)

vehicle_width:  1.0              # 车辆总宽 (m)

rear_axle_dist: 0.85            # 车辆后悬距离 / 后轴到车尾距离 (m)

wheel_base:     2.0              # 轴距，前后轴中心距 (m)

  

# --- Hybrid A* 搜索参数 (三种任务共用) ---

steering_angle:               50  # 最大转向角 (deg，首轮测试预留转向余量)

steering_angle_discrete_num:  10   # 转向角离散数量 (单侧采样个数)

segment_length:               2  # 每次节点扩展的步长 (m)

segment_length_discrete_num:  40 # 扩展步长的离散分段数

state_grid_resolution:        1   # Hybrid A* 状态栅格 x/y 分辨率 (m)，<=0 表示沿用地图分辨率

state_grid_yaw_resolution_deg: 5.0   # Hybrid A* 状态栅格航向分辨率 (deg)

goal_position_tolerance:      5     # 普通 Hybrid A*/Hook 终点位置容差 (m)，Clamp 使用专用参数覆盖

goal_yaw_tolerance:           3.14159265358979323846  # 普通 Hybrid A*/Hook 终点航向容差 (rad)

goal_yaw_constrained:         false   # 是否约束终点航向；false 时忽略目标 yaw，由解析延拓选择可行航向

steering_penalty:             20  # 转向(非零转角)代价惩罚系数

reversing_penalty:            1.25   # 倒车代价惩罚系数

steering_change_penalty:      20 # 档位变化代价惩罚系数

shot_distance:                100.0 # 解析延拓触发距离 (m)：允许倒车用 RS，仅前进用 Dubins

max_iterations:              200000000 # Hybrid A* 单次搜索最大迭代次数，必须大于 0

use_back:                     false  # 是否允许倒车扩展

  

# --- Clamp(叉取)任务专用参数 ---

clamp_approach_distance:        0.0       # 终点后方设置中间目标(暂存位姿)的距离 (m)

clamp_approach_step:            0.1        # 直线接近段的采样步长 (m)

clamp_include_approach_segment: false       # 是否在输出中包含 中间目标->终点 的直线接近段；false 则路径止于中间目标

clamp_goal_position_tolerance:  0.08        # 终点位置容差 (m)

clamp_goal_yaw_tolerance:       3.14159265358979323846  # 终点航向容差 (rad)，默认 pi 表示不限制航向

clamp_yaw_rotation_threshold:   0.05       # 触发原地旋转的航向偏差阈值 (rad)

clamp_rotation_step:            0.1        # 原地旋转的采样步长 (rad)

clamp_final_end_vel:            0.1        # 整条轨迹最后一段最后一个点的目标速度 (m/s)，默认 0 表示终点停车

  

# --- Clamp 速度规划参数 ---

# 行驶段 (直行/曲线段)

clamp_start_vel:                0.1        # 每个行驶段第一个点的起步速度 (m/s)，0 表示从静止起步

clamp_max_forward_vel:          0.15        # 行驶段前进最大速度 (m/s)

clamp_max_reverse_vel:          0.5        # 行驶段倒车最大速度 (m/s)

clamp_longitudinal_acc:         0.2        # 行驶段最大纵向加速度 (m/s^2)

clamp_longitudinal_dec:         0.3        # 行驶段最大纵向减速度 (m/s^2)

clamp_max_lateral_acc:          0.5        # 行驶段最大侧向加速度 (m/s^2)，按曲率限制弯道速度 v<=sqrt(a_lat/|kappa|)

# 原地旋转段

clamp_rotation_vel:             0.2        # 旋转段巡航角速度 (rad/s)

clamp_rotation_start_vel:       0.02        # 每个旋转段第一个点的起步角速度 (rad/s)，0 表示从静止起步（限幅到巡航上限）

clamp_max_angular_vel:          0.1        # 旋转段角速度硬上限 (rad/s)，实际巡航取 min(rotation_vel, max_angular_vel)

clamp_angular_acc:              0.1        # 旋转段最大角加速度 (rad/s^2)

clamp_angular_dec:              0.2        # 旋转段最大角减速度 (rad/s^2)

  

# --- 调试输出参数 ---

debug_enable:   true    # 是否启用调试输出 (RViz 话题 + 可选 CSV)

debug_csv_dir:  "/opt/leador/data/hjm_data"      # CSV 调试文件输出目录，留空则不写 CSV











叉车参数
# ============================================================================

# Freespace planner 参数配置

# 该文件被 freespace_planner.launch 以 rosparam 加载到节点私有命名空间(~)。

# 参数均为默认值，可按需修改。

# ============================================================================

  

# --- 车辆几何参数 (三种任务共用) ---

vehicle_length: 3.7                 # 车辆总长 (m)

vehicle_width:  1.0                 # 车辆总宽 (m)

rear_axle_dist: 2.0                 # 车辆后悬距离 / 后轴到车尾距离 (m)

wheel_base:     1.5                 # 轴距，前后轴中心距 (m)

  

# --- Hybrid A* 搜索参数 (三种任务共用) ---

steering_angle:               60.0  # 最大转向角 (deg)

steering_angle_discrete_num:  10    # 转向角离散数量 (单侧采样个数)

segment_length:               0.05   # 每次节点扩展的步长 (m)

segment_length_discrete_num:  5    # 扩展步长的离散分段数

state_grid_resolution:        0.02   # Hybrid A* 状态栅格 x/y 分辨率 (m)，<=0 表示沿用地图分辨率

state_grid_yaw_resolution_deg: 0.5   # Hybrid A* 状态栅格航向分辨率 (deg)

steering_penalty:             1.0   # 转向(非零转角)代价惩罚系数

reversing_penalty:            2.0   # 倒车代价惩罚系数

steering_change_penalty:      20.0   # 档位变化代价惩罚系数

yaw_change_penalty:           20.0   # 相邻扩展节点yaw变化惩罚；0关闭，越大越偏好小曲率/大转弯半径

max_iterations:               50000000 # Hybrid A* 最大搜索迭代次数

shot_distance:                3.0   # Reeds-Shepp 解析延拓(直接到终点)的触发距离 (m)

use_back:                     false  # 是否允许倒车扩展

  

# --- Clamp(叉取)任务专用参数 ---

clamp_approach_distance:        0.1       # 终点后方设置中间目标(暂存位姿)的距离 (m)

clamp_approach_step:            0.1        # 直线接近段的采样步长 (m)

clamp_include_approach_segment: true       # 是否在输出中包含 中间目标->终点 的直线接近段；false 则路径止于中间目标

clamp_goal_position_tolerance:  0.08        # 终点位置容差 (m)

clamp_goal_yaw_tolerance:       3.14159265358979323846  # 终点航向容差 (rad)，默认 pi 表示不限制航向

clamp_yaw_rotation_threshold:   0.05       # 触发原地旋转的航向偏差阈值 (rad)

clamp_rotation_step:            0.1        # 原地旋转的采样步长 (rad)

clamp_final_end_vel:            0.1        # 整条轨迹最后一段最后一个点的目标速度 (m/s)，默认 0 表示终点停车

  

# --- Clamp 速度规划参数 ---

# 行驶段 (直行/曲线段)

clamp_start_vel:                0.1        # 每个行驶段第一个点的起步速度 (m/s)，0 表示从静止起步

clamp_max_forward_vel:          0.15        # 行驶段前进最大速度 (m/s)

clamp_max_reverse_vel:          0.5        # 行驶段倒车最大速度 (m/s)

clamp_longitudinal_acc:         0.2        # 行驶段最大纵向加速度 (m/s^2)

clamp_longitudinal_dec:         0.3        # 行驶段最大纵向减速度 (m/s^2)

clamp_max_lateral_acc:          0.5        # 行驶段最大侧向加速度 (m/s^2)，按曲率限制弯道速度 v<=sqrt(a_lat/|kappa|)

# 原地旋转段

clamp_rotation_vel:             0.04        # 旋转段巡航角速度 (rad/s)

clamp_rotation_start_vel:       0.08        # 每个旋转段第一个点的起步角速度 (rad/s)，0 表示从静止起步（限幅到巡航上限）

clamp_max_angular_vel:          0.1        # 旋转段角速度硬上限 (rad/s)，实际巡航取 min(rotation_vel, max_angular_vel)

clamp_angular_acc:              0.1        # 旋转段最大角加速度 (rad/s^2)

clamp_angular_dec:              0.2        # 旋转段最大角减速度 (rad/s^2)

  

# --- 调试输出参数 ---

debug_enable:   true    # 是否启用调试输出 (RViz 话题 + 可选 CSV)

debug_csv_dir:  "/opt/leador/data/hjm_data"      # CSV 调试文件输出目录，留空则不写 CSV


8.13号测试用的
```
steering_angle_discrete_num:   6
segment_length:                0.08
state_grid_resolution:         0.03
state_grid_yaw_resolution_deg: 1.0
```

极限范围条件
叉尖离障碍物1.1m
横向偏差20cm
角度偏差7度
规划速度3s