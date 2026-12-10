#ifndef __ROUTE_MAP_H__
#define __ROUTE_MAP_H__

#include <rclcpp/rclcpp.hpp>
#include <memory>
#include <string>
#include <vector>
#include <filesystem>
#include <jsoncpp/json/json.h>
#include <sta_nav_msgs/msg/geometry_graph.hpp>
#include <tf2/LinearMath/Quaternion.h>
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>
#include "types.h"
#include "map_parser.h"

class RouteMap
{
public:
    RouteMap(std::string map_name, std::string path);
    ~RouteMap();

    RouteMapData &getMapData();
    std::string getMapName();
    bool isLoaded();
    std::string getError();
    void checkFileChange();

private:
    RouteMapInfo _map;
    geoJsonParser _parser;

};

#endif // __ROUTE_MAP_H__
