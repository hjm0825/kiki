#include "map_parser.h"
#include <glog/logging.h>
#include <iostream>
#include <fstream>
#include <jsoncpp/json/json.h>
#include <regex>
#include <rclcpp/rclcpp.hpp>
#include <geo_lib/geo_ulti.h>
#include <tf2/LinearMath/Quaternion.h>

// 地图解析器
std::optional<RouteMapData> geoJsonParser::parseFromFile(std::string path)
{
    RouteMapData route_map_data;

    std::cout << "[route_map_server]: 加载地图数据 " << path << std::endl;
    LOG(INFO) << "[route_map_server]: 加载地图数据 " << path;

    Json::Value root;
    Json::Reader reader;
    std::ifstream ifs(path);

    if (!ifs)
    {
        _last_error = "[route_map_server]: 地图文件打开失败: " + path;
        LOG(ERROR) << _last_error;
        return std::nullopt;
    }

    // 检查文件大小，空文件直接返回
    ifs.seekg(0, std::ios::end);
    if (ifs.tellg() == 0)
    {
        _last_error = "[route_map_server]: 地图文件内容为空: " + path;
        LOG(ERROR) << _last_error;
        ifs.close();
        return std::nullopt;
    }
    ifs.seekg(0, std::ios::beg);

    if (!reader.parse(ifs, root))
    {
        _last_error = "[route_map_server]: 地图文件 json 格式异常: " + path;
        LOG(ERROR) << _last_error;
        ifs.close();
        return std::nullopt;
    }

    // 检查文件是否为空JSON
    if (root.isNull() || root.empty())
    {
        _last_error = "[route_map_server]: 地图文件内容为空: " + path;
        LOG(ERROR) << _last_error;
        ifs.close();
        return std::nullopt;
    }

    // 检查features字段是否存在
    if (!root["features"].isArray())
    {
        _last_error = "[route_map_server]: 地图文件缺少 features 字段或格式异常: " + path;
        LOG(ERROR) << _last_error;
        ifs.close();
        return std::nullopt;
    }

    // Load points
    int node_index = 0;
    for (unsigned int i = 0; i < root["features"].size(); i++)
    {
        if (root["features"][i]["geometry"]["type"].asString() == "Point")
        {
            if (!loadJsonPoint(root["features"][i], node_index, route_map_data))
            {
                _last_error = "[route_map_server]: 地图文件点数据格式异常 feature id " + std::to_string(i);
                LOG(ERROR) << _last_error;
                ifs.close();
                return std::nullopt;
            }
            node_index++;
        }
    }

    for (unsigned int i = 0; i < root["features"].size(); i++)
    {
        // Load lines (including normal, zone, boundary)
        if (root["features"][i]["geometry"]["type"].asString() == "LineString")
        {
            if (!loadJsonLine(root["features"][i], route_map_data))
            {
                _last_error = "[route_map_server]: 地图文件直线数据格式异常 feature id " + std::to_string(i);
                LOG(ERROR) << _last_error;
                ifs.close();
                return std::nullopt;
            }
        }
        // Load Bezier curves
        if (root["features"][i]["geometry"]["type"].asString() == "MultiPoint")
        {
            if (!loadJsonBezier(root["features"][i], route_map_data))
            {
                _last_error = "[route_map_server]: 地图文件曲线数据格式异常 feature id " + std::to_string(i);
                LOG(ERROR) << _last_error;
                ifs.close();
                return std::nullopt;
            }
        }
        // Load areas
        if (root["features"][i]["geometry"]["type"].asString() == "Polygon")
        {
            if (!loadJsonArea(root["features"][i], route_map_data))
            {
                _last_error = "[route_map_server]: 地图文件区域数据格式异常 feature id " + std::to_string(i);
                LOG(ERROR) << _last_error;
                ifs.close();
                return std::nullopt;
            }
        }
    }

    route_map_data.graph.header.stamp = rclcpp::Clock().now();
    route_map_data.graph.header.frame_id = "map";
    ifs.close();

    // 释放 jsoncpp 解析树，减少内存峰值
    root.clear();

    std::cout << "[route_map_server]: 地图加载完成 " 
              << route_map_data.graph.nodes.size() << " node "
              << route_map_data.graph.edges.size() << " edge "
              << route_map_data.graph.areas.size() << " area" << std::endl;
    LOG(INFO) << "[route_map_server]: 地图加载完成 "
              << route_map_data.graph.nodes.size() << " node "
              << route_map_data.graph.edges.size() << " edge "
              << route_map_data.graph.areas.size() << " area";

    return route_map_data;
}

// ID到index的映射，找不到时返回65535
int geoJsonParser::getIndexById(const sta_nav_msgs::msg::GeometryGraph &graph, const std::string &id)
{
    for (unsigned int i = 0; i < graph.nodes.size(); i++)
    {
        if (id == graph.nodes[i].id)
        {
            return static_cast<int>(i);
        }
    }

    static bool logged = false;
    if (!logged)
    {
        RCLCPP_INFO(rclcpp::get_logger("route_map_server"), "Get Index By Id: not find id %s", id.c_str());
        logged = true;
    }
    return 65535;
}

bool geoJsonParser::loadJsonPoint(const Json::Value &json_value, int node_index, RouteMapData &route_map_data)
{
    if (!json_value["properties"]["id"].isString() ||
        !json_value["properties"]["name"].isString() ||
        !json_value["properties"]["yaw"].isDouble() ||
        !json_value["geometry"]["coordinates"].isArray() ||
        json_value["geometry"]["coordinates"].size() < 2)
        return false;

    sta_nav_msgs::msg::Node node;
    node.id = json_value["properties"]["id"].asString();
    node.name = json_value["properties"]["name"].asString();
    node.point.x = json_value["geometry"]["coordinates"][0].asDouble();
    node.point.y = json_value["geometry"]["coordinates"][1].asDouble();
    node.point.z = 0.0;

    // Create quaternion from yaw
    tf2::Quaternion q;
    q.setRPY(0, 0, json_value["properties"]["yaw"].asDouble());
    node.orientation.x = q.x();
    node.orientation.y = q.y();
    node.orientation.z = q.z();
    node.orientation.w = q.w();

    node.limit.id = node_index;
    node.limit.direct_fix = json_value["properties"]["isyawfix"].asBool();

    if (json_value["properties"]["selfDefine"].isObject())
    {
        for (const auto &name : json_value["properties"]["selfDefine"].getMemberNames())
        {
            sta_nav_msgs::msg::SelfDefine kv;
            kv.key = name;
            kv.value = json_value["properties"]["selfDefine"][name].asString();
            node.other.push_back(kv);
        }
    }

    route_map_data.graph.nodes.push_back(node);
    return true;
}

bool geoJsonParser::loadJsonLine(const Json::Value &json_value, RouteMapData &route_map_data)
{
    if (!json_value["properties"]["id"].isString() ||
        !json_value["properties"]["name"].isString() ||
        !json_value["geometry"]["coordinates"].isArray() ||
        json_value["geometry"]["coordinates"].size() < 2)
        return false;

    sta_nav_msgs::msg::Edge edge;
    edge.id = json_value["properties"]["id"].asString();
    edge.name = json_value["properties"]["name"].asString();

    if (json_value["properties"]["type"].isString())
        edge.limit.type = json_value["properties"]["type"].asString();

    if (json_value["properties"]["linetype"].isString())
        edge.limit.linetype = json_value["properties"]["linetype"].asString();
    else
        edge.limit.linetype = "normal"; // Compatible with old map data

    for (unsigned int i = 0; i < json_value["geometry"]["coordinates"].size(); i++)
    {
        if (!json_value["geometry"]["coordinates"][i].isArray() ||
            json_value["geometry"]["coordinates"][i].size() < 2)
            return false;

        geometry_msgs::msg::Point point;
        point.x = json_value["geometry"]["coordinates"][i][0].asDouble();
        point.y = json_value["geometry"]["coordinates"][i][1].asDouble();
        point.z = 0.0;
        edge.points.push_back(point);
    }

    if (edge.limit.linetype == "normal")
    {
        edge.type = 2; // Straight line
        setNormalEdge(edge, json_value, route_map_data);
    }
    else if (edge.limit.linetype == "boundary")
    {
        // Boundary type - no additional processing
    }
    else if (edge.limit.linetype == "zone")
    {
        // Zone type - no additional processing
    }

    double default_weight = 0.0;
    for (size_t i = 1; i < edge.points.size(); i++)
    {
        double dx = edge.points[i].x - edge.points[i - 1].x;
        double dy = edge.points[i].y - edge.points[i - 1].y;
        default_weight += std::sqrt(dx * dx + dy * dy);
    }
    edge.weight = default_weight;
    edge.weight *= getWeightFactor(json_value);

    route_map_data.graph.edges.push_back(edge);
    return true;
}

bool geoJsonParser::loadJsonBezier(const Json::Value &json_value, RouteMapData &route_map_data)
{
    if (!json_value["properties"]["id"].isString() ||
        !json_value["properties"]["name"].isString() ||
        !json_value["geometry"]["coordinates"].isArray() ||
        json_value["geometry"]["coordinates"].size() < 2)
        return false;

    sta_nav_msgs::msg::Edge edge;
    edge.id = json_value["properties"]["id"].asString();
    edge.name = json_value["properties"]["name"].asString();

    if (json_value["properties"]["linetype"].isString())
        edge.limit.linetype = json_value["properties"]["linetype"].asString();
    else
        edge.limit.linetype = "normal"; // Compatible with old map data

    // Load control points
    std::vector<Geolib::Point> control_points;
    for (unsigned int i = 0; i < json_value["geometry"]["coordinates"].size(); i++)
    {
        if (!json_value["geometry"]["coordinates"][i].isArray() ||
            json_value["geometry"]["coordinates"][i].size() < 2)
            return false;

        geometry_msgs::msg::Point point;
        point.x = json_value["geometry"]["coordinates"][i][0].asDouble();
        point.y = json_value["geometry"]["coordinates"][i][1].asDouble();
        point.z = 0.0;
        control_points.push_back(Geolib::Point(point.x, point.y));
    }

    if (edge.limit.linetype == "normal")
    {
        edge.type = 1; // Bezier curve
        setNormalEdge(edge, json_value, route_map_data);
    }

    // Calculate weight and sample curve
    Geolib::GeoBezier bes(control_points);
    std::vector<Geolib::Point> pss = bes.innerCom(0.05);
    double default_weight = bes.getLength();
    edge.weight = default_weight;
    // 配置权重优先
    edge.weight *= getWeightFactor(json_value);

    for (const auto &ps : pss)
    {
        geometry_msgs::msg::Point pt;
        pt.x = ps.x;
        pt.y = ps.y;
        pt.z = 0.0;
        edge.points.push_back(pt);

        // Create quaternion from yaw
        tf2::Quaternion q;
        q.setRPY(0, 0, ps.th);
        geometry_msgs::msg::Quaternion orientation;
        orientation.x = q.x();
        orientation.y = q.y();
        orientation.z = q.z();
        orientation.w = q.w();
        edge.orientations.push_back(orientation);
    }

    route_map_data.graph.edges.push_back(edge);
    return true;
}

bool geoJsonParser::loadJsonArea(const Json::Value &json_value, RouteMapData &route_map_data)
{
    if (!json_value["properties"]["id"].isString() ||
        !json_value["properties"]["name"].isString() ||
        !json_value["properties"]["type"].isInt() ||
        !json_value["geometry"]["coordinates"].isArray() ||
        json_value["geometry"]["coordinates"].size() != 1 ||
        !json_value["geometry"]["coordinates"][0].isArray() ||
        json_value["geometry"]["coordinates"][0].size() < 3)
        return false;

    sta_nav_msgs::msg::Area area;
    area.id = json_value["properties"]["id"].asString();
    area.name = json_value["properties"]["name"].asString();
    area.type = json_value["properties"]["type"].asInt();

    // Manually replace last point with first point
    for (int i = 0; i < static_cast<int>(json_value["geometry"]["coordinates"][0].size()) - 1; i++)
    {
        if (!json_value["geometry"]["coordinates"][0][i].isArray() ||
            json_value["geometry"]["coordinates"][0][i].size() < 2)
            return false;

        geometry_msgs::msg::Point point;
        point.x = json_value["geometry"]["coordinates"][0][i][0].asDouble();
        point.y = json_value["geometry"]["coordinates"][0][i][1].asDouble();
        point.z = 0.0;
        area.points.push_back(point);
    }

    if (!area.points.empty())
        area.points.push_back(area.points[0]);

    if (area.type != 0)
    {
        if (json_value["properties"]["category"].isString()) // Compatible with old map data
            area.category = json_value["properties"]["category"].asString();

        if (area.category == "platform")
        {
            area.height = json_value["properties"]["height"].asDouble();
            area.safety_distance = json_value["properties"]["safety_distance"].asDouble();
            area.stage = json_value["properties"]["stage"].asInt();
        }

        if (json_value["properties"]["selfDefine"].isObject())
        {
            for (const auto &name : json_value["properties"]["selfDefine"].getMemberNames())
            {
                sta_nav_msgs::msg::SelfDefine kv;
                kv.key = name;
                kv.value = json_value["properties"]["selfDefine"][name].asString();
                area.other.push_back(kv);
            }
        }
    }

    route_map_data.graph.areas.push_back(area);
    return true;
}

double geoJsonParser::getWeightFactor(const Json::Value &json_value)
{
    double weight_factor = 1.0;
    if (json_value["properties"]["name"].isString())
    {
        auto name = json_value["properties"]["name"].asString();
        std::smatch match;
        if (std::regex_search(name, match, std::regex("weight([0-9]+)")))
        {
            weight_factor = std::stoi(match[1].str()) / 10.0;
        }
    }
    // 从自定义读取
    if (json_value["properties"]["selfDefine"].isObject())
    {
        if (!json_value["properties"]["selfDefine"]["weight"].isNull())
        {
            weight_factor = std::stod(json_value["properties"]["selfDefine"]["weight"].asString());
        }
    }
    if (weight_factor < 0.0)
    {
        LOG(WARNING) << "[route_map_server]: edge weight_factor < 0, clamp to 0, raw value: " << weight_factor;
        weight_factor = 0.0;
    }
    else if (weight_factor > 10000.0)
    {
        LOG(WARNING) << "[route_map_server]: edge weight_factor > 10000, clamp to 10000, raw value: " << weight_factor;
        weight_factor = 10000.0;
    }
    return weight_factor;
}

bool geoJsonParser::setNormalEdge(sta_nav_msgs::msg::Edge &edge, const Json::Value &json_value, RouteMapData &route_map_data)
{
    edge.start_id = json_value["properties"]["startid"].asString();
    edge.end_id = json_value["properties"]["endid"].asString();
    edge.radius = json_value["properties"]["radius"].asDouble();
    edge.roadwidth = json_value["properties"]["roadwidth"].asDouble();
    edge.limit.direct = json_value["properties"]["direct"].asInt();
    edge.limit.maxspeed = json_value["properties"]["maxspeed"].asDouble();
    edge.limit.minspeed = json_value["properties"]["minspeed"].asDouble();
    edge.limit.maxtheta = json_value["properties"]["maxtheta"].asDouble();
    edge.limit.mintheta = json_value["properties"]["mintheta"].asDouble();
    edge.limit.rotatevel = json_value["properties"]["selftheta"].asDouble();
    edge.limit.xy_tolerance = json_value["properties"]["xytolerance"].asDouble();
    edge.limit.theta_tolerance = json_value["properties"]["thtolerance"].asDouble();
    edge.limit.slowdis = json_value["properties"]["slowdis"].asDouble();
    edge.limit.followdis = json_value["properties"]["followdis"].asDouble();
    edge.limit.obscost = json_value["properties"]["obsvalue"].asInt();
    edge.limit.left_lanenum = json_value["properties"]["leftlanenum"].asInt();
    edge.limit.right_lanenum = json_value["properties"]["rightlanenum"].asInt();
    edge.limit.lanewidth = json_value["properties"]["lanewidth"].asDouble();
    edge.limit.chassistype = json_value["properties"]["chassistype"].asInt();
    edge.limit.plan_type = json_value["properties"]["plantype"].asInt();
    edge.limit.control_type = json_value["properties"]["controltype"].asInt();
    edge.limit.obstype = json_value["properties"]["obstype"].asInt();
    edge.limit.runtype = json_value["properties"]["runtype"].asInt();

    edge.start_node_id = static_cast<uint32_t>(getIndexById(route_map_data.graph, edge.start_id));
    edge.end_node_id = static_cast<uint32_t>(getIndexById(route_map_data.graph, edge.end_id));

    if (json_value["properties"]["selfDefine"].isObject())
    {
        for (const auto &name : json_value["properties"]["selfDefine"].getMemberNames())
        {
            sta_common_msgs::msg::SelfDefine kv;
            kv.key = name;
            kv.value = json_value["properties"]["selfDefine"][name].asString();
            edge.limit.other.push_back(kv);
        }
    }

    return true;
}
