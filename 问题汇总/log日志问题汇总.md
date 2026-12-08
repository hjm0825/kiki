日志关键词
scene
obs_dis
end_index

not find_path 10
refresh global plan   -0.346252
10次绕障路径搜索失败，更新为偏离路径，下一周期如果偏移量小于dis2staticplan则更新为静态路径

stop mode 导致错误
obstype_ = 0 或者 2（路网没配置绕障）
is_by_pass = 1才进入绕障场景

根据CTE值，max_cte_slow和min_cte_slow，调节car_speed_set。
cte = near_point_distance_（车的当前位置离全局路径的横向偏移量）
LOG(INFO) << "car_speed_set_1:" << car_speed_set << "speed_by_cte:"<<speed_by_cte;

LOG(INFO) << "free path server is down";
说明目标点没点到路网上，变成了自由规划，但是routeplanner没有自由规划

LOG(INFO) << "obs close to robot";
if(local_obs_start < 10)进入急停逻辑
local_obs_start =  obs_index- front_index（检测到局部路径上的第一个碰撞索引点后还要往前推一段）

obs_index 局部路径上障碍物的索引点
具体距离：obs_index 乘 分辨率（0.05） 

obstacle_index_ 全局路径上障碍物的索引点

obstacle_index_ = point_index_nearest + obs_index

LOG(INFO)<<"obs_dis: "<<obstacle_distance_;
obstacle_distance_ 障碍物到车的距离

LOG(INFO) << "action break !!!!!!";
上游有其他操作导致导航任务被取消

LOG(INFO) << "dynamic update_start "<<update_start<<"  update_goal "<<update_goal;
全局规划起点和终点没有在动态区域（特殊区域），不需要绕行

LOG(INFO) << "wrong plan type";
![[Pasted image 20260413140434.png]]

LOG(INFO) << "local_offset short size: "<<local_offset.size();
绕障到终点了

LOG(INFO) << "dji_planner close points: "
          << close_points.size()
          << ", all_length[0]: "
          << all_length[0];

close_points.size()：从当前 source 节点出发，按 direct 判断后，**能直接走到的邻接点数量**。
all_length[0]：第一个邻接点对应的那条边的长度，也就是 route_map_.edges[i].weight

注意一个风险：如果没有找到任何 close_points，all_length 是空的，all_length[0] 会越界，可能崩溃。

现在绕障有两套模式，通过simple_change_lane来控制，true是A，false是B
模式A是按照车道绕障
车道绕障要碰撞检测绕障路径和整个平移过去的车道
检测整个平移过去的车道会有is_check_back_car的打印
is_check_back_car true  1
说明横向偏移1m的车道check_line_ok失败

模式A是按照逐步采样去绕障
按照采样去绕障不用对整个车道进行碰撞检测

uipauseCB
control is pause
pause stop mode  0  1     steer-0.172325
- 
1. 外部模块（UI 或定位监控，该模块包含多个传感器检测）向 `/ui/pause` 发消息 → 触发 `uipauseCB`，打印 `uipauseCB`；
    
2. `locate_pause_` 置 `true` → `ispause_ = true`，打印 `control is pause`；
    
3. 之后只要控制循环还在跑且能算出速度指令（`computeVelocityCommand && setlimitok`），每个周期都会打印 `pause stop mode ...`，并执行减速到停车的逻辑：
    
    - 若 `|robot_raw_speed_| > pause_check_stop_speed_`（还在动）→ 下发线/角速度 0、油门 0，frame_id 标为 `"pause2stop"`，平滑刹停；
    - 否则（已停稳）→ 直接 `publishZeroVelocity("pause1")`。
    
 `0` = `robot_raw_speed_`：机器人当前实际原始速度（这里是 0，说明车基本已经停住）
 `1` = `pause_check_stop_speed_`：暂停时判断「是否还在动」的速度阈值
 `steer-0.172325` = `vehicle_control_cmd.steer`：本周期算出的转向量




