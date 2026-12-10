#ifndef __MAP_SERVER_H__
#define __MAP_SERVER_H__

#include <rclcpp/rclcpp.hpp>
#include <carla_sim_msgs/diagnostic_source.hpp>
#include <memory>
#include <vector>
#include "route_map.h"

#include <heart_beat_publisher.h>
#include <std_msgs/msg/bool.hpp>
#include <route_map_srvs/srv/get_route_map.hpp>
#include <sta_nav_msgs/msg/geometry_graph.hpp>

class MapServer : public rclcpp::Node
{
public:
    /**
     * @brief route_map_server ros节点初始化
     */
    MapServer();

private:
    std::shared_ptr<et7_diagnostics::Source> module_diagnostics_;
    // Map publisher
    rclcpp::Publisher<sta_nav_msgs::msg::GeometryGraph>::SharedPtr _map_pub;

    // Service server
    rclcpp::Service<route_map_srvs::srv::GetRouteMap>::SharedPtr _map_server;

    // Timer
    rclcpp::TimerBase::SharedPtr _1s_timer;

    std::shared_ptr<rclcpp::SyncParametersClient> _param_client;
    std::shared_ptr<rclcpp::ParameterEventHandler> _param_subscriber;
    std::shared_ptr<rclcpp::ParameterCallbackHandle> _param_callback_handle;

    std::unique_ptr<RouteMap> _route_map;
    bool _continuously_pub_map;
    std::string _last_map_path; // last_map.txt的路径
    std::string _map_root;
    std::string _map_file;

    bool serverCallback(
        const std::shared_ptr<route_map_srvs::srv::GetRouteMap::Request> req,
        std::shared_ptr<route_map_srvs::srv::GetRouteMap::Response> res);
    void heartbeatLoop();
    communication_msgs::NodeStatus getHeartbeatStatus() const;
    void mapChangeCallback(const rclcpp::Parameter &p);
};

#endif // __MAP_SERVER_H__
