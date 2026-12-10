#pragma once

#include <route_planner/dji.h>
#include <route_planner_core/tsp.hpp>

#define MAX 10000
#define MYRAND_MAX 0x7fff

class tsp : public gp_core::TspSearch {
public:
    tsp();
    tsp(sta_nav_msgs::msg::GeometryGraph route_map);
    ~tsp();

    void setMap(sta_nav_msgs::msg::GeometryGraph route_map);
    Dijkstra djiplanner_;

private:
    gp_core::GraphSearch& solver() override { return djiplanner_; }
};
