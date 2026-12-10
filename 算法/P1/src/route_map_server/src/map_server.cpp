#include "map_server.h"
#include <filesystem>
#include <glog/logging.h>
#include <malloc.h>

MapServer::MapServer() : rclcpp::Node("route_map_server")
{
    try {module_diagnostics_ = et7_diagnostics::Source::create(*this, "map_server", {{"map_server", 2.0}});} catch (...) {}
    et7_diagnostics::Work work(module_diagnostics_, "map_server", "LOAD_MAP", 2.0, false);
    this->declare_parameter("continuously_pub_map", true);
    this->declare_parameter("last_map_path", "/opt/leador/maps/last_map.txt");
    this->declare_parameter("map_root", "/opt/leador/maps");
    this->declare_parameter("map_name", "");
    this->declare_parameter("map_file", "");
    _continuously_pub_map = this->get_parameter("continuously_pub_map").as_bool();
    _last_map_path = this->get_parameter("last_map_path").as_string();
    _map_root = this->get_parameter("map_root").as_string();
    _map_file = this->get_parameter("map_file").as_string();

    std::string map_name = this->get_parameter("map_name").as_string();
    if (!_map_file.empty())
    {
        if (map_name.empty())
            map_name = std::filesystem::path(_map_file).stem().string();
        _route_map = std::make_unique<RouteMap>(map_name, _map_file);
    }
    else
    {
        // 保留原部署模式：根据 last_map.txt 选择地图。
        std::ifstream last_map_file(_last_map_path);
        if (last_map_file.is_open())
        {
            std::getline(last_map_file, map_name);
            last_map_file.close();
            std::string route_map_path =
                _map_root + "/" + map_name + "/shapefile/map.json";
            _route_map = std::make_unique<RouteMap>(map_name, route_map_path);
        }
    }

    // 创建地图数据发布器
    _map_pub = this->create_publisher<sta_nav_msgs::msg::GeometryGraph>("/json_route_map", 10);

    // 创建地图请求服务
    _map_server = this->create_service<route_map_srvs::srv::GetRouteMap>(
        "/callroutemap",
        std::bind(&MapServer::serverCallback, this, std::placeholders::_1, std::placeholders::_2));

    // 定时器：1秒周期，发布心跳 + 检测文件变更 + 发布地图
    _1s_timer = this->create_wall_timer(std::chrono::milliseconds(1000), std::bind(&MapServer::heartbeatLoop, this));
    work.observe([&] {
    work.complete(_route_map && _route_map->isLoaded() ? "OK" : "FAULT", "INITIALIZED",
                  "MAP", _route_map && _route_map->isLoaded() ? "" : "MAP_LOAD_FAILED",
                  _route_map ? _route_map->getError() : "原地图对象不存在", {}, false, "map_availability");
    });
}

bool MapServer::serverCallback(
    const std::shared_ptr<route_map_srvs::srv::GetRouteMap::Request>,
    std::shared_ptr<route_map_srvs::srv::GetRouteMap::Response> res)
{
    et7_diagnostics::Work work(module_diagnostics_, "map_server", "GET_MAP", 2.0);
    //std::cout << "[route_map_server]: 服务请求" << std::endl;
    //LOG(INFO) << "[route_map_server]: 服务请求";
    if (!_route_map)
    {
        std::cout << "[route_map_server]: 不存在地图" << std::endl;
        LOG(ERROR) << "[route_map_server]: 不存在地图";
        work.observe([&] {
        work.complete("DEGRADED", "REQUEST_FAILED", "MAP", "MAP_UNAVAILABLE", "原地图服务无法返回已加载地图", {}, false, "map_availability");
        });
        return false;
    }
    if (!_route_map->isLoaded())
    {
        std::cout << "[route_map_server]: 地图数据未加载成功: " << _route_map->getError() << std::endl;
        LOG(ERROR) << "[route_map_server]: 地图数据未加载成功: " << _route_map->getError();
        res->routemap = _route_map->getMapData().graph;
        work.observe([&] {
        work.complete("DEGRADED", "REQUEST_FAILED", "MAP", "MAP_UNAVAILABLE", "原地图服务无法返回已加载地图", {}, false, "map_availability");
        });
        return false;
    }
    //std::cout << "[route_map_server]: 返回地图数据" << std::endl;
    //LOG(INFO) << "[route_map_server]: 返回地图数据";
    res->routemap = _route_map->getMapData().graph;
    work.observe([&] {
    work.complete("OK", "REQUEST_SUCCEEDED", "", "", "",
                  {{"nodes", std::to_string(res->routemap.nodes.size())},
                   {"edges", std::to_string(res->routemap.edges.size())}}, true, "map_availability");
    });
    return true;
}

void MapServer::heartbeatLoop()
{
    et7_diagnostics::Work work(module_diagnostics_, "map_server", "MAP_PUBLISH", 2.0, false);
    auto hb = communication_msgs::HeartBeatPublisher::getInstance();
    if (hb->isInitialized())
    {
        hb->sendHeartBeat(getHeartbeatStatus());
    }

    // 检测地图文件是否发生变更
    if(_route_map)
        _route_map->checkFileChange();

    // Continuously publish map data
    if (_route_map && _continuously_pub_map)
    {
        _map_pub->publish(_route_map->getMapData().graph);
    }
    work.observe([&] {
    work.complete(_route_map && _route_map->isLoaded() ? "OK" : "FAULT", "MAP_POLL_COMPLETE",
                  "MAP", _route_map && _route_map->isLoaded() ? "" : "MAP_LOAD_FAILED",
                  _route_map ? _route_map->getError() : "原地图对象不存在",
                  {{"continuous_publish", _continuously_pub_map ? "true" : "false"}},
                  _route_map && _continuously_pub_map, "map_availability");
    });
}

communication_msgs::NodeStatus MapServer::getHeartbeatStatus() const
{
    if (_route_map && _route_map->isLoaded())
    {
        return communication_msgs::NodeStatus::RUNNING;
    }
    if (_route_map && !_route_map->isLoaded())
    {
        return communication_msgs::NodeStatus::ERROR;
    }
    return communication_msgs::NodeStatus::STANDBY;
}

void MapServer::mapChangeCallback(const rclcpp::Parameter &p)
{
    // Get current map name from parameter
    std::string map_name;

    // Try to get as string
    try
    {
        map_name = p.as_string();
        std::cout << "[route_map_server]: cloudmap change to " << map_name << std::endl;
        LOG(INFO) << "[route_map_server]: cloudmap change to " << map_name;
    }
    catch (std::exception &e)
    {
        std::cout << "[route_map_server]: 获取地图名失败: " << e.what() << std::endl;
        LOG(ERROR) << "[route_map_server]: 获取地图名失败: " << e.what();
        return;
    }

    if (map_name == "")
    {
        if (_route_map)
            _route_map.reset();
    }
    else
    {
        std::string route_map_path =
            _map_root + "/" + map_name + "/shapefile/map.json";
        // No map, create map object
        if (!_route_map)
        {
            std::cout << "[route_map_server]: 初始化地图 " << map_name << std::endl;
            LOG(INFO) << "[route_map_server]: 初始化地图 " << map_name;
            _route_map = std::make_unique<RouteMap>(map_name, route_map_path);
            if (_route_map->isLoaded())
                _map_pub->publish(_route_map->getMapData().graph);
        }
        // Switch map, rebuild map object
        else if (map_name != _route_map->getMapName())
        {
            std::cout << "[route_map_server]: 地图切换 " << _route_map->getMapName() << " -> " << map_name << std::endl;
            LOG(INFO) << "[route_map_server]: 地图切换 " << _route_map->getMapName() << " -> " << map_name;
            _route_map.reset();
            malloc_trim(0);
            _route_map = std::make_unique<RouteMap>(map_name, route_map_path);
            if (_route_map->isLoaded())
                _map_pub->publish(_route_map->getMapData().graph);
        }
    }
}
