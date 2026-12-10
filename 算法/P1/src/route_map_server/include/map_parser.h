#ifndef __MAP_PARSER_H__
#define __MAP_PARSER_H__

#include <string>
#include <optional>
#include "types.h"
#include <jsoncpp/json/json.h>

class IMapParser
{
public:
    virtual std::optional<RouteMapData> parseFromFile(std::string path) = 0;
    std::string getLastError()
    {
        return _last_error;
    };

protected:
    std::string _last_error;
};

class geoJsonParser : public IMapParser
{
public:
    virtual std::optional<RouteMapData> parseFromFile(std::string path);

private:
    int getIndexById(const sta_nav_msgs::msg::GeometryGraph &graph, const std::string &id);
    bool loadJsonPoint(const Json::Value &json_value, int node_index, RouteMapData &route_map_data);
    bool loadJsonArea(const Json::Value &json_value, RouteMapData &route_map_data);
    bool loadJsonLine(const Json::Value &json_value, RouteMapData &route_map_data);
    bool loadJsonBezier(const Json::Value &json_value, RouteMapData &route_map_data);
    bool setNormalEdge(sta_nav_msgs::msg::Edge &edge, const Json::Value &json_value, RouteMapData &route_map_data);
    double getWeightFactor(const Json::Value &json_value);
};

#endif // __MAP_PARSER_H__