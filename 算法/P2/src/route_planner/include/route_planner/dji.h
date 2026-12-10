#pragma once

#include <rclcpp/rclcpp.hpp>
#include <sta_nav_msgs/msg/geometry_graph.hpp>
#include <route_planner_core/dji.hpp>

using gp_core::dji_node;
using gp_core::dji_edge;

namespace route_planner {
using gp_core::SearchDiagnostics;
using gp_core::RouteSearchResult;
using gp_core::PathSegmentSelection;
using gp_core::AckermannSearchResult;
void writeRosLog(const rclcpp::Logger& logger, int severity, const gp_core::SourceLocation& location,
                 const char* format, std::va_list args);
void algorithmLog(gp_core::LogLevel level, const gp_core::SourceLocation& location,
                  const char* format, std::va_list args);
}

class Dijkstra : public gp_core::GraphSearch {
public:
    Dijkstra();
    Dijkstra(sta_nav_msgs::msg::GeometryGraph map);
    void setMap(sta_nav_msgs::msg::GeometryGraph map);
    sta_nav_msgs::msg::GeometryGraph route_map_;
private:
    using gp_core::GraphSearch::addedge;
    void addedge(sta_nav_msgs::msg::Edge edge, int route_edge_index,
                 bool bydirect, int search_direct);
    int blockedEdgeCount() const override { return countBlockedEdges(route_map_.edges); }
};
