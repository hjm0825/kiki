#pragma once 
#include "common.h"
#include "decision_manager.h"

namespace decider{

    class SceneDecider{
    public:
        SceneDecider();
	
        DecisionOutput SceneDeciderProcess();

	    void SetDeciderParam(DeciderParam decider_param);

        void SetCurrentPose(geometry_msgs::msg::Pose vehicle_pose);

        void SetGlobalPath(sta_nav_msgs::msg::RoutePath global_path);
        void SetCurrentCurveId(int current_curve_id);

        void SetByPassPath(bool is_planning_success,sta_nav_msgs::msg::Curve local_bypass_path);
        void SetAvoidancePoint(bool has_avoid_point, geometry_msgs::msg::Point avoid_point);

        void SetLocalPlanPath(std::vector<geometry_msgs::msg::PoseStamped> local_plan_path);
        void SetLocalPlanObstacleInfo(bool is_bypass_status, int vehicle_point_index,int obstacle_index,double nearest_obs_dis);
        
        void SetLocalPlanStatus(int plan_status,double plan_speed);
        
        void SetIntersectionStatus(bool is_intersection); //设置路口场景状态

        void SetNarrowStatus(bool is_narrow_channel); //设置窄通道场景状态

        void SetPlatformStatus(bool is_platform_scene); //设置月台场景状态

        void SetStaticObsDistance(double static_obs_distance);

        unsigned int GetCurrentSceneType(){return (unsigned int)current_scene_type_;}

        ~SceneDecider();

    private:
        DeciderParam decider_param_;
        std::unique_ptr<DecisionManager> decision_manager_ = nullptr; 
        
        VehicleState vehicle_state_;
        EnvironmentData environment_data_;

        SceneType current_scene_type_ = SceneType::UNKNOWN;

    };
} //namespace decider
