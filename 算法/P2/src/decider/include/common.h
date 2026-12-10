#pragma once 

#include <iostream>
#include <vector>
#include <cmath>
#include <memory>
#include <algorithm>
#include <glog/logging.h>
#include <geometry_msgs/msg/pose.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <geometry_msgs/msg/point.hpp>
#include <sta_nav_msgs/msg/route_path.hpp>
#include <sta_nav_msgs/msg/curve.hpp>


// 场景类型枚举
enum class SceneType {
    SCENE_GENERAL = 0,      // 一般场景
    SCENE_OBSTACLE = 1,     // 绕障场景
    SCENE_INTERSECTION = 2, // 路口场景
    SCENE_NARROW_CHANNEL = 3, //窄通道场景
    SCENE_PLATFORM = 4, //月台场景
    UNKNOWN = 100,       // 未知场景
};


// 车辆状态类
class VehicleState {
public:
    geometry_msgs::msg::Pose vehicle_pose; //本车当前位置
};


//全局路径类
class RoutingPath{
public:
    sta_nav_msgs::msg::RoutePath global_path;   //全局路径
    int current_curve_id = -1;            //当前所执行的ID
};

//局部绕障路径类
class LocalByPassPath{
public:
    bool is_planning_success = true; //局部绕障规划是否成功
    sta_nav_msgs::msg::Curve local_bypass_path; //局部绕障规划路径
};


//局部避停类
class LocalAvoidInfo{
public:
    double nearest_obstacle_dis = 0.0; //最近障碍物距离
    geometry_msgs::msg::Point avoid_point; //最近障碍物点
};


// 环境感知数据类
class EnvironmentData {
public:
    bool is_intersection = false; // 是否到路口

    bool is_narrow_channel = false; //是否是窄通道

    bool is_platform_scene = false; //是否是月台场景

    double static_obs_distance = 1.5; //窄通道或者月台场景静态障碍物距离
    
    bool is_bypass_obstacle = false; //是否在绕障
    LocalByPassPath local_bypass_path; //局部绕障路径
    
    bool is_avoid_status = false;  //是否在避停
    LocalAvoidInfo local_avoid_info; //局部避停的信息
    
    RoutingPath routing_path; //全局路径

    int vehicle_point_index = -1;
	int obstacle_index = -1;
    double nearest_obstacle_dis = -1.0; //最近障碍物距离
    std::vector<geometry_msgs::msg::PoseStamped> local_plan_path;//局部规划路径

    int plan_status = -1;//0:正常规划 1:制动规划
    double plan_speed = 0.0; //期望规划速度
};


//决策参数类
class DeciderParam{
public:
    double pre_distacne = 10.0;         //预瞄距离 m
    double intersection_speed = 0.5;   //路口速度 m/s 
    double narrow_channel_speed = 0.2;  //窄通道速度 m/s
    double platform_speed = 0.2;  //月台速度 m/s
    double bypass_speed = 0.5;
    double min_safe_dis = 1.0;
    double dis_100_speed = 0.5;
    double dis_50_speed = 0.3;
    double dis_35_speed = 0.1;
    double dis_5_speed = 0.0;
};



// 决策输出类
class DecisionOutput {
public:
    SceneType current_scene_type = SceneType::UNKNOWN;
    double target_speed = 0.0f;        // 目标速度 (m/s)
    double target_point_x = 0.0f;      // 目标路径点 (x,y)
    double target_point_y = 0.0f;      // 目标路径点 (x,y)
    bool emergency_brake = false;     // 紧急制动标志
};