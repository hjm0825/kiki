#ifndef __TYPES_H__
#define __TYPES_H__

#include <sta_nav_msgs/msg/geometry_graph.hpp>
#include <filesystem>

struct RouteMapData
{
    sta_nav_msgs::msg::GeometryGraph graph;
};

struct RouteMapInfo
{
    bool source_exist;
    bool loaded;       // 地图数据是否成功加载
    RouteMapData data;
    std::string name;
    std::string error; // 最近一次错误信息
    std::filesystem::path source_path;
    std::filesystem::file_time_type last_modified;
};


#endif // __TYPES_H__